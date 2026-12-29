"""Offline flow tests. Run python3 -m unittest test_waitlist with Node installed."""
import json
import os
import subprocess
import unittest
from unittest.mock import patch

from telegram import Update, User
from telegram.ext import Application, ExtBot
import requests

import bot


class WaitlistTest(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, lang, failure, state="waitlist", legacy=False):
        events = []
        errors = []
        rows = []
        if legacy:
            rows.append(["old", lang, "user", "42", "Sample", "", "", "test@example.invalid", "Japan", "Новый"])
        transcript = []
        calls = []
        screens = []
        apps = []

        async def initialize(client):
            client._bot_user = User(99, "Test", True, username="offline_bot")

        async def noop(*args, **kwargs):
            return True

        def capture(kwargs):
            markup = kwargs.get("reply_markup")
            buttons = [b for line in markup.inline_keyboard for b in line] if markup else []
            transcript.append({"text": kwargs["text"], "buttons": [b.text for b in buttons]})
            if any(b.url for b in buttons):
                self.assertEqual(state, "open")
                self.assertTrue(rows[0][11])
                self.assertEqual(buttons[0].url, "https://t.me/low808")

        async def edit(client, *args, **kwargs):
            screens.append(kwargs["text"])
            capture(kwargs)
            return True

        async def send(client, *args, **kwargs):
            if kwargs.get("chat_id") == 1:
                events.append("owner")
            else:
                events.append(kwargs["text"])
                capture(kwargs)
            return True

        async def on_error(update, context):
            errors.append(type(context.error).__name__)

        def post(url, json, timeout):
            if json["action"] == "save":
                calls.append(json)
            response = requests.Response()
            response.status_code = 200
            if json["action"] == "save" and len(calls) == 1 and failure == "503":
                response.status_code = 503
                return response
            if json["action"] == "save" and len(calls) == 1 and failure == "html":
                response._content = b"<html>login</html>"
                return response
            result = run_webhook(json, rows)
            rows[:] = result["rows"]
            if json["action"] == "save" and len(calls) == 1 and failure == "timeout":
                raise requests.Timeout()
            response._content = result["reply"].encode()
            return response

        env = dict(BOT_TOKEN="42:offline", SHEETS_WEBHOOK_URL="https://example.invalid",
                   SHEETS_WEBHOOK_SECRET="offline")
        with patch.object(bot, "BATCH_STATE", state), patch.dict(os.environ, env), patch.object(bot, "OWNER_ID", 1), \
                patch.object(Application, "run_polling", lambda app, **kw: apps.append(app)), \
                patch.object(ExtBot, "initialize", initialize), patch.object(ExtBot, "send_message", send), \
                patch.object(ExtBot, "answer_callback_query", noop), patch.object(ExtBot, "edit_message_text", edit), \
                patch.object(requests, "post", post):
            bot.main()
            app = apps[0]
            app.add_error_handler(on_error)
            await app.initialize()
            person = dict(id=42, is_bot=False, first_name="Sample")
            seq = 0

            async def submit(action):
                nonlocal seq
                seq += 1
                msg = {"message_id": seq, "date": 1700000000, "from": person,
                       "chat": {"id": 42, "type": "private"}, "text": action}
                payload = {"message": msg}
                if action.startswith("/"):
                    msg["entities"] = [dict(offset=0, length=len(action), type="bot_command")]
                if action in ("lang_" + lang, "agree"):
                    payload = {"callback_query": {"id": str(seq), "from": person,
                               "chat_instance": "test", "message": msg, "data": action}}
                await app.process_update(Update.de_json({"update_id": seq, **payload}, app.bot))
                self.assertFalse(errors)

            form = ["/start", "lang_" + lang, "agree", "Sample", "test@example.invalid", "Japan"]
            texts = bot.TEXTS[lang]
            for action in form[:3]:
                await submit(action)
            if state == "sold":
                self.assertNotIn("€", screens[0])
            else:
                for term in ("12", "900", "50%", "1800", "весны" if lang == "ru" else "mid-spring"):
                    self.assertIn(term, screens[0].replace(",", ""))
            if not legacy or state == "sold":
                self.assertEqual(screens[1], texts["agreed"])
                await submit(form[3])
                self.assertEqual(events[-1], texts["ask_email"])
                if failure:
                    await submit("bad-email")
                    self.assertEqual(events[-1], texts["invalid_email"])
                    self.assertFalse(calls)
                await submit(form[4])
                self.assertEqual(events[-1], texts["ask_country"])
                await submit(form[5])
                self.assertFalse({"surname", "phone", "address"}.intersection(calls[0]))
                if failure:
                    self.assertEqual(events[-1], texts["retry"])
                    self.assertNotIn("owner", events)
                    await submit("/retry")
                    self.assertEqual(calls[0], calls[1])
            else:
                self.assertFalse(calls)
                self.assertNotIn(texts["agreed"], screens)
            self.assertEqual(len(rows), 2 if legacy and state == "sold" else 1)
            self.assertEqual(rows[-1][1], lang)
            self.assertEqual(rows[-1][4:9], ["Sample", "", "", "test@example.invalid", "Japan"])
            if state == "sold":
                self.assertTrue(rows[-1][10].startswith(bot.NEXT_BATCH_ID + ":"))
            if state == "open":
                self.assertTrue(rows[-1][11])
                self.assertEqual(transcript[-1]["buttons"], [texts["contact"]])
            expected, duplicate = {
                "open": ("requested", "already_requested"),
                "waitlist": ("thank_you", "duplicate"),
                "sold": ("next", "next_duplicate")
            }[state]
            if failure == "timeout" or (legacy and state == "waitlist"):
                expected = duplicate
            self.assertTrue(transcript[-1]["text"].startswith(texts[expected]))
            preview = transcript[1:].copy()
            before = len(calls)
            for action in form[:3]:
                await submit(action)
            self.assertEqual(len(calls), before)
            self.assertTrue(transcript[-1]["text"].startswith(texts[duplicate]))
            self.assertEqual(events.count("owner"), int(expected != duplicate))
            await app.shutdown()
            return preview

    async def test_batch_states(self):
        for state in ("waitlist", "open", "sold"):
            for lang in ("ru", "en"):
                for legacy in (True, False):
                    with self.subTest(state=state, lang=lang, legacy=legacy):
                        await self.exercise(lang, None, state, legacy)

    async def test_languages(self):
        for lang in ("ru", "en"):
            for failure in ("503", "html", "timeout"):
                with self.subTest(lang=lang, failure=failure):
                    await self.exercise(lang, failure)


def run_webhook(data, rows):
    result = subprocess.run(["node", "test_webhook.js"], input=json.dumps([data, rows]),
                            text=True, capture_output=True, check=True)
    return json.loads(result.stdout)

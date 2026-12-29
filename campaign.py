"""Manual batch 6 launch commands. Never invoked by polling or on startup."""
import argparse
import asyncio
import logging
import os

import requests
from telegram import Bot
from telegram.error import Forbidden, TelegramError

from batch import OPENING
from bot import OWNER_ID


def ledger(step, results=None):
    response = requests.post(
        os.environ["SHEETS_WEBHOOK_URL"],
        json={"secret": os.environ["SHEETS_WEBHOOK_SECRET"], "action": "batch6",
              "step": step, "results": results},
        timeout=(5, 25),
    )
    response.raise_for_status()
    reply = response.json()
    expected = {"seal": "sealed", "claim": "claimed"}.get(step, "report")
    if reply.get("status") != expected:
        raise RuntimeError("Ledger rejected operation")
    return reply


async def deliver(client, index, chat, language):
    try:
        await client.send_message(chat_id=int(chat), text=OPENING[language])
        return index, "sent"
    except Forbidden:
        return index, "blocked"
    except TelegramError:
        return index, "unknown"


async def run(command):
    if command in ("seal", "report"):
        print(ledger(command))
        return
    async with Bot(os.environ["BOT_TOKEN"]) as client:
        if client.username.lower() != "magnitronlab_bot":
            raise RuntimeError("Unexpected bot")
        owner = await client.get_chat(OWNER_ID)
        if (owner.username or "").lower() != "low808" or owner.type != "private":
            raise RuntimeError("Verify test account")
        if command == "test":
            for message in OPENING.values():
                await client.send_message(chat_id=OWNER_ID, text="TEST · " + message)
            print("Owner test accepted: RU and EN")
            return
        if os.getenv("BATCH_STATE") != "open":
            raise RuntimeError("Pre-orders closed")
        pending = ledger("claim")["pending"]
        if not pending:
            print(ledger("report"))
            return
        if (len(pending) != 47 or len({int(row[1]) for row in pending}) != 47 or
                sum(row[2] == "ru" for row in pending) != 12 or
                any(row[2] not in OPENING or int(row[1]) == OWNER_ID for row in pending)):
            raise RuntimeError("Review audience")
        for start in range(0, len(pending), 20):
            if start:
                await asyncio.sleep(1.1)
            outcomes = await asyncio.gather(*(deliver(client, *row) for row in pending[start:start + 20]))
            print(ledger("finish", outcomes))


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["test", "seal", "report", "send-batch6"])
    try:
        asyncio.run(run(parser.parse_args().command))
    except Exception as error:
        raise SystemExit(f"Stopped ({type(error).__name__}). Check the campaign report before resuming.") from None

import asyncio
from batch import TERMS
import re
import os
import requests
from datetime import datetime
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters, ConversationHandler

# Константы для состояний разговора
CHOOSING_LANGUAGE, WAITING_NAME, WAITING_EMAIL, WAITING_COUNTRY, WAITING_RETRY = range(5)

# ID владельца бота для уведомлений
OWNER_ID = 215798032

# Stable identifier for this production run
BATCH_STATE = os.getenv("BATCH_STATE", "waitlist")
if BATCH_STATE not in {"waitlist", "open", "sold"}:
    raise ValueError("Invalid BATCH_STATE")
BATCH_ID = "magnitron-2-spring-2027"
NEXT_BATCH_ID = "magnitron-2-after-6"

TEXTS = {
    'ru': {
        'welcome': "*Magnitron-2 · Партия №6*\nЛист ожидания",
        'choose_language': "Выберите язык / Choose language:",
        'conditions': (
            "Как только откроется предзаказ, вы получите уведомление в этом чате.\n\n"
            "Запись в лист ожидания бесплатна и не гарантирует бронь. "
            "Аппарат закрепляется за вами после внесения предоплаты.\n\n"
            f"{TERMS['ru']}"
        ),
        'contact': "Написать Ильдару",
        'open': "*Magnitron-2 · Партия №6*\nПредзаказ открыт\n\n"
                "Если вы уже в листе ожидания, повторно заполнять анкету не нужно. Аппарат закрепляется за вами после внесения предоплаты.",
        'apply': "Оставить заявку",
        'requested': "Ваша заявка принята.",
        'already_requested': "Ваша заявка уже принята.",
        'payment': "Чтобы уточнить наличие и получить реквизиты, напишите Ильдару @low808. "
                   "Аппарат закрепляется за вами после внесения предоплаты (€900).",
        'sold': "*Magnitron-2 · Партия №6*\nВсе 12 аппаратов проданы.\n\n"
                "Оставьте заявку на следующую партию. Уведомление об открытии предзаказа придёт в этот чат.",
        'next': "Вы в листе ожидания следующей партии.",
        'next_duplicate': "Вы уже в списке на следующую партию.",
        'agree': "Оставить заявку",
        'think': "В другой раз",
        'agreed': "1/3 · Как вас зовут?",
        'thinking': "Если решите записаться, отправьте /start.",
        'ask_email': "2/3 · Оставьте адрес электронной почты.",
        'invalid_email': "Кажется, в адресе опечатка. Проверьте его и отправьте ещё раз.",
        'ask_country': "3/3 · В какую страну отправлять аппарат?",
        'thank_you': "Вы в листе ожидания партии №6.",
        'duplicate': "Вы уже в листе ожидания партии №6.",
        'next_steps': "Как только откроется предзаказ, вы получите уведомление в этом чате.\n\nПо всем вопросам можно написать Ильдару @low808.",
        'retry': "Не удалось проверить, сохранилась ли заявка. Отправьте /retry, чтобы попробовать ещё раз. "
                 "Заново заполнять анкету не нужно.\n\nВыйти: /cancel",
        'cancelled': "Чтобы начать заново, отправьте /start."
    },
    'en': {
        'welcome': "*Magnitron-2 · Batch #6*\nWaitlist",
        'conditions': (
            "Joining is free and doesn’t reserve a unit. We’ll notify everyone at the same time when pre-orders open. "
            "We reserve units in the order deposits arrive.\n\n"
            f"{TERMS['en']}"
        ),
        'contact': "Message @low808",
        'open': "*Magnitron-2 · Batch #6*\nPre-orders are open\n\n"
                "We reserve units in the order deposits arrive. If you’re on the waitlist, you can skip the form.",
        'apply': "Request a pre-order",
        'requested': "Your pre-order request is saved.",
        'already_requested': "We already have your pre-order request.",
        'payment': "Message @low808 to check availability and get payment details. Your unit is reserved once we receive the €900 deposit.",
        'sold': "*Magnitron-2 · Batch #6*\nAll 12 units have sold.\n\n"
                "Join the waitlist for the next batch. Joining is free and doesn’t reserve a unit.",
        'next': "You’re on the waitlist for the next batch.",
        'next_duplicate': "You’re already on the waitlist for the next batch.",
        'agree': "Join the waitlist",
        'think': "Maybe later",
        'agreed': "1/3 · What’s your name?",
        'thinking': "Send /start when you’re ready to join.",
        'ask_email': "2/3 · What’s your email address?",
        'invalid_email': "Please check your email address and enter it again.",
        'ask_country': "3/3 · Delivery country?",
        'thank_you': "You’re on the waitlist for batch #6.",
        'duplicate': "You’re already on the waitlist for this batch.",
        'next_steps': (
            "We’ll message you here when pre-orders open. No action needed for now.\n\n"
            "Questions? @low808"
        ),
        'retry': "We couldn’t confirm your entry. Send /retry to try again with the same details or /cancel to exit.",
        'cancelled': "Conversation ended. Send /start to begin again."
    }
}


def save_to_sheets(data):
    url = os.getenv("SHEETS_WEBHOOK_URL")
    secret = os.getenv("SHEETS_WEBHOOK_SECRET")
    if not url or not secret:
        return None

    batch = NEXT_BATCH_ID if BATCH_STATE == "sold" else BATCH_ID
    key = f"{batch}:{data['user_id']}"
    try:
        response = requests.post(url, json={**data, "state": BATCH_STATE, "key": key, "secret": secret},
                                 timeout=(4, 15))
        response.raise_for_status()
        result = response.json()
    except (requests.RequestException, ValueError):
        return None

    if isinstance(result, dict) and result.get("key") == key:
        if result.get("status") == "missing" and data["action"] == "begin":
            return "missing"
        if result.get("status") in ("saved", "duplicate"):
            return result["status"]
    return None


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик команды /start"""
    context.user_data.clear()
    user = update.effective_user
    username = user.username if user.username else "Не указан"
    
    # Сохраняем username в контексте
    context.user_data['username'] = username
    context.user_data['user_id'] = user.id
    context.user_data['timestamp'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    # Показываем выбор языка
    keyboard = [
        [
            InlineKeyboardButton("🇷🇺 Русский", callback_data='lang_ru'),
            InlineKeyboardButton("🇬🇧 English", callback_data='lang_en')
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        TEXTS['ru']['choose_language'],
        reply_markup=reply_markup
    )
    
    return CHOOSING_LANGUAGE

async def language_selected(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка выбора языка"""
    query = update.callback_query
    await query.answer()
    
    lang = query.data.split('_')[1]  # 'ru' или 'en'
    context.user_data['language'] = lang
    
    t = TEXTS[lang]
    
    if BATCH_STATE == 'open':
        welcome_text = f"{t['open']}\n\n{TERMS[lang]}"
    elif BATCH_STATE == 'sold':
        welcome_text = t['sold']
    else:
        welcome_text = f"{t['welcome']}\n\n{t['conditions']}"

    keyboard = [
        [InlineKeyboardButton(t['apply' if BATCH_STATE == 'open' else 'agree'], callback_data='agree')],
        [InlineKeyboardButton(t['think'], callback_data='think')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(welcome_text, parse_mode='Markdown', reply_markup=reply_markup)

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик нажатий на кнопки"""
    query = update.callback_query
    await query.answer()
    
    lang = context.user_data.get('language', 'ru')
    t = TEXTS[lang]
    
    if 'language' not in context.user_data:
        return CHOOSING_LANGUAGE

    if query.data == 'agree':
        return await submit_order(update, context)
    
    elif query.data == 'think':
        await query.edit_message_text(t['thinking'])
        return ConversationHandler.END

async def receive_name(update, context):
    texts = TEXTS[context.user_data['language']]
    name = update.message.text.strip()
    if not name:
        await update.message.reply_text(texts['agreed'])
        return WAITING_NAME
    context.user_data['name'] = name
    await update.message.reply_text(texts['ask_email'])
    return WAITING_EMAIL


async def receive_email(update, context):
    texts = TEXTS[context.user_data['language']]
    email = update.message.text.strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        await update.message.reply_text(texts['invalid_email'])
        return WAITING_EMAIL
    context.user_data['email'] = email
    await update.message.reply_text(texts['ask_country'])
    return WAITING_COUNTRY


async def receive_country(update, context):
    country = update.message.text.strip()
    if not country:
        await update.message.reply_text(TEXTS[context.user_data['language']]['ask_country'])
        return WAITING_COUNTRY
    context.user_data['country'] = country
    return await submit_order(update, context)


async def submit_order(update, context):
    lang = context.user_data.get('language', 'ru')
    
    texts = TEXTS[lang]
    data = context.user_data
    action = 'save' if 'country' in data else 'begin'
    result = await asyncio.to_thread(save_to_sheets, {**data, 'action': action})
    reply = update.callback_query.edit_message_text if update.callback_query else update.message.reply_text
    if result is None:
        await reply(texts['retry'])
        return WAITING_RETRY
    if result == 'missing':
        await reply(texts['agreed'])
        return WAITING_NAME

    if result == 'saved' and update.effective_user.id != OWNER_ID:
        label = {'open': 'Предзаказ №6', 'sold': 'Лист следующей партии',
                 'waitlist': 'Лист ожидания №6'}[BATCH_STATE]
        notification = f"Magnitron-2 · {label} · {lang.upper()}\n"
        if action == 'save':
            notification += (f"Имя: {data['name']}\nEmail: {data['email']}\n"
                             f"Страна доставки: {data['country']}\n")
        notification += f"Telegram: {data['username']} · {data['user_id']}\n{data['timestamp']}"
        try:
            await context.bot.send_message(chat_id=OWNER_ID, text=notification)
        except Exception:
            print("Не удалось уведомить владельца о сохранённой заявке")

    duplicate = result == 'duplicate'
    markup = None
    if BATCH_STATE == 'open':
        message = 'already_requested' if duplicate else 'requested'
        follow_up = texts['payment']
        contact = InlineKeyboardButton(texts['contact'], url="https://t.me/low808")
        markup = InlineKeyboardMarkup([[contact]])
    else:
        if BATCH_STATE == 'sold':
            message = 'next_duplicate' if duplicate else 'next'
        else:
            message = 'duplicate' if duplicate else 'thank_you'
        follow_up = texts['next_steps']
    await reply(f"{texts[message]}\n\n{follow_up}", reply_markup=markup)
    context.user_data.clear()
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Отмена диалога"""
    lang = context.user_data.get('language', 'ru')
    context.user_data.clear()
    await update.message.reply_text(TEXTS[lang]['cancelled'], parse_mode='Markdown')
    return ConversationHandler.END

def main():
    """Запуск бота"""
    TOKEN = os.getenv('BOT_TOKEN')
    
    application = Application.builder().token(TOKEN).build()
    
    # Настройка ConversationHandler
    conv_handler = ConversationHandler(
        entry_points=[CommandHandler('start', start)],
        states={
            CHOOSING_LANGUAGE: [
                CallbackQueryHandler(language_selected, pattern='^lang_(ru|en)$'),
                CallbackQueryHandler(button_callback, pattern='^(agree|think)$'),
            ],
            WAITING_RETRY: [CommandHandler('retry', submit_order)],
            WAITING_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_name)],
            WAITING_EMAIL: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_email)],
            WAITING_COUNTRY: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_country)],
        },
        fallbacks=[
            CommandHandler('cancel', cancel),
        ],
        allow_reentry=True
    )
    
    application.add_handler(conv_handler)
    
    print("🤖 Бот запущен!")
    print(f"📊 Заказы сохраняются в Google Sheets")
    
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()

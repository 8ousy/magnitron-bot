"""Public terms shared by the Telegram flow and the offline announcement."""
TERMS = {
    "ru": (
        "Тираж: 12 аппаратов\nГотовность: середина весны\n"
        "Цена: €1800\n"
        "Предоплата: €900 (50%)\n\n"
        "Оплата в евро или в рублях по курсу на день оплаты.\n"
        "Стоимость доставки рассчитывается при отправке."
    ),
    "en": (
        "Batch size: 12 units\n"
        "Estimated completion: mid-spring\n"
        "Price: €1,800\n"
        "Deposit: €900 (50%)\n\n"
        "Shipping is calculated at dispatch. Local taxes are extra."
    ),
}

OPENING = {
    "ru": (
        "Magnitron-2 · Партия №6\nПредзаказ открыт\n\n"
        f"{TERMS['ru']}\n\n"
        "Чтобы уточнить наличие и получить реквизиты, напишите Ильдару @low808.\n\n"
        "Аппарат закрепляется за вами после внесения предоплаты."
    ),
    "en": (
        "Magnitron-2 · Batch #6\nPre-orders are open\n\n"
        f"{TERMS['en']}\n\n"
        "Message Ildar @low808 to check availability and get payment details.\n\n"
        "Your unit is reserved once we receive your deposit."
    ),
}

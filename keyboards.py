"""Inline-клавиатуры Telegram в виде обычных словарей TeleBot.

Без импорта telebot: сервисный слой остаётся проверяемым без библиотеки и сети.
"""


def _button(text: str, data: str) -> dict:
    return {"text": text, "callback_data": data}


def _markup(rows: list[list[dict]]) -> dict:
    return {"inline_keyboard": rows}


def main_menu() -> dict:
    return _markup(
        [
            [_button("✈️ Создать новое путешествие", "menu:newtrip")],
            [_button("🧳 Мои путешествия", "menu:trips"), _button("💰 Баланс", "menu:balance")],
            [_button("📜 История расходов", "menu:history"), _button("💱 Изменить курс", "menu:setrate")],
        ]
    )


def rate_confirm() -> dict:
    return _markup([[_button("✅ Подходит", "rate:ok"), _button("✏️ Введу вручную", "rate:manual")]])


def expense_confirm() -> dict:
    return _markup([[_button("✅ Да, это расход", "expense:yes"), _button("❌ Нет", "expense:no")]])


def trips_list(trips: list[tuple[int, str, bool]]) -> dict:
    rows = []
    for trip_id, title, active in trips:
        mark = "· активное" if active else ""
        rows.append([_button(f"{title}{mark}", f"trip:{trip_id}")])
    rows.append([_button("🏠 Главное меню", "menu:home")])
    return _markup(rows)


def back_to_menu() -> dict:
    return _markup([[{"text": "🏠 Главное меню", "callback_data": "menu:home"}]])

"""Тексты бота и форматирование сумм."""


def money(value: float, digits: int = 2) -> str:
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",")


def amount(currency: str, value: float, digits: int = 2) -> str:
    return f"{money(value, digits)} {currency}"


WELCOME = (
    "Привет! Я финансовый помощник для путешествий.\n\n"
    "Помогаю:\n"
    "• создавать кошельки под разные страны;\n"
    "• конвертировать валюты по актуальному курсу;\n"
    "• вести расходы и показывать остаток в двух валютах.\n\n"
    "Выберите действие — кнопки ниже. Команды тоже работают: "
    "/newtrip, /switch, /balance, /history, /setrate"
)

ASK_FROM_COUNTRY = "Из какой страны отправляетесь? Например: Россия."
ASK_TO_COUNTRY = "Куда едете? Например: Китай, Турция, Италия."
ASK_AMOUNT = "Сколько берёте с собой в {currency}? Напишите число, например 4000."
ASK_MANUAL_RATE = (
    "Введите курс вручную: сколько {from_currency} дают за 1 {to_currency}.\n"
    "Например, 12,8 — если в обменнике за 1 {to_currency} дают 12,8 {from_currency}."
)
ASK_NEW_RATE = "Введите новый курс: сколько {from_currency} за 1 {to_currency}."

COUNTRY_NOT_FOUND = "Не знаю такую страну. Напишите название просто: Россия, Китай, Турция, Италия."
NUMBER_ERROR = "Нужна сумма числом. Например: 250 или 250,50."
RATE_ERROR = "Курс должен быть положительным числом. Например: 12,8."
NO_TRIP = "Активного путешествия нет. Создайте его: /newtrip или кнопка «Создать новое путешествие»."
NO_TRIPS = "Путешествий пока нет. Нажмите «Создать новое путешествие»."
NO_EXPENSES = "Расходов в этом путешествии пока нет."
API_ERROR = "Курс получить не удалось: {reason}\nМожно ввести курс вручную."
FALLBACK = "Не понял. Выберите действие кнопкой или отправьте /start."
NOT_A_NUMBER_AS_EXPENSE = (
    "Не понял сообщение. Пришлите число — я посчитаю его как расход в валюте страны пребывания."
)


def rate_offer(from_currency: str, to_currency: str, rate: float, as_of: str) -> str:
    """rate — сколько домашней валюты стоит 1 единица валюты страны пребывания."""
    return (
        f"Курс на {as_of}: 1 {to_currency} = {money(rate, 2)} {from_currency}.\n"
        "Подходит? Можно ввести курс вручную (например, курс местного обменника)."
    )


def trip_created(
    from_country: str,
    to_country: str,
    from_currency: str,
    to_currency: str,
    rate: float,
    balance_from: float,
    balance_to: float,
) -> str:
    return (
        f"Путешествие «{from_country} → {to_country}» создано.\n"
        f"Курс: 1 {to_currency} = {money(rate, 2)} {from_currency}\n"
        f"Стартовый баланс: {amount(from_currency, balance_from)} ≈ {amount(to_currency, balance_to)}\n\n"
        "Присылайте любую сумму — посчитаю её как расход в "
        f"{to_currency} и переведу в {from_currency}."
    )


def conversion_offer(
    amount_to: float, to_currency: str, amount_from: float, from_currency: str, rate: float
) -> str:
    return (
        f"{amount(to_currency, amount_to)} = {amount(from_currency, amount_from)}\n"
        f"По курсу путешествия: 1 {to_currency} = {money(rate, 2)} {from_currency}\n\n"
        "Учесть как расход?"
    )


def expense_saved(balance_to: float, to_currency: str, balance_from: float, from_currency: str) -> str:
    return (
        "Расход записан.\n"
        f"Остаток: {amount(to_currency, balance_to)} = {amount(from_currency, balance_from)}"
    )


def balance_by_rate(
    trip_title: str, rate: float, from_currency: str, to_currency: str,
    balance_to: float, balance_from: float, spent_to: float, spent_from: float,
) -> str:
    return (
        f"Баланс «{trip_title}»\n"
        f"Курс: 1 {to_currency} = {money(rate, 2)} {from_currency}\n"
        f"Остаток: {amount(to_currency, balance_to)} = {amount(from_currency, balance_from)}\n"
        f"Потрачено: {amount(to_currency, spent_to)} = {amount(from_currency, spent_from)}"
    )


def history(
    trip_title: str,
    items: list[tuple[str, float, str, float]],
    to_currency: str,
    total_from: float,
    from_currency: str,
) -> str:
    if not items:
        return NO_EXPENSES
    lines = [f"История расходов «{trip_title}» (последние {len(items)}):", ""]
    for created_at, amount_to, _to_currency, amount_from in items:
        lines.append(
            f"• {created_at} — {amount(to_currency, amount_to)} = {amount(from_currency, amount_from)}"
        )
    lines.append("")
    lines.append(f"Итого: {amount(from_currency, total_from)}")
    return "\n".join(lines)

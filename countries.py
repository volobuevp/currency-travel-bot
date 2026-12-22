"""Страны и их валюты: бот спрашивает страну, валюту определяет сам."""

from dataclasses import dataclass

DEFAULT_RATE_CURRENCIES = ("RUB", "USD", "EUR", "CNY", "GBP", "TRY", "KZT", "GEL", "AED", "THB", "RSD")


@dataclass(frozen=True)
class Country:
    name: str
    currency: str


COUNTRIES: tuple[Country, ...] = (
    Country("Россия", "RUB"),
    Country("Беларусь", "BYN"),
    Country("Казахстан", "KZT"),
    Country("Армения", "AMD"),
    Country("Грузия", "GEL"),
    Country("Турция", "TRY"),
    Country("ОАЭ", "AED"),
    Country("Сербия", "RSD"),
    Country("Китай", "CNY"),
    Country("Таиланд", "THB"),
    Country("Вьетнам", "VND"),
    Country("Индия", "INR"),
    Country("Япония", "JPY"),
    Country("Великобритания", "GBP"),
    Country("Швейцария", "CHF"),
    Country("США", "USD"),
    Country("Италия", "EUR"),
    Country("Испания", "EUR"),
    Country("Франция", "EUR"),
    Country("Германия", "EUR"),
    Country("Греция", "EUR"),
    Country("Португалия", "EUR"),
    Country("Кипр", "EUR"),
    Country("Хорватия", "EUR"),
    Country("Черногория", "EUR"),
    Country("Словения", "EUR"),
    Country("Австрия", "EUR"),
    Country("Нидерланды", "EUR"),
    Country("Финляндия", "EUR"),
)

_ALIASES = {
    "рф": "Россия",
    "россия": "Россия",
    "казахстан": "Казахстан",
    "турция": "Турция",
    "турции": "Турция",
    "оаэ": "ОАЭ",
    "эмираты": "ОАЭ",
    "китай": "Китай",
    "китая": "Китай",
    "тайланд": "Таиланд",
    "тайланда": "Таиланд",
    "грузия": "Грузия",
    "грузии": "Грузия",
    "армения": "Армения",
    "беларусь": "Беларусь",
    "белоруссия": "Беларусь",
    "сербия": "Сербия",
    "италия": "Италия",
    "италии": "Италия",
    "испания": "Испания",
    "греция": "Греция",
    "португалия": "Португалия",
    "кипр": "Кипр",
    "черногория": "Черногория",
    "сша": "США",
    "америка": "США",
    "япония": "Япония",
    "вьетнам": "Вьетнам",
    "индия": "Индия",
}


def _normalize(text: str) -> str:
    return (text or "").strip().lower().replace("ё", "е")


def find_country(text: str) -> Country | None:
    """Ищет страну по названию: точное, по алиасу или по началу слова."""
    key = _normalize(text)
    if not key:
        return None
    key = _ALIASES.get(key, key)
    key = _normalize(key)

    for country in COUNTRIES:
        if _normalize(country.name) == key:
            return country
    for country in COUNTRIES:
        if _normalize(country.name).startswith(key) and len(key) >= 3:
            return country
    return None


def country_names() -> str:
    """Короткая подсказка для сообщения бота."""
    return ", ".join(country.name for country in COUNTRIES)

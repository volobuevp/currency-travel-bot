"""Офлайн-демонстрация полного сценария бота — без Telegram и без ключа API.

    python demo.py

Показывает тот же текст и те же кнопки, что человек увидит в Telegram:
создание путешествия, курс, стартовый баланс, расход, баланс, история.
"""

import sys

from current_api import CurrencyApi
from database import Database
from service import Reply, TravelWallet


def show(reply: Reply) -> None:
    print(reply.text)
    if reply.markup:
        labels = [button["text"] for row in reply.markup["inline_keyboard"] for button in row]
        print(f"[кнопки: {' | '.join(labels)}]")
    print()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    wallet = TravelWallet(db=Database(":memory:"), api=CurrencyApi(offline=True))
    user = 424242

    print("=== Пользователь открыл бота (офлайн-курсы из data/live.json)\n")
    show(wallet.handle_message(user, "/start"))

    print("=== Создаём путешествие: Россия → Китай\n")
    show(wallet.handle_callback(user, "menu:newtrip"))
    show(wallet.handle_message(user, "Россия"))
    show(wallet.handle_message(user, "Китай"))
    show(wallet.handle_callback(user, "rate:ok"))
    show(wallet.handle_message(user, "4000"))

    print("=== Тратим 50 CNY на обед\n")
    show(wallet.handle_message(user, "50"))
    show(wallet.handle_callback(user, "expense:yes"))

    print("=== Отчёты\n")
    show(wallet.handle_message(user, "/balance"))
    show(wallet.handle_message(user, "/history"))

    print("=== Курс местного обменника: 1 CNY = 12,9 RUB — фиксируем вручную\n")
    show(wallet.handle_message(user, "/setrate"))
    show(wallet.handle_message(user, "12,9"))

    print("=== Ещё расход: 80 CNY\n")
    show(wallet.handle_message(user, "80"))
    show(wallet.handle_callback(user, "expense:yes"))

    print("=== Ошибки, которые бот объясняет\n")
    show(wallet.handle_message(user, "Россия"))       # не число там, где ждём сумму
    show(wallet.handle_message(user, "/newtrip"))
    show(wallet.handle_message(user, "Марс"))          # страна не найдена

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

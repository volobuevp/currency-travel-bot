"""Точка входа: Telegram-бот на pyTelegramBotAPI (polling).

Вся логика — в service.py. Здесь только приём сообщений и кнопок.

Запуск:
    python bot.py

Токен берётся из .env: TELEGRAM_BOT_TOKEN (получается у @BotFather).
Ключ курсов: CURRENCY_API_KEY. Без ключа бот скажет об этом, а сценарий
можно посмотреть офлайн: python demo.py
"""

import os
import sys

from dotenv import load_dotenv

from current_api import CurrencyApi
from database import Database
from service import Reply, TravelWallet

load_dotenv()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    token = (os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not token:
        print("Не задан TELEGRAM_BOT_TOKEN. Скопируйте .env.example в .env и вставьте токен от @BotFather.")
        return 1

    import telebot
    from telebot import types

    bot = telebot.TeleBot(token)
    service = TravelWallet(db=Database("wallet.db"), api=CurrencyApi())

    def markup(reply: Reply):
        if not reply.markup:
            return None
        return types.InlineKeyboardMarkup.de_json(reply.markup)

    @bot.message_handler(func=lambda message: True)
    def on_message(message) -> None:
        reply = service.handle_message(message.from_user.id, message.text or "")
        bot.send_message(message.chat.id, reply.text, reply_markup=markup(reply))

    @bot.callback_query_handler(func=lambda call: True)
    def on_callback(call) -> None:
        reply = service.handle_callback(call.from_user.id, call.data or "")
        bot.answer_callback_query(call.id)
        bot.send_message(call.message.chat.id, reply.text, reply_markup=markup(reply))

    print("Бот запущен. Остановить — Ctrl+C.")
    bot.infinity_polling(skip_pending=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

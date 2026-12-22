"""Офлайн-тесты сценариев бота: сеть и Telegram не нужны."""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from countries import find_country  # noqa: E402
from current_api import Conversion, CurrencyApi, CurrencyApiError  # noqa: E402
from database import Database  # noqa: E402
from service import TravelWallet  # noqa: E402

USER = 100
# Курс из записанного ответа: считаем его один раз, чтобы тесты не зависели от константы.
RATE_CNY_RUB = CurrencyApi(offline=True).convert(1.0, "CNY", "RUB").rate


class FailingApi(CurrencyApi):
    """API, который всегда падает — проверяем уход на ручной курс."""

    def convert(self, amount: float, source: str, target: str) -> Conversion:
        raise CurrencyApiError("Сервис курсов временно недоступен.")


def make_wallet(api: CurrencyApi | None = None) -> TravelWallet:
    return TravelWallet(db=Database(":memory:"), api=api or CurrencyApi(offline=True))


def create_trip(wallet: TravelWallet, user: int = USER, from_country="Россия", to_country="Китай", amount="4000"):
    wallet.handle_message(user, "/newtrip")
    wallet.handle_message(user, from_country)
    wallet.handle_message(user, to_country)
    wallet.handle_callback(user, "rate:ok")
    return wallet.handle_message(user, amount)


class CountryTests(unittest.TestCase):
    def test_find_by_name(self) -> None:
        self.assertEqual(find_country("Китай").currency, "CNY")

    def test_find_by_alias_and_case(self) -> None:
        self.assertEqual(find_country("  рф ").currency, "RUB")
        self.assertEqual(find_country("китая").currency, "CNY")

    def test_unknown(self) -> None:
        self.assertIsNone(find_country("Марс"))


class OfflineApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.api = CurrencyApi(offline=True)

    def test_cross_rate_through_ruble(self) -> None:
        conversion = self.api.convert(1.0, "CNY", "RUB")
        self.assertAlmostEqual(conversion.rate, 12.45, places=1)

    def test_amount_scales(self) -> None:
        self.assertAlmostEqual(self.api.convert(100, "CNY", "RUB").result, 100 * 12.45, places=0)

    def test_same_currency(self) -> None:
        self.assertAlmostEqual(self.api.convert(5, "RUB", "RUB").result, 5.0)

    def test_negative_amount_rejected(self) -> None:
        with self.assertRaises(CurrencyApiError):
            self.api.convert(-1, "CNY", "RUB")

    def test_live_mode_without_key_is_explained(self) -> None:
        api = CurrencyApi(offline=False)
        with self.assertRaises(CurrencyApiError) as ctx:
            api.convert(1, "CNY", "RUB")
        self.assertIn("CURRENCY_API_KEY", str(ctx.exception))


class TripFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.wallet = make_wallet()

    def test_start_shows_menu(self) -> None:
        reply = self.wallet.handle_message(USER, "/start")
        self.assertIn("путешествий", reply.text)
        self.assertIsNotNone(reply.markup)

    def test_trip_created_with_balances(self) -> None:
        reply = create_trip(self.wallet)
        self.assertIn("создано", reply.text)
        trip = self.wallet.db.active_trip(USER)
        self.assertIsNotNone(trip)
        self.assertEqual(trip.from_currency, "RUB")
        self.assertEqual(trip.to_currency, "CNY")
        self.assertAlmostEqual(trip.balance_from, 4000.0)
        self.assertAlmostEqual(trip.balance_to, 4000 / RATE_CNY_RUB, places=2)

    def test_unknown_country_asked_again(self) -> None:
        self.wallet.handle_message(USER, "/newtrip")
        reply = self.wallet.handle_message(USER, "Марс")
        self.assertIn("Не знаю такую страну", reply.text)
        reply = self.wallet.handle_message(USER, "Россия")
        self.assertIn("Куда едете", reply.text)

    def test_manual_rate_when_api_fails(self) -> None:
        wallet = make_wallet(FailingApi())
        wallet.handle_message(USER, "/newtrip")
        wallet.handle_message(USER, "Россия")
        reply = wallet.handle_message(USER, "Китай")
        self.assertIn("ввести курс вручную", reply.text)
        wallet.handle_message(USER, "12,8")
        wallet.handle_message(USER, "4000")
        trip = wallet.db.active_trip(USER)
        self.assertAlmostEqual(trip.rate, 12.8)
        self.assertAlmostEqual(trip.balance_to, 4000 / 12.8, places=1)

    def test_bad_amount(self) -> None:
        reply = create_trip(self.wallet, amount="много")
        self.assertIn("Нужна сумма числом", reply.text)
        # бот остаётся в ожидании суммы и просит число ещё раз
        reply = self.wallet.handle_message(USER, "ещё раз")
        self.assertIn("Нужна сумма числом", reply.text)

    def test_same_currency_trip(self) -> None:
        create_trip(self.wallet, from_country="Россия", to_country="Россия")
        trip = self.wallet.db.active_trip(USER)
        self.assertEqual(trip.rate, 1.0)
        self.assertAlmostEqual(trip.balance_to, trip.balance_from)


class ExpenseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.wallet = make_wallet()
        create_trip(self.wallet)

    def test_expense_preview_and_save(self) -> None:
        preview = self.wallet.handle_message(USER, "50")
        self.assertIn("Учесть как расход", preview.text)
        saved = self.wallet.handle_callback(USER, "expense:yes")

        trip = self.wallet.db.active_trip(USER)
        self.assertAlmostEqual(trip.balance_to, 4000 / RATE_CNY_RUB - 50, places=2)
        self.assertIn("Расход записан", saved.text)
        self.assertEqual(self.wallet.db.expense_count(trip.id), 1)

    def test_expense_cancel(self) -> None:
        self.wallet.handle_message(USER, "50")
        self.wallet.handle_callback(USER, "expense:no")
        trip = self.wallet.db.active_trip(USER)
        self.assertEqual(self.wallet.db.expense_count(trip.id), 0)
        self.assertAlmostEqual(trip.balance_to, 4000 / RATE_CNY_RUB, places=2)

    def test_history_shows_entry(self) -> None:
        self.wallet.handle_message(USER, "80")
        self.wallet.handle_callback(USER, "expense:yes")
        reply = self.wallet.handle_message(USER, "/history")
        self.assertIn("CNY", reply.text)
        self.assertIn("Итого", reply.text)

    def test_balance_without_expenses(self) -> None:
        reply = self.wallet.handle_message(USER, "/balance")
        self.assertIn("Потрачено: 0,00 CNY", reply.text)

    def test_negative_expense_rejected(self) -> None:
        reply = self.wallet.handle_message(USER, "-10")
        self.assertIn("сумма", reply.text.lower())

    def test_set_rate_recalculates_home_balance(self) -> None:
        self.wallet.handle_message(USER, "50")
        self.wallet.handle_callback(USER, "expense:yes")
        self.wallet.handle_message(USER, "/setrate")
        self.wallet.handle_message(USER, "12,9")
        trip = self.wallet.db.active_trip(USER)
        self.assertAlmostEqual(trip.rate, 12.9)
        self.assertAlmostEqual(trip.balance_from, trip.balance_to * 12.9, places=2)


class MultiTripTests(unittest.TestCase):
    def setUp(self) -> None:
        self.wallet = make_wallet()

    def test_second_trip_becomes_active(self) -> None:
        create_trip(self.wallet)
        first = self.wallet.db.active_trip(USER)
        create_trip(self.wallet, to_country="Турция")
        second = self.wallet.db.active_trip(USER)
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(second.to_currency, "TRY")

    def test_switch_back(self) -> None:
        create_trip(self.wallet)
        first = self.wallet.db.active_trip(USER)
        create_trip(self.wallet, to_country="Турция")
        self.wallet.handle_message(USER, "/switch")
        reply = self.wallet.handle_callback(USER, f"trip:{first.id}")
        self.assertIn("Активное путешествие", reply.text)
        self.assertEqual(self.wallet.db.active_trip(USER).id, first.id)

    def test_users_are_isolated(self) -> None:
        create_trip(self.wallet, user=1)
        reply = self.wallet.handle_message(2, "/balance")
        self.assertIn("Активного путешествия нет", reply.text)

    def test_foreign_trip_cannot_be_switched(self) -> None:
        create_trip(self.wallet, user=1)
        trip = self.wallet.db.active_trip(1)
        reply = self.wallet.handle_callback(2, f"trip:{trip.id}")
        self.assertIn("не найдено", reply.text)

    def test_no_trips_message(self) -> None:
        reply = self.wallet.handle_message(USER, "/switch")
        self.assertIn("Путешествий пока нет", reply.text)


if __name__ == "__main__":
    unittest.main(verbosity=2)

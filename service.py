"""Логика финансового помощника, не завязанная на Telegram.

bot.py только принимает сообщения и нажатия и отдаёт сюда текст/кнопки.
Благодаря этому весь сценарий проверяется офлайн — demo.py и тесты.
"""

import datetime as dt
import re
from dataclasses import dataclass, field

import keyboards
import texts
from countries import find_country
from current_api import Conversion, CurrencyApi, CurrencyApiError
from database import Database, Trip

STEP_FROM_COUNTRY = "from_country"
STEP_TO_COUNTRY = "to_country"
STEP_AMOUNT = "amount"
STEP_MANUAL_RATE = "manual_rate"
STEP_NEW_RATE = "new_rate"

NUMBER_RE = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*$")
MAX_AMOUNT = 1_000_000_000


@dataclass(frozen=True)
class Reply:
    text: str
    markup: dict | None = None


@dataclass
class _Draft:
    from_country: str = ""
    to_country: str = ""
    from_currency: str = ""
    to_currency: str = ""
    rate: float = 0.0


@dataclass
class _State:
    step: str | None = None
    draft: _Draft = field(default_factory=_Draft)
    pending: Conversion | None = None


class TravelWallet:
    def __init__(
        self,
        db: Database,
        api: CurrencyApi,
        rate_api: CurrencyApi | None = None,
    ) -> None:
        self.db = db
        # rate_api — источник курса при создании путешествия; по умолчанию тот же.
        self.rate_api = rate_api or api
        self._states: dict[int, _State] = {}

    # --- сообщения --------------------------------------------------------

    def handle_message(self, user_id: int, raw_text: str) -> Reply:
        text = (raw_text or "").strip()
        low = text.lower()
        state = self._state(user_id)

        if low in {"/start", "start", "меню", "menu"}:
            state.step = None
            return Reply(texts.WELCOME, keyboards.main_menu())

        if low.startswith("/newtrip"):
            return self._start_new_trip(user_id)
        if low.startswith("/balance"):
            return self._balance(user_id)
        if low.startswith("/history"):
            return self._history(user_id)
        if low.startswith("/switch"):
            return self._trips(user_id)
        if low.startswith("/setrate"):
            return self._ask_new_rate(user_id)

        if state.step:
            return self._continue_step(user_id, text)

        trip = self.db.active_trip(user_id)
        if trip is None:
            return Reply(texts.NO_TRIP, keyboards.main_menu())

        return self._expense_preview(user_id, text, trip)

    def handle_callback(self, user_id: int, data: str) -> Reply:
        state = self._state(user_id)

        if data == "menu:home":
            state.step = None
            return Reply(texts.WELCOME, keyboards.main_menu())
        if data == "menu:newtrip":
            return self._start_new_trip(user_id)
        if data == "menu:trips":
            return self._trips(user_id)
        if data == "menu:balance":
            return self._balance(user_id)
        if data == "menu:history":
            return self._history(user_id)
        if data == "menu:setrate":
            return self._ask_new_rate(user_id)

        if data.startswith("trip:"):
            return self._switch_trip(user_id, int(data.split(":", 1)[1]))

        if data == "rate:ok":
            return self._rate_accepted(user_id)
        if data == "rate:manual":
            state.step = STEP_MANUAL_RATE
            return Reply(
                texts.ASK_MANUAL_RATE.format(
                    from_currency=state.draft.from_currency,
                    to_currency=state.draft.to_currency,
                )
            )

        if data == "expense:yes":
            return self._expense_saved(user_id, state.pending)
        if data == "expense:no":
            state.pending = None
            return Reply("Хорошо, не записываю.", keyboards.main_menu())

        return Reply(texts.FALLBACK, keyboards.main_menu())

    # --- шаги создания путешествия ---------------------------------------

    def _start_new_trip(self, user_id: int) -> Reply:
        state = self._state(user_id)
        state.draft = _Draft()
        state.pending = None
        state.step = STEP_FROM_COUNTRY
        return Reply(texts.ASK_FROM_COUNTRY)

    def _continue_step(self, user_id: int, text: str) -> Reply:
        state = self._state(user_id)

        if state.step == STEP_FROM_COUNTRY:
            country = find_country(text)
            if country is None:
                return Reply(texts.COUNTRY_NOT_FOUND)
            state.draft.from_country = country.name
            state.draft.from_currency = country.currency
            state.step = STEP_TO_COUNTRY
            return Reply(texts.ASK_TO_COUNTRY)

        if state.step == STEP_TO_COUNTRY:
            country = find_country(text)
            if country is None:
                return Reply(texts.COUNTRY_NOT_FOUND)
            state.draft.to_country = country.name
            state.draft.to_currency = country.currency

            if country.currency == state.draft.from_currency:
                state.draft.rate = 1.0
                state.step = STEP_AMOUNT
                return Reply(texts.ASK_AMOUNT.format(currency=state.draft.from_currency))

            try:
                # Храним курс «сколько домашней валюты за 1 единицу валюты пребывания».
                conversion = self.rate_api.convert(1.0, country.currency, state.draft.from_currency)
            except CurrencyApiError as exc:
                state.step = STEP_MANUAL_RATE
                return Reply(
                    texts.API_ERROR.format(reason=str(exc))
                    + "\n\n"
                    + texts.ASK_MANUAL_RATE.format(
                        from_currency=state.draft.from_currency,
                        to_currency=state.draft.to_currency,
                    )
                )

            state.draft.rate = conversion.rate
            state.step = None
            return Reply(
                texts.rate_offer(
                    state.draft.from_currency,
                    state.draft.to_currency,
                    conversion.rate,
                    conversion.as_of.strftime("%d.%m.%Y"),
                ),
                keyboards.rate_confirm(),
            )

        if state.step == STEP_MANUAL_RATE:
            rate = _parse_number(text)
            if rate is None or rate <= 0:
                return Reply(texts.RATE_ERROR)
            state.draft.rate = rate
            state.step = STEP_AMOUNT
            return Reply(texts.ASK_AMOUNT.format(currency=state.draft.from_currency))

        if state.step == STEP_AMOUNT:
            amount = _parse_number(text)
            if amount is None or amount <= 0:
                return Reply(texts.NUMBER_ERROR)
            if amount > MAX_AMOUNT:
                return Reply("Слишком большая сумма — до миллиарда.")
            return self._create_trip(user_id, amount)

        if state.step == STEP_NEW_RATE:
            rate = _parse_number(text)
            if rate is None or rate <= 0:
                return Reply(texts.RATE_ERROR)
            trip = self.db.active_trip(user_id)
            if trip is None:
                state.step = None
                return Reply(texts.NO_TRIP, keyboards.main_menu())
            self.db.set_rate(trip.id, rate)
            state.step = None
            return self._balance(user_id, prefix="Курс обновлён.")

        state.step = None
        return Reply(texts.FALLBACK, keyboards.main_menu())

    def _rate_accepted(self, user_id: int) -> Reply:
        state = self._state(user_id)
        if not state.draft.from_country or not state.draft.to_country:
            return Reply(texts.FALLBACK, keyboards.main_menu())
        if state.draft.rate <= 0:
            state.step = STEP_MANUAL_RATE
            return Reply(
                texts.ASK_MANUAL_RATE.format(
                    from_currency=state.draft.from_currency,
                    to_currency=state.draft.to_currency,
                )
            )
        state.step = STEP_AMOUNT
        return Reply(texts.ASK_AMOUNT.format(currency=state.draft.from_currency))

    def _create_trip(self, user_id: int, amount_from: float) -> Reply:
        state = self._state(user_id)
        draft = state.draft
        if draft.rate <= 0:
            state.step = STEP_MANUAL_RATE
            return Reply(
                texts.ASK_MANUAL_RATE.format(
                    from_currency=draft.from_currency, to_currency=draft.to_currency
                )
            )
        trip = self.db.create_trip(
            user_id=user_id,
            from_country=draft.from_country,
            to_country=draft.to_country,
            from_currency=draft.from_currency,
            to_currency=draft.to_currency,
            rate=draft.rate,
            amount_from=amount_from,
        )
        state.step = None
        state.draft = _Draft()
        return Reply(
            texts.trip_created(
                trip.from_country,
                trip.to_country,
                trip.from_currency,
                trip.to_currency,
                trip.rate,
                trip.balance_from,
                trip.balance_to,
            ),
            keyboards.main_menu(),
        )

    # --- расходы ----------------------------------------------------------

    def _expense_preview(self, user_id: int, text: str, trip: Trip) -> Reply:
        amount_to = _parse_number(text)
        if amount_to is None:
            return Reply(texts.NOT_A_NUMBER_AS_EXPENSE, keyboards.main_menu())
        if amount_to <= 0:
            return Reply(texts.NUMBER_ERROR)
        if trip.rate <= 0:
            return Reply("В путешествии некорректный курс — задайте новый: /setrate")

        amount_from = amount_to * trip.rate
        conversion = Conversion(
            amount=amount_to,
            source=trip.to_currency,
            target=trip.from_currency,
            result=amount_from,
            rate=trip.rate,
            as_of=dt.date.today(),
        )
        self._state(user_id).pending = conversion
        return Reply(
            texts.conversion_offer(
                amount_to, trip.to_currency, amount_from, trip.from_currency, trip.rate
            ),
            keyboards.expense_confirm(),
        )

    def _expense_saved(self, user_id: int, pending: Conversion | None) -> Reply:
        state = self._state(user_id)
        trip = self.db.active_trip(user_id)
        if pending is None or trip is None:
            return Reply(texts.NO_TRIP, keyboards.main_menu())

        # Расход в валюте пребывания, в домашней валюте — по курсу путешествия.
        amount_to = pending.amount
        amount_from = amount_to * trip.rate
        self.db.add_expense(trip.id, amount_to, amount_from)
        state.pending = None
        updated = self.db.trip(trip.id) or trip
        return Reply(
            texts.expense_saved(
                updated.balance_to, updated.to_currency, updated.balance_from, updated.from_currency
            ),
            keyboards.main_menu(),
        )

    # --- отчёты -----------------------------------------------------------

    def _balance(self, user_id: int, prefix: str = "") -> Reply:
        trip = self.db.active_trip(user_id)
        if trip is None:
            return Reply(texts.NO_TRIP, keyboards.main_menu())

        expenses = self.db.expenses(trip.id, limit=1000)
        spent_to = sum(item.amount_to for item in expenses)
        spent_from = sum(item.amount_from for item in expenses)
        text = texts.balance_by_rate(
            trip.title,
            trip.rate,
            trip.from_currency,
            trip.to_currency,
            trip.balance_to,
            trip.balance_from,
            spent_to,
            spent_from,
        )
        if prefix:
            text = f"{prefix}\n\n{text}"
        return Reply(text, keyboards.back_to_menu())

    def _history(self, user_id: int) -> Reply:
        trip = self.db.active_trip(user_id)
        if trip is None:
            return Reply(texts.NO_TRIP, keyboards.main_menu())

        expenses = self.db.expenses(trip.id, limit=10)
        items = [
            (
                _human_time(expense.created_at),
                expense.amount_to,
                trip.to_currency,
                expense.amount_from,
            )
            for expense in expenses
        ]
        total_from = sum(expense.amount_from for expense in self.db.expenses(trip.id, limit=1000))
        return Reply(
            texts.history(trip.title, items, trip.to_currency, total_from, trip.from_currency),
            keyboards.back_to_menu(),
        )

    def _trips(self, user_id: int) -> Reply:
        trips = self.db.list_trips(user_id)
        if not trips:
            return Reply(texts.NO_TRIPS, keyboards.main_menu())
        active = self.db.active_trip(user_id)
        rows = [(trip.id, trip.title, bool(active and active.id == trip.id)) for trip in trips]
        return Reply("Ваши путешествия — нажмите, чтобы переключиться:", keyboards.trips_list(rows))

    def _switch_trip(self, user_id: int, trip_id: int) -> Reply:
        trip = self.db.trip(trip_id)
        if trip is None or trip.user_id != user_id:
            return Reply("Путешествие не найдено.", keyboards.main_menu())
        self.db.set_active_trip(user_id, trip_id)
        return self._balance(user_id, prefix=f"Активное путешествие: «{trip.title}».")

    def _ask_new_rate(self, user_id: int) -> Reply:
        trip = self.db.active_trip(user_id)
        if trip is None:
            return Reply(texts.NO_TRIP, keyboards.main_menu())
        self._state(user_id).step = STEP_NEW_RATE
        return Reply(
            texts.ASK_NEW_RATE.format(
                from_currency=trip.from_currency, to_currency=trip.to_currency
            )
        )

    # --- служебное --------------------------------------------------------

    def _state(self, user_id: int) -> _State:
        return self._states.setdefault(user_id, _State())


def _parse_number(text: str) -> float | None:
    match = NUMBER_RE.match(text.replace(" ", ""))
    if not match:
        return None
    return float(match.group(1).replace(",", "."))


def _human_time(iso: str) -> str:
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso).strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return iso

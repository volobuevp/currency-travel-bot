"""Модуль работы с API курсов валют (exchangerate.host).

Endpoint'ы по документации сервиса:
    GET https://api.exchangerate.host/live     ?access_key=...&source=RUB&currencies=USD,EUR
    GET https://api.exchangerate.host/convert  ?access_key=...&from=USD&to=RUB&amount=100

Ключ — только из .env (CURRENCY_API_KEY). Без ключа модуль работает в офлайн-режиме
на записанных ответах — чтобы проект можно было проверить до регистрации.
"""

import datetime as dt
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

RATES_URL = "https://api.exchangerate.host/live"
CONVERT_URL = "https://api.exchangerate.host/convert"

FIXTURE_DIR = Path(__file__).parent / "data"


class CurrencyApiError(RuntimeError):
    """Ошибка API — текст можно показать пользователю."""


class CurrencyApiKeyMissing(CurrencyApiError):
    pass


@dataclass(frozen=True)
class Conversion:
    amount: float
    source: str
    target: str
    result: float
    rate: float
    as_of: dt.date


class CurrencyApi:
    def __init__(
        self,
        api_key: str | None = None,
        timeout: float = 10.0,
        retries: int = 3,
        offline: bool = False,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = (api_key or os.getenv("CURRENCY_API_KEY") or "").strip()
        self.timeout = timeout
        self.retries = retries
        self.offline = offline
        self.session = session or requests.Session()

    # --- публичные методы -------------------------------------------------

    def get_current_rate(self, source: str = "RUB", currencies: list[str] | None = None) -> dict[str, float]:
        """Курсы валют к source: {'USD': 0.012, 'EUR': 0.011, ...}."""
        currencies = currencies or ["USD", "EUR", "CNY", "GBP", "JPY"]
        payload = self._live_payload(source, currencies)
        return self._parse_quotes(payload, source)

    def convert(self, amount: float, source: str, target: str) -> Conversion:
        if amount < 0:
            raise CurrencyApiError("Сумма не может быть отрицательной.")

        source, target = source.upper(), target.upper()

        if self.offline:
            # Офлайн: курсы берём из записанного ответа, кросс-курс считаем через рубль.
            payload = self._fixture("live.json")
            rate = self._offline_rate(payload, source, target)
            return Conversion(
                amount=amount,
                source=source,
                target=target,
                result=amount * rate,
                rate=rate,
                as_of=dt.datetime.fromtimestamp(int(payload.get("timestamp", time.time()))).date(),
            )

        payload = self._request(
            CONVERT_URL,
            {"access_key": self._key(), "from": source, "to": target, "amount": amount},
        )

        if payload.get("success") is False:
            raise CurrencyApiError(self._error_text(payload))

        result = payload.get("result")
        if result is None:
            query = payload.get("query") or {}
            rate = (payload.get("info") or {}).get("rate")
            if rate is None or "amount" not in query:
                raise CurrencyApiError("API вернул ответ без результата конвертации.")
            result = float(query["amount"]) * float(rate)
        result = float(result)

        info = payload.get("info") or {}
        rate = info.get("rate")
        if rate is None:
            rate = result / amount if amount else 0.0
        as_of = dt.datetime.fromtimestamp(int(info.get("timestamp", time.time()))).date()

        return Conversion(
            amount=amount,
            source=source.upper(),
            target=target.upper(),
            result=result,
            rate=float(rate),
            as_of=as_of,
        )

    # --- внутреннее -------------------------------------------------------

    def _live_payload(self, source: str, currencies: list[str]) -> dict:
        if self.offline:
            return self._fixture("live.json")
        return self._request(
            RATES_URL,
            {"access_key": self._key(), "source": source.upper(), "currencies": ",".join(currencies)},
        )

    def _key(self) -> str:
        if not self.api_key:
            raise CurrencyApiKeyMissing(
                "Не задан CURRENCY_API_KEY. Впишите ключ в .env "
                "или запустите демо без ключа: python demo.py"
            )
        return self.api_key

    def _request(self, url: str, params: dict) -> dict:
        last_error: Exception | None = None
        for attempt in range(self.retries):
            try:
                response = self.session.get(url, params=params, timeout=self.timeout)
                data = response.json()
            except requests.Timeout as exc:
                last_error = CurrencyApiError("Сервис курсов не ответил вовремя — попробуйте ещё раз.")
                last_error.__cause__ = exc
            except requests.RequestException as exc:
                last_error = CurrencyApiError("Не удалось связаться с сервисом курсов.")
                last_error.__cause__ = exc
            except ValueError as exc:
                last_error = CurrencyApiError("Сервис курсов ответил не JSON — вероятно, сбой на его стороне.")
                last_error.__cause__ = exc
            else:
                if response.status_code == 429:
                    raise CurrencyApiError(
                        "Лимит бесплатных запросов исчерпан (100 в месяц). "
                        "Попробуйте позже или возьмите другой ключ."
                    )
                if response.status_code >= 500:
                    last_error = CurrencyApiError("Сервис курсов временно недоступен.")
                elif response.status_code >= 400:
                    raise CurrencyApiError(f"Сервис курсов отклонил запрос ({response.status_code}).")
                elif data.get("success") is False:
                    raise CurrencyApiError(self._error_text(data))
                else:
                    return data

            if attempt < self.retries - 1:
                time.sleep([1, 2, 4][min(attempt, 2)])

        raise last_error or CurrencyApiError("Сервис курсов недоступен.")

    @staticmethod
    def _offline_rate(payload: dict, source: str, target: str) -> float:
        """Сколько target дают за 1 source — по записанной таблице к рублю."""
        quotes = {key.upper(): float(value) for key, value in (payload.get("quotes") or {}).items()}
        if source == target:
            return 1.0

        def rub_per(code: str) -> float:
            if code == "RUB":
                return 1.0
            rate = quotes.get(f"RUB{code}")
            if not rate:
                raise CurrencyApiError(f"В офлайн-данных нет валюты {code}.")
            return 1.0 / rate

        return rub_per(source) / rub_per(target)

    @staticmethod
    def _parse_quotes(payload: dict, source: str) -> dict[str, float]:
        if payload.get("success") is False:
            raise CurrencyApiError(CurrencyApi._error_text(payload))
        quotes = payload.get("quotes")
        if not isinstance(quotes, dict) or not quotes:
            raise CurrencyApiError("В ответе нет курсов — проверьте параметры запроса.")
        source = source.upper()
        result: dict[str, float] = {}
        for pair, rate in quotes.items():
            pair = pair.upper()
            if pair.startswith(source):
                result[pair[len(source):]] = float(rate)
        if not result:
            raise CurrencyApiError("В ответе нет курсов к запрошенной валюте.")
        return result

    @staticmethod
    def _error_text(payload: dict) -> str:
        error = payload.get("error") or {}
        code = error.get("code")
        if code == 101:
            return "Ключ API не принят: проверьте CURRENCY_API_KEY в .env."
        if code == 104:
            return "Лимит запросов исчерпан (100 в месяц на бесплатном тарифе)."
        info = error.get("info") or "сервис вернул ошибку"
        return f"Сервис курсов: {info}"

    @staticmethod
    def _fixture(name: str) -> dict:
        path = FIXTURE_DIR / name
        if not path.exists():
            raise CurrencyApiError(f"Нет офлайн-данных: {path.name}")
        return json.loads(path.read_text(encoding="utf-8"))

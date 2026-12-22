"""SQLite-хранилище: пользователи, путешествия, расходы.

Схема — минимум для кейса: у пользователя несколько путешествий, активное одно,
у путешествия валютная пара, курс и баланс в двух валютах, плюс журнал расходов.
"""

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    user_id        INTEGER PRIMARY KEY,
    active_trip_id INTEGER
);

CREATE TABLE IF NOT EXISTS trips (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL,
    from_country  TEXT    NOT NULL,
    to_country    TEXT    NOT NULL,
    from_currency TEXT    NOT NULL,
    to_currency   TEXT    NOT NULL,
    rate          REAL    NOT NULL CHECK (rate > 0),
    balance_from  REAL    NOT NULL DEFAULT 0,
    balance_to    REAL    NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS expenses (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    trip_id     INTEGER NOT NULL,
    amount_to   REAL    NOT NULL,
    amount_from REAL    NOT NULL,
    created_at  TEXT    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_trips_user ON trips(user_id);
CREATE INDEX IF NOT EXISTS idx_expenses_trip ON expenses(trip_id);
"""


@dataclass(frozen=True)
class Trip:
    id: int
    user_id: int
    from_country: str
    to_country: str
    from_currency: str
    to_currency: str
    rate: float
    balance_from: float
    balance_to: float

    @property
    def title(self) -> str:
        return f"{self.from_country} → {self.to_country}"


@dataclass(frozen=True)
class Expense:
    id: int
    trip_id: int
    amount_to: float
    amount_from: float
    created_at: str


class Database:
    def __init__(self, path: str | Path = "wallet.db") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # --- пользователь -----------------------------------------------------

    def ensure_user(self, user_id: int) -> None:
        with self._conn:
            self._conn.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)", (user_id,))

    def active_trip(self, user_id: int) -> Trip | None:
        self.ensure_user(user_id)
        row = self._conn.execute(
            "SELECT t.* FROM users u JOIN trips t ON t.id = u.active_trip_id WHERE u.user_id = ?",
            (user_id,),
        ).fetchone()
        return _row_to_trip(row) if row else None

    def set_active_trip(self, user_id: int, trip_id: int) -> None:
        self.ensure_user(user_id)
        with self._conn:
            self._conn.execute("UPDATE users SET active_trip_id = ? WHERE user_id = ?", (trip_id, user_id))

    # --- путешествия ------------------------------------------------------

    def create_trip(
        self,
        user_id: int,
        from_country: str,
        to_country: str,
        from_currency: str,
        to_currency: str,
        rate: float,
        amount_from: float,
    ) -> Trip:
        """rate — сколько from_currency стоит 1 to_currency (например, 1 CNY = 12,45 RUB)."""
        self.ensure_user(user_id)
        balance_to = amount_from / rate if rate else 0.0
        with self._conn:
            cursor = self._conn.execute(
                """INSERT INTO trips(user_id, from_country, to_country, from_currency, to_currency,
                                     rate, balance_from, balance_to, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    user_id,
                    from_country,
                    to_country,
                    from_currency,
                    to_currency,
                    rate,
                    amount_from,
                    balance_to,
                    datetime.now().isoformat(timespec="seconds"),
                ),
            )
            trip_id = int(cursor.lastrowid or 0)
            self._conn.execute("UPDATE users SET active_trip_id = ? WHERE user_id = ?", (trip_id, user_id))
        trip = self.trip(trip_id)
        assert trip is not None
        return trip

    def trip(self, trip_id: int) -> Trip | None:
        row = self._conn.execute("SELECT * FROM trips WHERE id = ?", (trip_id,)).fetchone()
        return _row_to_trip(row) if row else None

    def list_trips(self, user_id: int) -> list[Trip]:
        rows = self._conn.execute(
            "SELECT * FROM trips WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ).fetchall()
        return [_row_to_trip(row) for row in rows]

    def set_rate(self, trip_id: int, rate: float) -> None:
        """Меняем курс и пересчитываем домашний остаток: 1 to_currency = rate from_currency."""
        if rate <= 0:
            raise ValueError("Курс должен быть больше нуля.")
        with self._conn:
            self._conn.execute(
                "UPDATE trips SET rate = ?, balance_from = balance_to * ? WHERE id = ?",
                (rate, rate, trip_id),
            )

    # --- расходы ----------------------------------------------------------

    def add_expense(self, trip_id: int, amount_to: float, amount_from: float) -> None:
        trip = self.trip(trip_id)
        if trip is None:
            raise ValueError("Путешествие не найдено.")
        with self._conn:
            self._conn.execute(
                """INSERT INTO expenses(trip_id, amount_to, amount_from, created_at)
                   VALUES (?, ?, ?, ?)""",
                (trip_id, amount_to, amount_from, datetime.now().isoformat(timespec="seconds")),
            )
            self._conn.execute(
                "UPDATE trips SET balance_to = balance_to - ?, balance_from = balance_from - ? WHERE id = ?",
                (amount_to, amount_from, trip_id),
            )

    def expenses(self, trip_id: int, limit: int = 10) -> list[Expense]:
        rows = self._conn.execute(
            """SELECT * FROM expenses WHERE trip_id = ? ORDER BY id DESC LIMIT ?""",
            (trip_id, limit),
        ).fetchall()
        return [
            Expense(
                id=row["id"],
                trip_id=row["trip_id"],
                amount_to=row["amount_to"],
                amount_from=row["amount_from"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def expense_count(self, trip_id: int) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS cnt FROM expenses WHERE trip_id = ?", (trip_id,)
        ).fetchone()
        return int(row["cnt"]) if row else 0


def _row_to_trip(row: sqlite3.Row) -> Trip:
    return Trip(
        id=row["id"],
        user_id=row["user_id"],
        from_country=row["from_country"],
        to_country=row["to_country"],
        from_currency=row["from_currency"],
        to_currency=row["to_currency"],
        rate=row["rate"],
        balance_from=row["balance_from"],
        balance_to=row["balance_to"],
    )

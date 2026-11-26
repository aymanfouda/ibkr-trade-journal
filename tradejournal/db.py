"""SQLite storage for executions.

One row per execution, keyed by IBKR's execution id. The same id appears in the TWS API and in
Flex Query files, so syncing every day and importing a Flex file for the same period never
creates duplicates. Commissions can arrive after the execution itself; a later sync fills them in.
"""

from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable, Optional

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS executions (
    exec_id             TEXT PRIMARY KEY,
    account             TEXT NOT NULL,
    symbol              TEXT NOT NULL,
    con_id              INTEGER,
    sec_type            TEXT NOT NULL,
    currency            TEXT NOT NULL,
    side                TEXT NOT NULL CHECK (side IN ('BUY', 'SELL')),
    quantity            REAL NOT NULL CHECK (quantity > 0),
    price               REAL NOT NULL CHECK (price >= 0),
    commission          REAL,
    commission_currency TEXT,
    exec_time           TEXT NOT NULL,
    exchange            TEXT,
    order_ref           TEXT,
    perm_id             INTEGER,
    source              TEXT NOT NULL CHECK (source IN ('api', 'flex', 'demo')),
    imported_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_executions_symbol_time ON executions (symbol, exec_time);
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


@dataclass(frozen=True)
class Execution:
    exec_id: str
    account: str
    symbol: str
    con_id: Optional[int]
    sec_type: str
    currency: str
    side: str  # BUY or SELL
    quantity: float
    price: float
    commission: Optional[float]  # positive cost; None until IBKR reports it
    commission_currency: Optional[str]
    exec_time: datetime  # timezone-aware, stored as UTC
    exchange: str = ""
    order_ref: str = ""
    perm_id: Optional[int] = None
    source: str = "api"


@dataclass(frozen=True)
class SaveResult:
    added: int
    updated: int
    unchanged: int


class JournalDB:
    def __init__(self, path: str) -> None:
        self.path = path
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self._conn = sqlite3.connect(path)
        self._conn.executescript(SCHEMA)
        self._conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "JournalDB":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def save(self, executions: Iterable[Execution]) -> SaveResult:
        """Insert new executions; fill in commissions that were missing before. One transaction.

        Only a duplicate exec_id is skipped; a row that breaks a CHECK rule raises, so bad data is
        never dropped silently.
        """
        added = updated = unchanged = 0
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with self._conn:
            for ex in executions:
                cursor = self._conn.execute(
                    """INSERT INTO executions (exec_id, account, symbol, con_id, sec_type, currency, side,
                           quantity, price, commission, commission_currency, exec_time, exchange, order_ref, perm_id,
                           source, imported_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT (exec_id) DO NOTHING""",
                    (ex.exec_id, ex.account, ex.symbol, ex.con_id, ex.sec_type, ex.currency, ex.side, ex.quantity,
                     ex.price, ex.commission, ex.commission_currency, _to_text(ex.exec_time), ex.exchange,
                     ex.order_ref, ex.perm_id, ex.source, now),
                )
                if cursor.rowcount:
                    added += 1
                    continue
                if ex.commission is not None:
                    cursor = self._conn.execute(
                        "UPDATE executions SET commission = ?, commission_currency = ? "
                        "WHERE exec_id = ? AND commission IS NULL",
                        (ex.commission, ex.commission_currency, ex.exec_id),
                    )
                    if cursor.rowcount:
                        updated += 1
                        continue
                unchanged += 1
        return SaveResult(added, updated, unchanged)

    def executions(self, symbol: Optional[str] = None) -> list[Execution]:
        """All executions in time order, optionally for one symbol."""
        query = "SELECT * FROM executions"
        params: list[object] = []
        if symbol:
            query += " WHERE symbol = ?"
            params.append(symbol.upper())
        query += " ORDER BY exec_time, exec_id"
        self._conn.row_factory = sqlite3.Row
        try:
            rows = self._conn.execute(query, params).fetchall()
        finally:
            self._conn.row_factory = None
        return [_from_row(row) for row in rows]

    def count(self) -> int:
        return int(self._conn.execute("SELECT COUNT(*) FROM executions").fetchone()[0])


def _to_text(moment: datetime) -> str:
    if moment.tzinfo is None:
        raise ValueError("execution times must be timezone-aware")
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _from_row(row: sqlite3.Row) -> Execution:
    return Execution(
        exec_id=row["exec_id"], account=row["account"], symbol=row["symbol"], con_id=row["con_id"],
        sec_type=row["sec_type"], currency=row["currency"], side=row["side"], quantity=row["quantity"],
        price=row["price"], commission=row["commission"], commission_currency=row["commission_currency"],
        exec_time=datetime.fromisoformat(row["exec_time"]), exchange=row["exchange"] or "",
        order_ref=row["order_ref"] or "", perm_id=row["perm_id"], source=row["source"],
    )

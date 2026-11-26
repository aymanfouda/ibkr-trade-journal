"""Import executions from an IBKR Flex Query CSV file (full history, any date range).

Create the query once in IBKR Client Portal: Performance & Reports > Flex Queries > Activity Flex
Query, section "Trades", level of detail "Execution", format CSV. Fields used (the rest is ignored):

    required  Symbol, Quantity, TradePrice, DateTime (or TradeDate + TradeTime), IBExecID (or TradeID)
    used      Buy/Sell, IBCommission, IBCommissionCurrency, CurrencyPrimary, AssetClass, Conid,
              ClientAccountID, Exchange, OrderReference, LevelOfDetail

Both CSV layouts IBKR produces are read: a plain table, and the one with header/trailer records
(rows starting with BOF, HEADER, DATA, EOF...). Files that hold several sections are fine: rows
of sections without trade columns are skipped. Times in the file are read in ``flex_time_zone``.
"""

from __future__ import annotations

import csv
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable, Iterator, Optional
from zoneinfo import ZoneInfo

from .db import Execution

log = logging.getLogger(__name__)

COLUMNS: dict[str, tuple[str, ...]] = {
    "symbol": ("Symbol",),
    "exec_id": ("IBExecID", "ExecID"),
    "trade_id": ("TradeID",),
    "side": ("Buy/Sell",),
    "quantity": ("Quantity",),
    "price": ("TradePrice",),
    "commission": ("IBCommission", "Commission"),
    "commission_currency": ("IBCommissionCurrency",),
    "currency": ("CurrencyPrimary", "Currency"),
    "asset_class": ("AssetClass",),
    "con_id": ("Conid",),
    "account": ("ClientAccountID", "AccountId"),
    "datetime": ("DateTime",),
    "date": ("TradeDate",),
    "time": ("TradeTime",),
    "exchange": ("Exchange",),
    "order_ref": ("OrderReference",),
    "level": ("LevelOfDetail",),
}
RECORD_MARKERS = {"BOF", "BOA", "BOS", "EOS", "EOA", "EOF"}
KNOWN_HEADER_NAMES = {name for aliases in COLUMNS.values() for name in aliases} | {"Amount", "Description"}
DATE_FORMATS = ("%Y%m%d", "%Y-%m-%d", "%m/%d/%Y")
TIME_FORMATS = ("%H%M%S", "%H:%M:%S", "%H%M", "%H:%M")
DATETIME_SPLIT = re.compile(r"[;,T ]+")


@dataclass
class FlexImport:
    executions: list[Execution] = field(default_factory=list)
    rows: int = 0
    skipped: Counter[str] = field(default_factory=Counter)


def read_flex_csv(path: str, time_zone: str, stocks_only: bool) -> FlexImport:
    """Parse ``path`` and return the executions it contains, with counts of what was skipped."""
    zone = ZoneInfo(time_zone)
    result = FlexImport()
    columns: Optional[dict[str, int]] = None
    with open(path, "r", encoding="utf-8-sig", newline="") as handle:
        for kind, row in _records(csv.reader(handle)):
            if kind == "section":
                columns = None
                continue
            if kind == "header" or (kind == "row" and _looks_like_header(row)):
                columns = _map_columns(row)  # None for sections without trade columns
                continue
            if columns is None:
                continue
            result.rows += 1
            execution, problem = _parse_row(row, columns, zone, stocks_only)
            if execution is None:
                result.skipped[problem] += 1
            else:
                result.executions.append(execution)
    if result.rows == 0:
        log.warning("%s: no trade rows found. Is it a Flex Query with the Trades section, in CSV format?", path)
    return result


def _records(reader: Iterable[list[str]]) -> Iterator[tuple[str, list[str]]]:
    """Yield ("section", []) at section markers, ("header", row) / ("row", row) for table rows.

    In the header/trailer layout the first two cells ("HEADER","TRNT" or "DATA","TRNT") are removed.
    """
    for row in reader:
        if not row or not any(cell.strip() for cell in row):
            continue
        first = row[0].strip().upper()
        if first in RECORD_MARKERS:
            yield "section", []
        elif first == "HEADER" and len(row) > 2:
            yield "header", [cell.strip() for cell in row[2:]]
        elif first == "DATA" and len(row) > 2:
            yield "data", [cell.strip() for cell in row[2:]]
        else:
            yield "row", [cell.strip() for cell in row]


def _looks_like_header(row: list[str]) -> bool:
    """A plain-layout header row: known column names and no numbers (every data row has some)."""
    return any(cell in KNOWN_HEADER_NAMES for cell in row) and not any(_is_number(cell) for cell in row)


def _is_number(text: str) -> bool:
    try:
        float(text.replace(",", ""))
        return True
    except ValueError:
        return False


def _map_columns(header: list[str]) -> Optional[dict[str, int]]:
    position = {name: index for index, name in enumerate(header)}
    columns = {}
    for key, aliases in COLUMNS.items():
        for alias in aliases:
            if alias in position:
                columns[key] = position[alias]
                break
    has_time = "datetime" in columns or "date" in columns
    has_id = "exec_id" in columns or "trade_id" in columns
    if not ("price" in columns and has_time and has_id):
        return None
    return columns


def _cell(row: list[str], columns: dict[str, int], key: str) -> str:
    index = columns.get(key)
    return row[index] if index is not None and index < len(row) else ""


def _parse_row(row: list[str], columns: dict[str, int], zone: ZoneInfo,
               stocks_only: bool) -> tuple[Optional[Execution], str]:
    level = _cell(row, columns, "level").upper()
    if level and level != "EXECUTION":
        return None, f"level of detail {level} (only EXECUTION rows are imported)"
    asset_class = _cell(row, columns, "asset_class").upper() or "STK"
    if stocks_only and asset_class != "STK":
        return None, f"asset class {asset_class}"
    side_text = _cell(row, columns, "side").upper()
    if "(CA." in side_text:
        return None, "cancelled trade"
    try:
        quantity = float(_cell(row, columns, "quantity").replace(",", ""))
        price = float(_cell(row, columns, "price").replace(",", ""))
    except ValueError:
        return None, "quantity or price is not a number"
    if quantity == 0:
        return None, "zero quantity"
    side = side_text if side_text in ("BUY", "SELL") else ("BUY" if quantity > 0 else "SELL")
    moment = _parse_time(row, columns, zone)
    if moment is None:
        return None, "unreadable date/time"
    exec_id = _cell(row, columns, "exec_id")
    if not exec_id:
        trade_id = _cell(row, columns, "trade_id")
        if not trade_id:
            return None, "no execution id"
        exec_id = f"flex-trade:{trade_id}"
    commission_text = _cell(row, columns, "commission").replace(",", "")
    try:
        commission: Optional[float] = abs(float(commission_text)) if commission_text else None
    except ValueError:
        commission = None
    con_id_text = _cell(row, columns, "con_id")
    return Execution(
        exec_id=exec_id,
        account=_cell(row, columns, "account"),
        symbol=_cell(row, columns, "symbol").upper(),
        con_id=int(con_id_text) if con_id_text.isdigit() else None,
        sec_type=asset_class,
        currency=_cell(row, columns, "currency") or "USD",
        side=side,
        quantity=abs(quantity),
        price=price,
        commission=commission,
        commission_currency=(_cell(row, columns, "commission_currency") or None) if commission is not None else None,
        exec_time=moment,
        exchange=_cell(row, columns, "exchange"),
        order_ref=_cell(row, columns, "order_ref"),
        perm_id=None,
        source="flex",
    ), ""


def _parse_time(row: list[str], columns: dict[str, int], zone: ZoneInfo) -> Optional[datetime]:
    text = _cell(row, columns, "datetime")
    if text:
        parts = DATETIME_SPLIT.split(text, maxsplit=1)
        date_text, time_text = parts[0], parts[1] if len(parts) > 1 else "000000"
    else:
        date_text, time_text = _cell(row, columns, "date"), _cell(row, columns, "time") or "000000"
    day = _first_match(date_text, DATE_FORMATS)
    clock = _first_match(time_text, TIME_FORMATS)
    if day is None or clock is None:
        return None
    local = datetime.combine(day.date(), clock.time(), tzinfo=zone)
    return local.astimezone(timezone.utc)


def _first_match(text: str, formats: tuple[str, ...]) -> Optional[datetime]:
    for fmt in formats:
        try:
            return datetime.strptime(text.strip(), fmt)
        except ValueError:
            continue
    return None

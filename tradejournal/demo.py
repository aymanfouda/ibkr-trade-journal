"""Demo data: invented stock executions, so the report can be tried without an IBKR account.

The generator is seeded, so every run builds the same demo journal. It writes to its own database
file (``journal.demo_database``) and never touches the real journal. Commissions follow IBKR's
fixed US stock pricing (0.005 per share, at least 1.00, at most 1 % of the trade value).
"""

from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .db import Execution

EXCHANGE_TIME_ZONE = ZoneInfo("America/New_York")
DEMO_PRICES = {"AAPL": 352.0, "MSFT": 488.0, "NVDA": 181.0, "JPM": 292.0, "XOM": 117.0, "KO": 70.0}
DEMO_ACCOUNT = "DU0000000"
POSITION_VALUE = 15000.0
SESSION_OPEN = time(9, 35)
LAST_EXIT = time(15, 55)


def ibkr_fixed_commission(quantity: float, price: float) -> float:
    return round(min(max(0.005 * quantity, 1.0), 0.01 * quantity * price), 2)


def demo_executions(seed: int = 11, trades: int = 96, first_day: date = date(2026, 9, 1),
                    last_day: date = date(2026, 11, 25)) -> list[Execution]:
    rng = random.Random(seed)
    days = [first_day + timedelta(days=n) for n in range((last_day - first_day).days + 1)]
    days = [d for d in days if d.weekday() < 5]
    slots = rng.sample([(day, symbol) for day in days for symbol in DEMO_PRICES], trades)
    slots.sort()

    executions: list[Execution] = []
    for number, (day, symbol) in enumerate(slots, start=1):
        base = DEMO_PRICES[symbol] * (1 + rng.gauss(0.0, 0.035))
        quantity = max(10, int(round(POSITION_VALUE / base / 10.0)) * 10)
        long_trade = rng.random() < 0.75
        move = rng.gauss(0.0011, 0.0085)
        exit_price = base * (1 + move) if long_trade else base * (1 - move)

        entry_minutes = rng.randint(0, 300)
        entry_at = datetime.combine(day, SESSION_OPEN, EXCHANGE_TIME_ZONE) + timedelta(minutes=entry_minutes)
        latest_exit = datetime.combine(day, LAST_EXIT, EXCHANGE_TIME_ZONE)
        held = timedelta(minutes=min(rng.lognormvariate(3.6, 0.8), (latest_exit - entry_at).total_seconds() / 60))
        exit_at = max(entry_at + timedelta(minutes=2), entry_at + held)

        open_side, close_side = ("BUY", "SELL") if long_trade else ("SELL", "BUY")
        executions += _split(number, "a", symbol, open_side, quantity, base, entry_at, rng)
        executions += _split(number, "b", symbol, close_side, quantity, exit_price, exit_at, rng)

    last = datetime.combine(last_day, time(15, 40), EXCHANGE_TIME_ZONE)
    executions.append(_execution(f"demo.{trades + 1:04d}.a1", "XOM", "BUY", 100, 118.37, last))
    return executions


def _split(number: int, leg: str, symbol: str, side: str, quantity: int, price: float, moment: datetime,
           rng: random.Random) -> list[Execution]:
    """One order filled in one or two executions, a few cents apart, as real fills often are."""
    if quantity < 40 or rng.random() < 0.55:
        return [_execution(f"demo.{number:04d}.{leg}1", symbol, side, quantity, round(price, 2), moment)]
    first = int(round(quantity * rng.uniform(0.3, 0.7) / 10.0)) * 10 or 10
    step = 0.01 if side == "BUY" else -0.01
    return [
        _execution(f"demo.{number:04d}.{leg}1", symbol, side, first, round(price, 2), moment),
        _execution(f"demo.{number:04d}.{leg}2", symbol, side, quantity - first, round(price + step, 2),
                   moment + timedelta(seconds=rng.randint(1, 20))),
    ]


def _execution(exec_id: str, symbol: str, side: str, quantity: float, price: float, moment: datetime) -> Execution:
    return Execution(
        exec_id=exec_id, account=DEMO_ACCOUNT, symbol=symbol, con_id=None, sec_type="STK", currency="USD",
        side=side, quantity=float(quantity), price=price, commission=ibkr_fixed_commission(quantity, price),
        commission_currency="USD", exec_time=moment.astimezone(timezone.utc), exchange="SMART", order_ref="",
        perm_id=None, source="demo",
    )

"""Group executions into round trips (trades), per symbol, in time order.

A round trip starts when the position leaves zero and ends when it is back at zero, so scaling in
and out with several executions still counts as one trade. An execution that flips the position
(for example selling 150 shares while long 100) closes the trade and opens a new one in the other
direction; its quantity and commission are split between the two.

Because every trade ends flat, its profit is simply what the closing executions brought in minus
what the opening executions cost (the reverse for shorts); FIFO and average-cost matching give
the same total for a trade that ends flat.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Iterable, Optional

from .db import Execution

EPSILON = 1e-9


@dataclass(frozen=True)
class RoundTrip:
    symbol: str
    direction: str  # LONG or SHORT
    entry_time: datetime
    exit_time: datetime
    quantity: float  # largest position held during the trade
    entry_price: float  # average price of the opening executions
    exit_price: float  # average price of the closing executions
    gross_pnl: float
    commission: float
    executions: int

    @property
    def net_pnl(self) -> float:
        return self.gross_pnl - self.commission

    @property
    def holding(self) -> timedelta:
        return self.exit_time - self.entry_time

    @property
    def return_pct(self) -> float:
        """Net result as a percentage of the capital used at entry."""
        cost = self.entry_price * self.quantity
        return 100.0 * self.net_pnl / cost if cost else 0.0


@dataclass(frozen=True)
class OpenPosition:
    symbol: str
    direction: str
    quantity: float
    average_price: float
    since: datetime


class _Builder:
    """Accumulates one trade while it is open."""

    def __init__(self, symbol: str, direction: str, start: datetime) -> None:
        self.symbol = symbol
        self.direction = direction
        self.entry_time = start
        self.last_time = start
        self.position = 0.0
        self.max_position = 0.0
        self.open_qty = self.open_value = 0.0
        self.close_qty = self.close_value = 0.0
        self.commission = 0.0
        self.execution_ids: set[str] = set()

    def add(self, signed_qty: float, price: float, commission: float, exec_id: str, moment: datetime) -> None:
        opening = (signed_qty > 0) == (self.direction == "LONG")
        if opening:
            self.open_qty += abs(signed_qty)
            self.open_value += abs(signed_qty) * price
        else:
            self.close_qty += abs(signed_qty)
            self.close_value += abs(signed_qty) * price
        self.position += signed_qty
        self.max_position = max(self.max_position, abs(self.position))
        self.commission += commission
        self.execution_ids.add(exec_id)
        self.last_time = moment

    def finish(self) -> RoundTrip:
        sign = 1.0 if self.direction == "LONG" else -1.0
        return RoundTrip(
            symbol=self.symbol,
            direction=self.direction,
            entry_time=self.entry_time,
            exit_time=self.last_time,
            quantity=self.max_position,
            entry_price=self.open_value / self.open_qty,
            exit_price=self.close_value / self.close_qty,
            gross_pnl=sign * (self.close_value - self.open_value),
            commission=self.commission,
            executions=len(self.execution_ids),
        )

    def as_open_position(self) -> OpenPosition:
        average = self.open_value / self.open_qty if self.open_qty else 0.0
        return OpenPosition(self.symbol, self.direction, abs(self.position), average, self.entry_time)


def build_round_trips(executions: Iterable[Execution]) -> tuple[list[RoundTrip], list[OpenPosition]]:
    """Return closed round trips (sorted by exit time) and positions still open at the end."""
    by_symbol: dict[str, list[Execution]] = defaultdict(list)
    for execution in executions:
        by_symbol[execution.symbol].append(execution)

    trips: list[RoundTrip] = []
    still_open: list[OpenPosition] = []
    for symbol, items in by_symbol.items():
        items.sort(key=lambda e: (e.exec_time, e.exec_id))
        current: Optional[_Builder] = None
        for execution in items:
            remaining = execution.quantity if execution.side == "BUY" else -execution.quantity
            commission_per_share = (execution.commission or 0.0) / execution.quantity
            while abs(remaining) > EPSILON:
                if current is None:
                    current = _Builder(symbol, "LONG" if remaining > 0 else "SHORT", execution.exec_time)
                reduces = (remaining > 0) != (current.position > 0) and abs(current.position) > EPSILON
                step = -current.position if reduces and abs(remaining) > abs(current.position) else remaining
                current.add(step, execution.price, abs(step) * commission_per_share, execution.exec_id,
                            execution.exec_time)
                remaining -= step
                if abs(current.position) <= EPSILON:
                    trips.append(current.finish())
                    current = None
        if current is not None:
            still_open.append(current.as_open_position())

    trips.sort(key=lambda trip: trip.exit_time)
    still_open.sort(key=lambda position: position.symbol)
    return trips, still_open

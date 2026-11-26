"""Performance statistics over closed round trips. All money figures are net of commissions."""

from __future__ import annotations

from collections import OrderedDict, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional, Sequence

from .roundtrips import RoundTrip


@dataclass(frozen=True)
class Summary:
    trades: int
    wins: int
    losses: int
    win_rate: Optional[float]  # 0..1
    net_pnl: float
    gross_profit: float  # sum of winning trades
    gross_loss: float  # sum of losing trades (negative)
    commissions: float
    average_win: Optional[float]
    average_loss: Optional[float]
    payoff_ratio: Optional[float]  # average win / size of average loss
    expectancy: Optional[float]  # average net result per trade
    profit_factor: Optional[float]  # gross profit / size of gross loss
    max_drawdown: float  # largest drop of the closed-trade equity curve (negative or 0)
    max_drawdown_pct: Optional[float]  # same, in % of equity at the peak (needs a starting equity)
    largest_win: Optional[float]
    largest_loss: Optional[float]
    average_holding: Optional[timedelta]
    longest_win_streak: int
    longest_loss_streak: int
    first_exit: Optional[datetime]
    last_exit: Optional[datetime]


@dataclass(frozen=True)
class EquityPoint:
    time: datetime
    equity: float  # cumulative net P&L after this trade
    drawdown: float  # distance below the running peak (0 or negative)


def summarize(trips: Sequence[RoundTrip], starting_equity: float = 0.0) -> Summary:
    """Statistics for ``trips``; ``starting_equity`` > 0 also gives the drawdown in percent."""
    results = [trip.net_pnl for trip in trips]
    wins = [r for r in results if r > 0]
    losses = [r for r in results if r < 0]
    gross_profit, gross_loss = sum(wins), sum(losses)
    average_win = gross_profit / len(wins) if wins else None
    average_loss = gross_loss / len(losses) if losses else None
    curve = equity_curve(trips)
    max_drawdown = min((point.drawdown for point in curve), default=0.0)
    return Summary(
        trades=len(trips),
        wins=len(wins),
        losses=len(losses),
        win_rate=len(wins) / len(trips) if trips else None,
        net_pnl=sum(results),
        gross_profit=gross_profit,
        gross_loss=gross_loss,
        commissions=sum(trip.commission for trip in trips),
        average_win=average_win,
        average_loss=average_loss,
        payoff_ratio=average_win / abs(average_loss) if average_win and average_loss else None,
        expectancy=sum(results) / len(trips) if trips else None,
        profit_factor=gross_profit / abs(gross_loss) if gross_loss else None,
        max_drawdown=max_drawdown,
        max_drawdown_pct=_drawdown_pct(curve, starting_equity),
        largest_win=max(wins) if wins else None,
        largest_loss=min(losses) if losses else None,
        average_holding=sum((t.holding for t in trips), timedelta()) / len(trips) if trips else None,
        longest_win_streak=_longest_streak(results, winning=True),
        longest_loss_streak=_longest_streak(results, winning=False),
        first_exit=trips[0].exit_time if trips else None,
        last_exit=trips[-1].exit_time if trips else None,
    )


def equity_curve(trips: Sequence[RoundTrip]) -> list[EquityPoint]:
    """Cumulative net P&L after each trade (trips must be sorted by exit time), with drawdown."""
    points = []
    equity = peak = 0.0
    for trip in trips:
        equity += trip.net_pnl
        peak = max(peak, equity)
        points.append(EquityPoint(trip.exit_time, equity, equity - peak))
    return points


def by_symbol(trips: Sequence[RoundTrip]) -> list[dict[str, object]]:
    """One row per symbol, best net P&L first."""
    groups: dict[str, list[RoundTrip]] = defaultdict(list)
    for trip in trips:
        groups[trip.symbol].append(trip)
    rows = []
    for symbol, items in groups.items():
        results = [t.net_pnl for t in items]
        wins = [r for r in results if r > 0]
        losses = [r for r in results if r < 0]
        rows.append({
            "symbol": symbol,
            "trades": len(items),
            "win_rate": len(wins) / len(items),
            "net_pnl": sum(results),
            "expectancy": sum(results) / len(items),
            "profit_factor": sum(wins) / abs(sum(losses)) if losses else None,
            "commissions": sum(t.commission for t in items),
        })
    rows.sort(key=lambda row: float(row["net_pnl"]), reverse=True)  # type: ignore[arg-type]
    return rows


def by_month(trips: Sequence[RoundTrip]) -> "OrderedDict[str, float]":
    """Net P&L per calendar month of the exit (UTC), oldest first."""
    months: dict[str, float] = defaultdict(float)
    for trip in trips:
        months[trip.exit_time.strftime("%Y-%m")] += trip.net_pnl
    return OrderedDict(sorted(months.items()))


def _drawdown_pct(curve: Sequence[EquityPoint], starting_equity: float) -> Optional[float]:
    if starting_equity <= 0 or not curve:
        return None
    worst = 0.0
    peak = starting_equity
    for point in curve:
        equity = starting_equity + point.equity
        peak = max(peak, equity)
        worst = min(worst, (equity - peak) / peak * 100.0)
    return worst


def _longest_streak(results: Sequence[float], winning: bool) -> int:
    longest = current = 0
    for result in results:
        if (result > 0) if winning else (result < 0):
            current += 1
            longest = max(longest, current)
        else:
            current = 0
    return longest

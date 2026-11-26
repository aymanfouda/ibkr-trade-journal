"""Build a single-file HTML report: statistics, equity curve with drawdown, trade results,
monthly and per-symbol P&L, the latest trades and the positions still open.

Charts are Plotly; the page loads plotly.js from its CDN, or embeds it with ``offline=True`` so the
file also opens without internet (about 4.5 MB larger).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Optional, Sequence

import plotly.graph_objects as go
import plotly.offline
from jinja2 import Environment, FileSystemLoader, select_autoescape
from plotly.subplots import make_subplots

from . import __version__
from .metrics import Summary, by_month, by_symbol, equity_curve
from .paths import BASE_PATH
from .roundtrips import OpenPosition, RoundTrip

TEMPLATE_DIR = os.path.join(BASE_PATH, "tradejournal", "templates")
PLOTLY_CDN = f"https://cdn.plot.ly/plotly-{plotly.offline.get_plotlyjs_version()}.min.js"
POSITIVE = "#1a9e55"
NEGATIVE = "#d64541"
ACCENT = "#3b6fe0"
GRID = "rgba(128, 128, 128, 0.18)"
CHART_CONFIG = {"displaylogo": False, "responsive": True, "modeBarButtonsToRemove": ["lasso2d", "select2d"]}
RECENT_TRADES = 50


def write_report(path: str, trips: Sequence[RoundTrip], open_positions: Sequence[OpenPosition],
                 summary: Summary, execution_count: int, title: str, demo: bool, offline: bool) -> str:
    """Render the report to ``path`` and return the path."""
    environment = Environment(loader=FileSystemLoader(TEMPLATE_DIR), autoescape=select_autoescape(["html", "j2"]))
    environment.filters.update(money=_money, signed=_signed, pct=_pct, ratio=_ratio, duration=_duration, qty=_qty)
    template = environment.get_template("report.html.j2")

    charts = {
        "equity": _chart_html(_equity_figure(trips)),
        "trades": _chart_html(_trades_figure(trips)),
        "months": _chart_html(_months_figure(trips)),
        "symbols": _chart_html(_symbols_figure(trips)),
    } if trips else {}

    html = template.render(
        title=title,
        demo=demo,
        version=__version__,
        generated=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        summary=summary,
        execution_count=execution_count,
        charts=charts,
        symbols=by_symbol(trips),
        recent=list(reversed(trips[-RECENT_TRADES:])),
        open_positions=open_positions,
        plotly_script=_plotly_script(offline) if trips else "",
    )
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(html)
    return path


# ---------------------------------------------------------------------- charts

def _base_layout(figure: go.Figure, height: int) -> go.Figure:
    figure.update_layout(
        template="none",
        height=height,
        margin={"l": 64, "r": 16, "t": 12, "b": 40},
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font={"family": "-apple-system, Segoe UI, Roboto, Arial, sans-serif", "size": 12},
        hoverlabel={"font": {"size": 12}},
        showlegend=False,
        bargap=0.25,
    )
    figure.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID)
    figure.update_yaxes(gridcolor=GRID, zerolinecolor=GRID, linecolor=GRID, tickformat=",.0f")
    return figure


def _equity_figure(trips: Sequence[RoundTrip]) -> go.Figure:
    curve = equity_curve(trips)
    times = [trips[0].entry_time] + [p.time for p in curve]
    figure = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28], vertical_spacing=0.05)
    figure.add_trace(go.Scatter(
        x=times, y=[0.0] + [p.equity for p in curve], mode="lines", line={"color": ACCENT, "width": 2},
        line_shape="hv", name="Net P&L", hovertemplate="%{x|%Y-%m-%d %H:%M}<br>Cumulative %{y:,.2f}<extra></extra>",
    ), row=1, col=1)
    figure.add_trace(go.Scatter(
        x=times, y=[0.0] + [p.drawdown for p in curve], mode="lines", line={"color": NEGATIVE, "width": 1},
        line_shape="hv", fill="tozeroy", fillcolor="rgba(214, 69, 65, 0.18)", name="Drawdown",
        hovertemplate="%{x|%Y-%m-%d %H:%M}<br>Drawdown %{y:,.2f}<extra></extra>",
    ), row=2, col=1)
    figure.update_yaxes(title_text="Cumulative net P&L", row=1, col=1)
    figure.update_yaxes(title_text="Drawdown", row=2, col=1)
    return _base_layout(figure, 420)


def _trades_figure(trips: Sequence[RoundTrip]) -> go.Figure:
    figure = go.Figure(go.Bar(
        x=list(range(1, len(trips) + 1)),
        y=[t.net_pnl for t in trips],
        marker_color=[POSITIVE if t.net_pnl >= 0 else NEGATIVE for t in trips],
        customdata=[[t.symbol, t.direction, t.exit_time.strftime("%Y-%m-%d")] for t in trips],
        hovertemplate="Trade %{x}: %{customdata[0]} %{customdata[1]}<br>%{customdata[2]}<br>Net %{y:,.2f}<extra></extra>",
    ))
    figure.update_xaxes(title_text="Trade number")
    return _base_layout(figure, 300)


def _months_figure(trips: Sequence[RoundTrip]) -> go.Figure:
    months = by_month(trips)
    labels = [datetime.strptime(key, "%Y-%m").strftime("%b %Y") for key in months]
    values = list(months.values())
    figure = go.Figure(go.Bar(
        x=labels, y=values, marker_color=[POSITIVE if v >= 0 else NEGATIVE for v in values],
        text=[f"{v:,.0f}" for v in values], textposition="outside", cliponaxis=False,
        hovertemplate="%{x}<br>Net %{y:,.2f}<extra></extra>",
    ))
    return _base_layout(figure, 300)


def _symbols_figure(trips: Sequence[RoundTrip]) -> go.Figure:
    rows = list(reversed(by_symbol(trips)))  # best at the top of a horizontal bar chart
    values = [float(row["net_pnl"]) for row in rows]  # type: ignore[arg-type]
    figure = go.Figure(go.Bar(
        x=values, y=[str(row["symbol"]) for row in rows], orientation="h",
        marker_color=[POSITIVE if v >= 0 else NEGATIVE for v in values],
        hovertemplate="%{y}<br>Net %{x:,.2f}<extra></extra>",
    ))
    figure.update_xaxes(tickformat=",.0f")
    figure.update_yaxes(tickformat="")
    return _base_layout(figure, max(220, 34 * len(rows) + 60))


def _chart_html(figure: go.Figure) -> str:
    return figure.to_html(full_html=False, include_plotlyjs=False, config=CHART_CONFIG)


def _plotly_script(offline: bool) -> str:
    if offline:
        return f"<script>{plotly.offline.get_plotlyjs()}</script>"
    return f'<script src="{PLOTLY_CDN}" charset="utf-8"></script>'


# ---------------------------------------------------------------------- template filters

def _money(value: Optional[float]) -> str:
    return "-" if value is None else f"{value:,.2f}"


def _qty(value: float) -> str:
    """Share quantity: whole numbers without decimals, fractional shares with up to 4."""
    return f"{value:,.0f}" if float(value).is_integer() else f"{value:,.4f}".rstrip("0")


def _signed(value: Optional[float]) -> str:
    if value is None:
        return "-"
    return f"+{value:,.2f}" if value > 0 else f"{value:,.2f}"


def _pct(value: Optional[float], already_percent: bool = False) -> str:
    if value is None:
        return "-"
    return f"{value:.1f}%" if already_percent else f"{value * 100:.1f}%"


def _ratio(value: Optional[float]) -> str:
    return "-" if value is None else f"{value:.2f}"


def _duration(value: Optional[timedelta]) -> str:
    if value is None:
        return "-"
    minutes = int(value.total_seconds() // 60)
    days, minutes = divmod(minutes, 1440)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} d {hours} h"
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"


"""IBKR trade journal.

    python journal.py demo                         invented data -> data/demo_journal.sqlite + reports/demo_report.html
    python journal.py sync                         today's stock executions from TWS / IB Gateway (read-only)
    python journal.py sync --every 15              keep syncing every 15 minutes (Ctrl+C to stop)
    python journal.py import-flex trades.csv       history from an IBKR Flex Query CSV (several files allowed)
    python journal.py report                       reports/journal_report.html
    python journal.py report --since 2026-10-01 --symbol AAPL --offline
    python journal.py stats                        the summary in the console

Exit codes: 0 done, 1 stopped by a safety check, 2 config or input error.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import signal
import sys
from datetime import datetime, timezone
from typing import Optional, Sequence

from tradejournal import APP_NAME, __version__
from tradejournal.config import AppConfig, ConfigError, load_config
from tradejournal.connection import FatalError
from tradejournal.db import JournalDB
from tradejournal.demo import demo_executions
from tradejournal.flex_import import read_flex_csv
from tradejournal.ibkr_sync import ExecutionSync
from tradejournal.log_setup import setup_logging
from tradejournal.metrics import Summary, summarize
from tradejournal.paths import resolve
from tradejournal.report import write_report
from tradejournal.roundtrips import build_round_trips

log = logging.getLogger(APP_NAME)

DISCLAIMER = ("For education only, not financial advice. Trading involves risk of loss; use a paper "
              "account first. Full text: DISCLAIMER.md")


def parse_args(argv: Optional[Sequence[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Trade journal for Interactive Brokers stock executions.",
                                     epilog=DISCLAIMER)
    parser.add_argument("--config", default="config.toml", help="TOML config file (default: config.toml)")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)

    sync = commands.add_parser("sync", help="copy today's executions from TWS / IB Gateway")
    sync.add_argument("--every", type=float, metavar="MINUTES", help="keep running and sync every MINUTES")

    flex = commands.add_parser("import-flex", help="import executions from IBKR Flex Query CSV files")
    flex.add_argument("files", nargs="+", help="CSV files exported from a Flex Query (Trades section)")

    for name, text in (("report", "write the HTML report"), ("stats", "show the summary in the console")):
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--since", help="only trades closed on or after this date (YYYY-MM-DD, UTC)")
        sub.add_argument("--symbol", help="only this symbol")
        sub.add_argument("--demo", action="store_true", help="use the demo database")
        if name == "report":
            sub.add_argument("--out", help="output file (default: reports/journal_report.html)")
            sub.add_argument("--offline", action="store_true", help="embed plotly.js so the file works offline")

    commands.add_parser("demo", help="build the demo database and its report (no IBKR needed)")
    return parser.parse_args(argv)


def install_stop_signals() -> None:
    """Treat SIGTERM (Linux service stop) and SIGBREAK (Windows Ctrl+Break) like Ctrl+C."""
    def stop(signum: int, frame: object) -> None:
        raise KeyboardInterrupt

    for name in ("SIGTERM", "SIGBREAK"):
        sig = getattr(signal, name, None)
        if sig is not None:
            signal.signal(sig, stop)


# ---------------------------------------------------------------------- commands

def run_sync(config: AppConfig, every: Optional[float]) -> int:
    if every is not None and every < 1:
        log.error("--every must be at least 1 minute")
        return 2
    syncer = ExecutionSync(config, resolve(config.journal.database), every)
    try:
        totals = asyncio.run(syncer.run())
    except KeyboardInterrupt:
        totals = syncer.totals
        log.info("Stop requested")
    log.info("Sync finished: %d run(s), %d new execution(s), %d commission(s) filled in", totals.runs,
             totals.added, totals.updated)
    return 0


def run_import(config: AppConfig, files: Sequence[str]) -> int:
    status = 0
    with JournalDB(resolve(config.journal.database)) as db:
        for name in files:
            path = os.path.abspath(name)
            if not os.path.isfile(path):
                log.error("File not found: %s", path)
                status = 2
                continue
            parsed = read_flex_csv(path, config.journal.flex_time_zone, config.journal.stocks_only)
            result = db.save(parsed.executions)
            log.info("%s: %d trade row(s), %d new execution(s), %d commission(s) filled in, %d already known",
                     os.path.basename(path), parsed.rows, result.added, result.updated, result.unchanged)
            for reason, count in parsed.skipped.most_common():
                log.info("  skipped %d row(s): %s", count, reason)
        log.info("The journal now holds %d execution(s)", db.count())
    return status


def run_report(config: AppConfig, args: argparse.Namespace, demo: bool) -> int:
    since = _parse_since(args.since)
    if args.since and since is None:
        return 2
    database = resolve(config.journal.demo_database if demo else config.journal.database)
    if not os.path.isfile(database):
        log.error("No journal database at %s yet. Run 'journal.py %s' first.", database, "demo" if demo else "sync")
        return 2
    with JournalDB(database) as db:
        executions = db.executions(symbol=args.symbol)
    # Match the full history first, then filter whole trades: a trade opened before --since and
    # closed after it is kept complete instead of being cut in half.
    trips, still_open = build_round_trips(executions)
    execution_count = len(executions)
    if since is not None:
        trips = [trip for trip in trips if trip.exit_time >= since]
        execution_count = sum(trip.executions for trip in trips)
    summary = summarize(trips, config.journal.starting_equity)
    _log_summary(summary)
    if args.command == "stats":
        return 0

    default_name = "demo_report.html" if demo else "journal_report.html"
    out = os.path.abspath(args.out) if args.out else os.path.join(resolve(config.journal.report_folder), default_name)
    title = "Trade journal" + (f": {args.symbol.upper()}" if args.symbol else "")
    write_report(out, trips, still_open, summary, execution_count, title, demo, args.offline)
    log.info("Report written: %s", out)
    return 0


def run_demo(config: AppConfig) -> int:
    database = resolve(config.journal.demo_database)
    if os.path.exists(database):
        os.remove(database)  # the demo database is rebuilt from scratch on every run
    with JournalDB(database) as db:
        result = db.save(demo_executions())
        log.info("Demo journal %s: %d invented executions", database, result.added)
    report_args = argparse.Namespace(command="report", since=None, symbol=None, out=None, offline=False)
    return run_report(config, report_args, demo=True)


# ---------------------------------------------------------------------- helpers

def _parse_since(text: Optional[str]) -> Optional[datetime]:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        log.error("--since must look like 2026-10-01, got %r", text)
        return None


def _log_summary(s: Summary) -> None:
    if not s.trades:
        log.info("No closed round trips in the selected data")
        return

    def fmt(value: Optional[float], spec: str = ",.2f") -> str:
        return "-" if value is None else format(value, spec)

    log.info("Round trips %d (%d won, %d lost), win rate %s%%", s.trades, s.wins, s.losses, fmt(
        s.win_rate * 100 if s.win_rate is not None else None, ".1f"))
    log.info("Net P&L %s after %s commissions; expectancy %s per trade", fmt(s.net_pnl), fmt(s.commissions),
             fmt(s.expectancy))
    log.info("Profit factor %s, payoff ratio %s, max drawdown %s", fmt(s.profit_factor, ".2f"),
             fmt(s.payoff_ratio, ".2f"), fmt(s.max_drawdown))


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    config_path = resolve(args.config)
    try:
        config = load_config(config_path)
    except ConfigError as exc:
        if args.command != "demo" and not getattr(args, "demo", False):
            logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
            log.error("Config %s: %s", config_path, exc)
            return 2
        config = AppConfig()  # the demo works without a config file

    setup_logging(config.logging, APP_NAME)
    install_stop_signals()
    try:
        if args.command == "sync":
            return run_sync(config, args.every)
        if args.command == "import-flex":
            return run_import(config, args.files)
        if args.command in ("report", "stats"):
            return run_report(config, args, demo=args.demo)
        return run_demo(config)
    except FatalError as exc:
        log.critical("Stopped: %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())

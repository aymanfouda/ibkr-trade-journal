"""Copy executions from TWS / IB Gateway into the journal database.

The API returns the executions of the current day (TWS keeps up to 7 days when its trade log is
set to show more days). Run ``journal.py sync`` once a day after the close, or keep it running
with ``--every``; for older history import a Flex Query file (``journal.py import-flex``).

The connection is read-only and uses the same never-give-up reconnect policy as the bot: when
TWS is not running yet, the sync waits for it instead of failing.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Optional

from ib_async import IB, ExecutionFilter, Fill
from ib_async.util import UNSET_DOUBLE

from .config import AppConfig
from .connection import ConnectionManager, FatalError, RetryableError, mask_account
from .db import Execution, JournalDB

log = logging.getLogger(__name__)

REQUEST_TIMEOUT_SEC = 30.0
COMMISSION_WAIT_SEC = 3.0  # commission reports arrive shortly after their executions
SIDES = {"BOT": "BUY", "SLD": "SELL"}


@dataclass
class SyncTotals:
    runs: int = 0
    received: int = 0
    added: int = 0
    updated: int = 0
    skipped: int = 0


def to_execution(fill: Fill) -> Optional[Execution]:
    """Convert an ib_async Fill; returns None for fills the journal cannot use."""
    ex, contract, report = fill.execution, fill.contract, fill.commissionReport
    side = SIDES.get(ex.side)
    if side is None or ex.shares <= 0 or not ex.execId:
        return None
    has_commission = bool(report.execId) and report.commission != UNSET_DOUBLE
    return Execution(
        exec_id=ex.execId,
        account=ex.acctNumber,
        symbol=contract.symbol,
        con_id=contract.conId or None,
        sec_type=contract.secType,
        currency=contract.currency,
        side=side,
        quantity=float(ex.shares),
        price=float(ex.price),
        commission=abs(report.commission) if has_commission else None,
        commission_currency=(report.currency or None) if has_commission else None,
        exec_time=ex.time,
        exchange=ex.exchange,
        order_ref=ex.orderRef or "",
        perm_id=ex.permId or None,
        source="api",
    )


class ExecutionSync:
    def __init__(self, config: AppConfig, db_path: str, every_min: Optional[float]) -> None:
        self._config = config
        self._db_path = db_path
        self._every_sec = every_min * 60 if every_min else None
        self._ib = IB()
        self._stop = asyncio.Event()
        self._account = ""
        self.totals = SyncTotals()
        self._manager = ConnectionManager(self._ib, config.connection, self._on_ready)

    async def run(self) -> SyncTotals:
        """Sync once (or every ``every_min`` minutes until Ctrl+C)."""
        periodic = asyncio.create_task(self._periodic(), name="periodic") if self._every_sec else None
        try:
            await self._manager.run(self._stop)
        finally:
            if periodic is not None:
                periodic.cancel()
                await asyncio.gather(periodic, return_exceptions=True)
        return self.totals

    async def _on_ready(self) -> None:
        self._account = self._resolve_account()
        await self.sync_once()
        if self._every_sec is None:
            self._stop.set()

    def _resolve_account(self) -> str:
        accounts = self._ib.managedAccounts()
        configured = self._config.connection.account
        if configured:
            if configured not in accounts:
                raise FatalError(f"account {mask_account(configured)} is not part of this TWS login")
            return configured
        if len(accounts) == 1:
            return accounts[0]
        if not accounts:
            raise RetryableError("TWS reported no accounts yet")
        raise FatalError("this login has several accounts; set connection.account in the config")

    async def sync_once(self) -> None:
        fills = await asyncio.wait_for(
            self._ib.reqExecutionsAsync(ExecutionFilter(acctCode=self._account)), REQUEST_TIMEOUT_SEC)
        if fills:
            await asyncio.sleep(COMMISSION_WAIT_SEC)
        executions = []
        skipped = 0
        for fill in fills:
            execution = to_execution(fill)
            if execution is None or (self._config.journal.stocks_only and execution.sec_type != "STK"):
                skipped += 1
                continue
            executions.append(execution)
        with JournalDB(self._db_path) as db:
            result = db.save(executions)
            total = db.count()
        t = self.totals
        t.runs += 1
        t.received += len(fills)
        t.added += result.added
        t.updated += result.updated
        t.skipped += skipped
        log.info("Sync account %s: %d execution(s) from IBKR, %d new, %d commission(s) filled in, %d skipped "
                 "(not stocks or incomplete); %d in the journal", mask_account(self._account), len(fills),
                 result.added, result.updated, skipped, total)

    async def _periodic(self) -> None:
        assert self._every_sec is not None
        while not self._stop.is_set():
            try:
                await asyncio.wait_for(self._stop.wait(), self._every_sec)
                return
            except asyncio.TimeoutError:
                pass
            if self._manager.state == "connected":
                try:
                    await self.sync_once()
                except (asyncio.TimeoutError, ConnectionError) as exc:
                    log.warning("Sync failed (%s); trying again at the next interval", type(exc).__name__)

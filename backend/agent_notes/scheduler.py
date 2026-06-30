"""Background scheduler for proactive graph maintenance.

Drives the graph layer's deterministic adaptive-topology pass (root-index shortcuts
for hot/recent docs). This is system code, not an agent — there is no longer a
dedicated note-keeping agent.
"""
from __future__ import annotations

import asyncio
import logging

from .notes import NoteStore

log = logging.getLogger("agent_notes.scheduler")


class MaintenanceScheduler:
    def __init__(self, store: NoteStore, interval_seconds: int):
        self.store = store
        self.interval = interval_seconds
        self._task: asyncio.Task | None = None
        self._stopping = asyncio.Event()

    async def _loop(self) -> None:
        log.info("maintenance scheduler started, interval=%ss", self.interval)
        while not self._stopping.is_set():
            try:
                await asyncio.to_thread(self.store.maintain)
            except Exception:
                log.exception("maintenance run failed")
            try:
                await asyncio.wait_for(self._stopping.wait(), timeout=self.interval)
            except asyncio.TimeoutError:
                pass
        log.info("maintenance scheduler stopped")

    def start(self) -> None:
        if self.interval <= 0:
            log.info("maintenance scheduler disabled (interval=%s)", self.interval)
            return
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._loop(), name="agent_notes.maintenance")

    async def stop(self) -> None:
        if self._task is None:
            return
        self._stopping.set()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

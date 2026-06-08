"""Push live store updates over WebSocket (mirrors OrderFlowBot tick/quote push)."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Literal

from orderflowdash.data.market_state_store import MarketStateEntry
from orderflowdash.web.ws_feed import WSBroadcaster

if TYPE_CHECKING:
    from orderflowdash.web.context import DashboardContext

logger = logging.getLogger(__name__)

UpdateKind = Literal["tick", "analysis"]

# Cap quote WS rate during fast IBKR polls (OrderFlowBot uses ~20 Hz in sim).
_MIN_QUOTE_INTERVAL_SEC = 1.0 / 20.0
_CHART_INTERVAL_SEC = 3.0
_DEFERRED_INTERVAL_SEC = 8.0


class LiveFeedPublisher:
    """Called from the worker thread when the store updates."""

    def __init__(self, ctx: DashboardContext, broadcaster: WSBroadcaster) -> None:
        self._ctx = ctx
        self._broadcaster = broadcaster
        self._last_quote_mono = 0.0
        self._last_chart_mono = 0.0
        self._last_deferred_mono = 0.0
        self._last_panels_mono = 0.0

    def on_store_update(self, entry: MarketStateEntry, kind: UpdateKind) -> None:
        del entry
        now = time.monotonic()
        if now - self._last_quote_mono >= _MIN_QUOTE_INTERVAL_SEC:
            self._last_quote_mono = now
            try:
                self._broadcaster.broadcast_sync(self._ctx.build_quote_ws_message())
            except Exception:
                logger.exception("quote WS broadcast failed")

        if now - self._last_chart_mono >= _CHART_INTERVAL_SEC:
            self._last_chart_mono = now
            self._broadcaster.run_async(self._push_chart)

        if kind == "analysis" and now - self._last_panels_mono >= 1.0:
            self._last_panels_mono = now
            self._broadcaster.run_async(self._push_critical_panels)

        if kind == "analysis" and now - self._last_deferred_mono >= _DEFERRED_INTERVAL_SEC:
            self._last_deferred_mono = now
            self._broadcaster.run_async(self._push_deferred_panels)

    async def push_hydrate(self, ws) -> None:
        """Initial burst when a client connects — keep the event loop responsive."""
        state = self._ctx.build_state(quick=True)
        await self._broadcaster.send_to(ws, {"type": "system", **state})

        try:
            critical, chart, deferred = await asyncio.gather(
                asyncio.to_thread(self._ctx.build_critical_partials),
                asyncio.to_thread(self._ctx.build_chart_payload),
                asyncio.to_thread(self._ctx.build_deferred_partials),
            )
        except Exception:
            logger.exception("WS hydrate panel build failed")
            return

        if critical:
            await self._broadcaster.send_to(
                ws, {"type": "panels_critical", "panels": critical}
            )
        await self._broadcaster.send_to(ws, {"type": "chart", **chart})
        if deferred:
            await self._broadcaster.send_to(
                ws, {"type": "panels_deferred", "panels": deferred}
            )

    async def _push_chart(self) -> None:
        try:
            chart = await asyncio.to_thread(self._ctx.build_chart_payload)
            await self._broadcaster.broadcast({"type": "chart", **chart})
        except Exception:
            logger.exception("chart WS broadcast failed")

    async def _push_critical_panels(self) -> None:
        try:
            panels = await asyncio.to_thread(self._ctx.build_critical_partials)
            if panels:
                await self._broadcaster.broadcast(
                    {"type": "panels_critical", "panels": panels}
                )
        except Exception:
            logger.exception("critical panels WS broadcast failed")

    async def _push_deferred_panels(self) -> None:
        try:
            panels = await asyncio.to_thread(self._ctx.build_deferred_partials)
            if panels:
                await self._broadcaster.broadcast(
                    {"type": "panels_deferred", "panels": panels}
                )
        except Exception:
            logger.exception("deferred panels WS broadcast failed")

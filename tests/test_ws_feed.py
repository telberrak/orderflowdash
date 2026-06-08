"""WS broadcaster thread-bridge tests."""

from __future__ import annotations

import asyncio

from orderflowdash.web.ws_feed import WSBroadcaster


def test_pending_broadcast_flushes_when_loop_attached() -> None:
    broadcaster = WSBroadcaster()
    seen: list[dict] = []

    async def _run() -> None:
        async def _capture_broadcast(message: dict) -> None:
            seen.append(message)

        broadcaster.broadcast = _capture_broadcast  # type: ignore[method-assign]
        broadcaster.broadcast_sync({"type": "quote", "current_price": 5900.0})
        assert not seen
        broadcaster.set_loop(asyncio.get_running_loop())
        await asyncio.sleep(0.05)
        assert seen and seen[0]["type"] == "quote"

    asyncio.run(_run())

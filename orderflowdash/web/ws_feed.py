"""WebSocket broadcaster — fan-out JSON to dashboard clients (OrderFlowBot pattern)."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from starlette.websockets import WebSocket

logger = logging.getLogger(__name__)

JsonPayload = dict[str, Any]
PendingKind = Literal["msg", "factory"]
_MAX_PENDING = 256


def _json_dumps(payload: JsonPayload) -> str:
    return json.dumps(payload, default=str)


@dataclass
class WSBroadcaster:
    """Holds connected clients and broadcasts typed JSON payloads."""

    clients: set[WebSocket] = field(default_factory=set)
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _loop: asyncio.AbstractEventLoop | None = field(default=None, init=False, repr=False)
    _pending: deque[tuple[PendingKind, Any]] = field(
        default_factory=deque, init=False, repr=False
    )
    _pending_lock: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop
        self._flush_pending()

    async def register(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self.clients.add(ws)

    async def unregister(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(ws)

    async def send_to(self, ws: WebSocket, message: JsonPayload) -> None:
        await ws.send_text(_json_dumps(message))

    async def broadcast(self, message: JsonPayload) -> None:
        dead: list[WebSocket] = []
        async with self._lock:
            snapshot = list(self.clients)
        if not snapshot:
            return
        payload = _json_dumps(message)
        for ws in snapshot:
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            await self.unregister(ws)

    def _enqueue(self, kind: PendingKind, item: Any) -> None:
        with self._pending_lock:
            if len(self._pending) >= _MAX_PENDING:
                self._pending.popleft()
            self._pending.append((kind, item))

    def _flush_pending(self) -> None:
        loop = self._loop
        if loop is None or not loop.is_running():
            return
        while True:
            with self._pending_lock:
                if not self._pending:
                    break
                kind, item = self._pending.popleft()
            if kind == "msg":
                self._schedule(self.broadcast(item))
            else:
                self._schedule(item())

    def _schedule(self, coro: Awaitable[None]) -> None:
        """Schedule coroutine on the uvicorn loop from any thread."""
        loop = self._loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(coro, loop)  # type: ignore[arg-type]
            return
        if asyncio.iscoroutine(coro):
            coro.close()

    def broadcast_sync(self, message: JsonPayload) -> None:
        """Bridge from worker / sync threads onto the asyncio loop."""
        loop = self._loop
        if loop is None or not loop.is_running():
            self._enqueue("msg", message)
            return
        self._schedule(self.broadcast(message))

    def run_async(self, factory: Callable[[], Awaitable[None]]) -> None:
        """Schedule async work; factory avoids un-awaited coroutine warnings."""
        loop = self._loop
        if loop is None or not loop.is_running():
            self._enqueue("factory", factory)
            return
        self._schedule(factory())

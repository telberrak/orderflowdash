"""Thread-safe in-memory store for latest snapshots and analysis bundles."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone

from collections.abc import Callable

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.pipeline import AnalysisBundle


def state_key(symbol: str, timeframe: str) -> str:
    return f"{symbol}:{timeframe}"


@dataclass
class MarketStateEntry:
    snapshot: MarketSnapshot
    bundle: AnalysisBundle | None
    updated_at: datetime
    error: str | None = None
    version: int = 0


@dataclass
class WorkerHealth:
    running: bool = False
    last_poll_at: datetime | None = None
    last_error: str | None = None
    poll_count: int = 0


StoreListener = Callable[["MarketStateEntry", str], None]


class MarketStateStore:
    """Thread-safe symbol/timeframe → latest market state."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._entries: dict[str, MarketStateEntry] = {}
        self._version = 0
        self._health = WorkerHealth()
        self._listener: StoreListener | None = None

    def set_listener(self, listener: StoreListener | None) -> None:
        with self._lock:
            self._listener = listener

    def put(
        self,
        symbol: str,
        timeframe: str,
        snapshot: MarketSnapshot,
        bundle: AnalysisBundle | None,
        error: str | None = None,
        *,
        update_kind: str = "tick",
    ) -> MarketStateEntry:
        key = state_key(symbol, timeframe)
        listener: StoreListener | None
        with self._lock:
            self._version += 1
            entry = MarketStateEntry(
                snapshot=snapshot,
                bundle=bundle,
                updated_at=datetime.now(timezone.utc),
                error=error,
                version=self._version,
            )
            self._entries[key] = entry
            listener = self._listener
        if listener is not None:
            listener(entry, update_kind)
        return entry

    def get(self, symbol: str, timeframe: str) -> MarketStateEntry | None:
        with self._lock:
            return self._entries.get(state_key(symbol, timeframe))

    def get_all(self) -> dict[str, MarketStateEntry]:
        with self._lock:
            return dict(self._entries)

    def clear_symbol(self, symbol: str) -> None:
        sym = symbol.upper()
        prefix = f"{sym}:"
        with self._lock:
            for key in [k for k in self._entries if k.startswith(prefix)]:
                del self._entries[key]

    def clear_entry(self, symbol: str, timeframe: str) -> None:
        key = state_key(symbol, timeframe)
        with self._lock:
            self._entries.pop(key, None)

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def update_health(
        self,
        *,
        running: bool | None = None,
        last_poll_at: datetime | None = None,
        last_error: str | None = None,
        poll_count: int | None = None,
    ) -> None:
        with self._lock:
            if running is not None:
                self._health.running = running
            if last_poll_at is not None:
                self._health.last_poll_at = last_poll_at
            if last_error is not None:
                self._health.last_error = last_error
            if poll_count is not None:
                self._health.poll_count = poll_count

    def health(self) -> WorkerHealth:
        with self._lock:
            return WorkerHealth(
                running=self._health.running,
                last_poll_at=self._health.last_poll_at,
                last_error=self._health.last_error,
                poll_count=self._health.poll_count,
            )

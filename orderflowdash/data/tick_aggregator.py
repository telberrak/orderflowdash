from __future__ import annotations

import json
from collections import deque
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from orderflowdash.data.market_state import Tick
from orderflowdash.settings import SessionSettings, load_settings


class SessionTickAggregator:
    """Rolling session tick buffer with disk persistence for tick-based volume profile."""

    def __init__(
        self,
        symbol: str,
        max_ticks: int = 50_000,
        cache_dir: Path | str | None = None,
        settings: SessionSettings | None = None,
    ) -> None:
        self.symbol = symbol.upper()
        self.max_ticks = max_ticks
        app = load_settings()
        self.settings = settings or app.session
        base = Path(cache_dir) if cache_dir else Path(__file__).resolve().parents[2]
        self.cache_dir = base / self.settings.cache_dir / "ticks"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_file = self.cache_dir / f"{self.symbol}.jsonl"
        self._ticks: deque[Tick] = deque(maxlen=max_ticks)
        self._load()

    def __len__(self) -> int:
        return len(self._ticks)

    def ticks(self) -> list[Tick]:
        return list(self._ticks)

    def add(self, tick: Tick) -> None:
        if self._ticks:
            last = self._ticks[-1]
            if (
                last.timestamp == tick.timestamp
                and last.price == tick.price
                and last.size == tick.size
                and last.side == tick.side
            ):
                return
        self._ticks.append(tick)
        self._append_to_disk(tick)

    def add_many(self, ticks: list[Tick]) -> None:
        for tick in ticks:
            self._ticks.append(tick)
        self._rewrite_disk()

    def merge_historical(self, ticks: list[Tick]) -> None:
        """Prepend historical ticks, dedupe by timestamp+price+size."""
        existing = {(t.timestamp.isoformat(), t.price, t.size) for t in self._ticks}
        merged: list[Tick] = []
        for tick in ticks:
            key = (tick.timestamp.isoformat(), tick.price, tick.size)
            if key not in existing:
                merged.append(tick)
                existing.add(key)
        merged.extend(self._ticks)
        self._ticks = deque(merged[-self.max_ticks :], maxlen=self.max_ticks)
        self._rewrite_disk()

    def clear(self) -> None:
        self._ticks.clear()
        if self.cache_file.exists():
            self.cache_file.unlink()

    def _load(self) -> None:
        if not self.cache_file.exists():
            return
        try:
            with self.cache_file.open(encoding="utf-8") as f:
                for line in f:
                    raw = json.loads(line)
                    self._ticks.append(
                        Tick(
                            timestamp=datetime.fromisoformat(raw["timestamp"]),
                            price=raw["price"],
                            size=raw["size"],
                            side=raw.get("side", "unknown"),
                        )
                    )
        except (json.JSONDecodeError, OSError, KeyError, ValueError):
            self._ticks.clear()

    def _append_to_disk(self, tick: Tick) -> None:
        try:
            with self.cache_file.open("a", encoding="utf-8") as f:
                f.write(
                    json.dumps(
                        {
                            "timestamp": tick.timestamp.isoformat(),
                            "price": tick.price,
                            "size": tick.size,
                            "side": tick.side,
                        }
                    )
                    + "\n"
                )
        except OSError:
            pass

    def _rewrite_disk(self) -> None:
        try:
            with self.cache_file.open("w", encoding="utf-8") as f:
                for tick in self._ticks:
                    f.write(
                        json.dumps(
                            {
                                "timestamp": tick.timestamp.isoformat(),
                                "price": tick.price,
                                "size": tick.size,
                                "side": tick.side,
                            }
                        )
                        + "\n"
                    )
        except OSError:
            pass

"""Watchlist model — desk-wide decision summary per symbol."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml


@dataclass
class WatchlistEntry:
    symbol: str
    decision: str = "WAIT"
    confidence: float = 0.0
    long_score: float = 0.0
    short_score: float = 0.0
    behaviour: str = ""
    rr_ratio: float | None = None
    updated_at: datetime | None = None
    stale: bool = True
    simulation_progress: float | None = None
    data_source: str = ""


@dataclass
class WatchlistConfig:
    default: list[str]
    groups: dict[str, list[str]]

    @classmethod
    def from_yaml(cls, path: Path | str | None = None) -> WatchlistConfig:
        if path is None:
            path = Path(__file__).resolve().parents[2] / "config" / "watchlist.yaml"
        config_path = Path(path)
        raw: dict = {}
        if config_path.exists():
            with config_path.open(encoding="utf-8") as f:
                raw = yaml.safe_load(f) or {}
        default = [s.upper() for s in raw.get("default", ["ES", "NQ", "CL", "GC"])]
        groups = {
            name: [s.upper() for s in symbols]
            for name, symbols in (raw.get("groups") or {}).items()
        }
        return cls(default=default, groups=groups)

    def symbols(self) -> list[str]:
        return list(self.default)

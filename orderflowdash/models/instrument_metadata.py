from __future__ import annotations

import dataclasses
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import yaml


@dataclass(frozen=True)
class InstrumentMetadata:
    symbol: str
    description: str
    tick_size: float
    point_value: float
    multiplier: float
    currency: str
    exchange: str
    category: str = "unknown"
    ib_symbol: str | None = None
    ib_exchange: str | None = None
    ib_currency: str | None = None

    def ticks_from_points(self, points: float) -> int:
        if self.tick_size <= 0:
            return 0
        return int(round(points / self.tick_size))

    def points_from_ticks(self, ticks: int) -> float:
        return ticks * self.tick_size

    def round_to_tick(self, price: float) -> float:
        if self.tick_size <= 0:
            return price
        return round(round(price / self.tick_size) * self.tick_size, 10)


class InstrumentRegistry:
    """Metadata-driven instrument lookup — no hardcoded symbol logic."""

    def __init__(self, instruments: dict[str, InstrumentMetadata]) -> None:
        self._instruments = instruments

    @classmethod
    def from_yaml(cls, path: Path | str | None = None) -> InstrumentRegistry:
        if path is None:
            path = Path(__file__).resolve().parents[2] / "config" / "instruments.yaml"
        config_path = Path(path)
        with config_path.open(encoding="utf-8") as f:
            raw = yaml.safe_load(f)
        instruments = {}
        fields = {f.name for f in dataclasses.fields(InstrumentMetadata)}
        for symbol, data in raw.get("instruments", {}).items():
            filtered = {k: v for k, v in data.items() if k in fields}
            instruments[symbol] = InstrumentMetadata(**filtered)
        return cls(instruments)

    def get(self, symbol: str) -> InstrumentMetadata:
        key = symbol.upper()
        if key not in self._instruments:
            raise KeyError(f"Unknown instrument: {symbol}")
        return self._instruments[key]

    def symbols(self) -> list[str]:
        return sorted(self._instruments.keys())

    def __iter__(self) -> Iterator[InstrumentMetadata]:
        return iter(self._instruments.values())

    def __contains__(self, symbol: str) -> bool:
        return symbol.upper() in self._instruments

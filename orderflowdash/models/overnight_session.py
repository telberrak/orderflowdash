"""Overnight session OHLC and order-flow summary."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class OvernightSession:
    high: float | None = None
    low: float | None = None
    open: float | None = None
    close: float | None = None
    delta: float | None = None
    buy_volume: float | None = None
    sell_volume: float | None = None

    @property
    def total_volume(self) -> float:
        return (self.buy_volume or 0.0) + (self.sell_volume or 0.0)

    def has_price_range(self) -> bool:
        return (
            self.high is not None
            and self.low is not None
            and self.high > self.low
        )

    def has_flow_data(self) -> bool:
        if self.delta is not None:
            return True
        return self.total_volume > 0

"""Market internals feed readings."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class InternalsSource(str, Enum):
    LIVE = "LIVE"
    REPLAYED = "REPLAYED"
    SIMULATED = "SIMULATED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass
class MarketInternalsFeed:
    """Optional breadth / confirmation readings attached to a snapshot."""

    spy_pct: float | None = None
    qqq_pct: float | None = None
    vix_pct: float | None = None
    tick: int | None = None
    add: int | None = None
    sector_breadth_pct: float | None = None
    nvda_pct: float | None = None
    msft_pct: float | None = None
    aapl_pct: float | None = None
    amzn_pct: float | None = None
    meta_pct: float | None = None
    googl_pct: float | None = None
    source: str = "unavailable"  # live | replayed | simulated

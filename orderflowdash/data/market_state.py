from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

SCHEMA_VERSION = 3


class ValuePosition(str, Enum):
    ABOVE_VALUE = "Above Value"
    BELOW_VALUE = "Below Value"
    INSIDE_VALUE = "Inside Value"


class VwapPosition(str, Enum):
    ABOVE_VWAP = "Above VWAP"
    BELOW_VWAP = "Below VWAP"
    AT_VWAP = "At VWAP"


class Bias(str, Enum):
    BULLISH = "Bullish"
    BEARISH = "Bearish"
    NEUTRAL = "Neutral"
    PULLBACK = "Pullback"
    BALANCE = "Balance"


class DayType(str, Enum):
    TREND_UP = "Trend Day Up"
    TREND_DOWN = "Trend Day Down"
    BALANCE = "Balance Day"
    RANGE = "Range Day"
    DOUBLE_DISTRIBUTION = "Double Distribution"
    FAILED_BREAKOUT = "Failed Breakout Day"
    INSIDE = "Inside Day"


class ControlState(str, Enum):
    STRONG_BUYERS = "Strong Buyers"
    WEAK_BUYERS = "Weak Buyers"
    NEUTRAL = "Neutral"
    WEAK_SELLERS = "Weak Sellers"
    STRONG_SELLERS = "Strong Sellers"


class BehaviourState(str, Enum):
    BUYER_ABSORPTION = "Buyer Absorption"
    STRONG_BUYER_ABSORPTION = "Strong Buyer Absorption"
    SELLER_ABSORPTION = "Seller Absorption"
    STRONG_SELLER_ABSORPTION = "Strong Seller Absorption"
    BUYER_EXHAUSTION = "Buyer Exhaustion"
    SELLER_EXHAUSTION = "Seller Exhaustion"
    INITIATIVE_BUYING = "Initiative Buying"
    INITIATIVE_SELLING = "Initiative Selling"
    RESPONSIVE_BUYING = "Responsive Buying"
    RESPONSIVE_SELLING = "Responsive Selling"
    NEUTRAL = "Neutral"


class AcceptanceState(str, Enum):
    ACCEPTED_BREAKOUT = "Accepted Breakout"
    REJECTED_BREAKOUT = "Rejected Breakout"
    FAILED_AUCTION = "Failed Auction"
    NONE = "None"


@dataclass
class Bar:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    buy_volume: float = 0.0
    sell_volume: float = 0.0


@dataclass
class Tick:
    timestamp: datetime
    price: float
    size: float
    side: str  # "buy" | "sell" | "unknown"


@dataclass
class MarketSnapshot:
    """Normalized market state consumed by all engines."""

    symbol: str
    timeframe: str
    current_price: float
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    # Auction levels
    pdh: float | None = None
    pdl: float | None = None
    pdc: float | None = None
    onh: float | None = None
    onl: float | None = None
    vwap: float | None = None
    poc: float | None = None
    vah: float | None = None
    val: float | None = None
    weekly_high: float | None = None
    weekly_low: float | None = None
    session_high: float | None = None
    session_low: float | None = None
    hvn_levels: list[float] = field(default_factory=list)
    lvn_levels: list[float] = field(default_factory=list)
    bid: float | None = None
    ask: float | None = None

    # Order flow
    buy_volume: float = 0.0
    sell_volume: float = 0.0
    delta: float = 0.0
    cumulative_delta: float = 0.0
    trade_count: int = 0
    avg_trade_size: float = 0.0

    # Series for structure / behaviour
    bars: list[Bar] = field(default_factory=list)
    htf_bars: dict[str, list[Bar]] = field(default_factory=dict)
    recent_ticks: list[Tick] = field(default_factory=list)
    volume_profile_source: str = "bars"  # bars | ticks

    # Connection
    connected: bool = False
    data_source: str = "mock"
    internals_feed: object | None = None
    overnight_session: object | None = None


def normalize_snapshot(snapshot: MarketSnapshot) -> MarketSnapshot:
    """Rebuild snapshot against the current schema (handles stale in-memory classes)."""
    values: dict[str, object] = {}
    for field_def in dataclasses.fields(MarketSnapshot):
        try:
            values[field_def.name] = getattr(snapshot, field_def.name)
        except AttributeError:
            if field_def.default is not dataclasses.MISSING:
                values[field_def.name] = field_def.default
            elif field_def.default_factory is not dataclasses.MISSING:
                values[field_def.name] = field_def.default_factory()
            else:
                raise
    return MarketSnapshot(**values)  # type: ignore[arg-type]

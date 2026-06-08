from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Decision(str, Enum):
    """Legacy execution flag for alerts/watchlist (ACTIVE only)."""

    LONG = "LONG"
    SHORT = "SHORT"
    WAIT = "WAIT"


class MarketBias(str, Enum):
    STRONG_BULLISH = "STRONG BULLISH BIAS"
    BULLISH = "BULLISH BIAS"
    NEUTRAL = "NEUTRAL"
    BEARISH = "BEARISH BIAS"
    STRONG_BEARISH = "STRONG BEARISH BIAS"


class TradeState(str, Enum):
    LONG_ACTIVE = "LONG ACTIVE"
    LONG_SETUP_FORMING = "LONG SETUP FORMING"
    WAIT_FOR_LONG_CONFIRMATION = "WAIT FOR LONG CONFIRMATION"
    NEUTRAL = "NEUTRAL"
    WAIT_FOR_SHORT_CONFIRMATION = "WAIT FOR SHORT CONFIRMATION"
    SHORT_SETUP_FORMING = "SHORT SETUP FORMING"
    SHORT_ACTIVE = "SHORT ACTIVE"


class AlertType(str, Enum):
    ABSORPTION = "absorption"
    EXHAUSTION = "exhaustion"
    FAILED_AUCTION = "failed_auction"
    ACCEPTED_BREAKOUT = "accepted_breakout"
    REJECTED_BREAKOUT = "rejected_breakout"
    LIQUIDITY_APPROACH = "liquidity_approach"
    HIGH_QUALITY_SETUP = "high_quality_setup"
    POOR_RR = "poor_rr"


@dataclass
class Alert:
    alert_type: AlertType
    message: str
    severity: str = "info"  # info | warning | critical


@dataclass
class TradePlan:
    entry_zone: tuple[float, float] | None = None
    stop: float | None = None
    target_1: float | None = None
    target_2: float | None = None
    risk_points: float | None = None
    reward_points: float | None = None
    rr_ratio: float | None = None


@dataclass
class ChecklistItem:
    label: str
    met: bool


@dataclass
class TradeReadiness:
    score: float  # 0–100
    direction: str  # long | short | neutral
    label: str = "Not Tradeable"
    missing: list[ChecklistItem] = field(default_factory=list)


@dataclass
class TradeDecision:
    decision: Decision
    trade_state: TradeState = TradeState.NEUTRAL
    confidence: float = 0.0
    long_score: float = 0.0
    short_score: float = 0.0
    wait_score: float = 0.0
    market_bias: MarketBias = MarketBias.NEUTRAL
    market_bias_reason: str = ""
    long_edge_band: str = "No Edge"
    short_edge_band: str = "No Edge"
    conflict_level: str = "LOW"
    conflict_reasons: list[str] = field(default_factory=list)
    major_blockers: list[str] = field(default_factory=list)
    context_items: list[str] = field(default_factory=list)
    trigger_items: list[str] = field(default_factory=list)
    to_become_long: list[ChecklistItem] = field(default_factory=list)
    to_become_short: list[ChecklistItem] = field(default_factory=list)
    trade_readiness: TradeReadiness = field(
        default_factory=lambda: TradeReadiness(0.0, "neutral")
    )
    rejection_detail: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    plan: TradePlan = field(default_factory=TradePlan)
    alerts: list[Alert] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)

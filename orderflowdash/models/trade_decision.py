from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class Decision(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    WAIT = "WAIT"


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
class TradeDecision:
    decision: Decision
    confidence: float  # 0-100
    long_score: float
    short_score: float
    wait_score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    plan: TradePlan = field(default_factory=TradePlan)
    alerts: list[Alert] = field(default_factory=list)
    context: dict[str, Any] = field(default_factory=dict)

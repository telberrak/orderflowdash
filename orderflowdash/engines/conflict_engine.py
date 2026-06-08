"""Detect contradictory signals across structure, auction, flow, and behaviour."""

from __future__ import annotations

from dataclasses import dataclass, field

from orderflowdash.data.market_state import (
    Bias,
    ControlState,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    SELLER_ABSORPTION_STATES,
    BehaviourResult,
)
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics


@dataclass
class ConflictResult:
    level: str  # LOW | MEDIUM | HIGH
    reasons: list[str] = field(default_factory=list)
    penalty: float = 0.0  # 0–25 subtracted from trade confidence


class ConflictEngine:
    def analyze(
        self,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
    ) -> ConflictResult:
        points = 0
        reasons: list[str] = []

        def add(msg: str, weight: int) -> None:
            nonlocal points
            if msg not in reasons:
                reasons.append(msg)
            points += weight

        bias = structure.bias_score if structure.bias_score is not None else 50.0
        bull_tfs = sum(
            1
            for r in structure.timeframe_biases
            if r.data_available and r.bias == Bias.BULLISH
        )
        bear_tfs = sum(
            1
            for r in structure.timeframe_biases
            if r.data_available and r.bias == Bias.BEARISH
        )

        if bias >= 55 and orderflow.control_state in (
            ControlState.STRONG_SELLERS,
            ControlState.WEAK_SELLERS,
        ):
            add("Bullish structure but bearish order flow control", 3)
        if bias <= 45 and orderflow.control_state in (
            ControlState.STRONG_BUYERS,
            ControlState.WEAK_BUYERS,
        ):
            add("Bearish structure but bullish order flow control", 3)

        if bull_tfs >= 2 and bear_tfs >= 2:
            add("Mixed HTF candle bias (bullish and bearish timeframes)", 3)

        if auction.vwap_position == VwapPosition.ABOVE_VWAP and orderflow.delta < 0:
            add("Above VWAP with negative delta", 2)
        if auction.vwap_position == VwapPosition.BELOW_VWAP and orderflow.delta > 0:
            add("Below VWAP with positive delta", 2)

        if auction.value_position == ValuePosition.ABOVE_VALUE and behaviour.behaviour in SELLER_ABSORPTION_STATES:
            add("Above value with seller absorption", 2)
        if auction.value_position == ValuePosition.BELOW_VALUE and behaviour.behaviour in BUYER_ABSORPTION_STATES:
            add("Below value with buyer absorption", 2)

        if behaviour.behaviour in SELLER_ABSORPTION_STATES and orderflow.delta > 0:
            add("Aggressive buyers active but price not moving higher", 2)
        if behaviour.behaviour in BUYER_ABSORPTION_STATES and orderflow.delta < 0:
            add("Aggressive sellers active but price not moving lower", 2)

        if points >= 7:
            level = "HIGH"
            penalty = 20.0
        elif points >= 4:
            level = "MEDIUM"
            penalty = 10.0
        else:
            level = "LOW"
            penalty = 0.0 if points == 0 else 4.0

        return ConflictResult(level=level, reasons=reasons, penalty=penalty)

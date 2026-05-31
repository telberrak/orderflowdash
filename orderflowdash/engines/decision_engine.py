from __future__ import annotations

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
    ControlState,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.trade_decision import Alert, AlertType, Decision, TradeDecision, TradePlan


class DecisionEngine:
    """Section 7 — Final Decision: LONG / SHORT / WAIT with scoring model."""

    SCORE_THRESHOLD = 75
    SCORE_MARGIN = 20

    ABSORPTION_STATES = {
        BehaviourState.BUYER_ABSORPTION,
        BehaviourState.SELLER_ABSORPTION,
    }

    INITIATIVE_LONG = {BehaviourState.INITIATIVE_BUYING, BehaviourState.RESPONSIVE_BUYING}
    INITIATIVE_SHORT = {BehaviourState.INITIATIVE_SELLING, BehaviourState.RESPONSIVE_SELLING}

    def analyze(
        self,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
    ) -> TradeDecision:
        long_score = self._long_score(
            auction, structure, orderflow, behaviour, liquidity, rr_long
        )
        short_score = self._short_score(
            auction, structure, orderflow, behaviour, liquidity, rr_short
        )

        reasons: list[str] = []
        warnings: list[str] = []
        alerts = self._generate_alerts(behaviour, rr_long, rr_short, liquidity)

        decision, confidence, plan = self._decide(
            long_score, short_score, rr_long, rr_short, reasons, warnings
        )

        self._append_reasons(
            decision, auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short, reasons
        )
        self._append_warnings(behaviour, orderflow, rr_long, rr_short, warnings)

        return TradeDecision(
            decision=decision,
            confidence=confidence,
            long_score=round(long_score, 1),
            short_score=round(short_score, 1),
            reasons=reasons,
            warnings=warnings,
            plan=plan,
            alerts=alerts,
            context={
                "auction_summary": auction.summary,
                "structure_summary": structure.summary,
                "orderflow_summary": orderflow.summary,
                "behaviour_summary": behaviour.summary,
                "liquidity_summary": liquidity.summary,
            },
        )

    def _long_score(
        self,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr: RiskRewardResult,
    ) -> float:
        score = 0.0
        if structure.bias_score >= 55:
            score += min(20, (structure.bias_score - 50) * 0.4)
        if auction.value_position == ValuePosition.ABOVE_VALUE:
            score += 12
        if auction.vwap_position == VwapPosition.ABOVE_VWAP:
            score += 10
        if orderflow.control_state in (ControlState.STRONG_BUYERS, ControlState.WEAK_BUYERS):
            score += 15 if orderflow.control_state == ControlState.STRONG_BUYERS else 8
        if behaviour.behaviour in self.INITIATIVE_LONG:
            score += 15
        if behaviour.behaviour not in self.ABSORPTION_STATES:
            score += 10
        if liquidity.nearest_upside and liquidity.nearest_upside.distance_ticks <= 40:
            score += 8
        if rr.valid and rr.direction == "long":
            score += 15
        return min(100, score)

    def _short_score(
        self,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr: RiskRewardResult,
    ) -> float:
        score = 0.0
        if structure.bias_score <= 45:
            score += min(20, (50 - structure.bias_score) * 0.4)
        if auction.value_position == ValuePosition.BELOW_VALUE:
            score += 12
        if auction.vwap_position == VwapPosition.BELOW_VWAP:
            score += 10
        if orderflow.control_state in (ControlState.STRONG_SELLERS, ControlState.WEAK_SELLERS):
            score += 15 if orderflow.control_state == ControlState.STRONG_SELLERS else 8
        if behaviour.behaviour in self.INITIATIVE_SHORT:
            score += 15
        if behaviour.behaviour not in self.ABSORPTION_STATES:
            score += 10
        if liquidity.nearest_downside and liquidity.nearest_downside.distance_ticks <= 40:
            score += 8
        if rr.valid and rr.direction == "short":
            score += 15
        return min(100, score)

    def _decide(
        self,
        long_score: float,
        short_score: float,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        reasons: list[str],
        warnings: list[str],
    ) -> tuple[Decision, float, TradePlan]:
        if (
            long_score >= self.SCORE_THRESHOLD
            and long_score >= short_score + self.SCORE_MARGIN
            and rr_long.valid
        ):
            reasons.append(f"Long score {long_score:.0f} exceeds short by {long_score - short_score:.0f}")
            return Decision.LONG, long_score, rr_long.plan

        if (
            short_score >= self.SCORE_THRESHOLD
            and short_score >= long_score + self.SCORE_MARGIN
            and rr_short.valid
        ):
            reasons.append(f"Short score {short_score:.0f} exceeds long by {short_score - long_score:.0f}")
            return Decision.SHORT, short_score, rr_short.plan

        if long_score >= self.SCORE_THRESHOLD and not rr_long.valid:
            warnings.append("Long setup blocked: RR below 2:1")
        if short_score >= self.SCORE_THRESHOLD and not rr_short.valid:
            warnings.append("Short setup blocked: RR below 2:1")

        reasons.append("Insufficient edge — WAIT is valid")
        return Decision.WAIT, max(long_score, short_score, 30), TradePlan()

    def _generate_alerts(
        self,
        behaviour: BehaviourResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        liquidity: LiquidityResult,
    ) -> list[Alert]:
        alerts: list[Alert] = []

        if behaviour.behaviour in self.ABSORPTION_STATES:
            alerts.append(
                Alert(
                    alert_type=AlertType.ABSORPTION,
                    message=behaviour.behaviour.value,
                    severity="warning",
                )
            )
        if behaviour.behaviour in (
            BehaviourState.BUYER_EXHAUSTION,
            BehaviourState.SELLER_EXHAUSTION,
        ):
            alerts.append(
                Alert(
                    alert_type=AlertType.EXHAUSTION,
                    message=behaviour.behaviour.value,
                    severity="warning",
                )
            )
        if behaviour.acceptance == AcceptanceState.FAILED_AUCTION:
            alerts.append(
                Alert(
                    alert_type=AlertType.FAILED_AUCTION,
                    message="Failed auction detected",
                    severity="critical",
                )
            )
        if behaviour.acceptance == AcceptanceState.ACCEPTED_BREAKOUT:
            alerts.append(
                Alert(
                    alert_type=AlertType.ACCEPTED_BREAKOUT,
                    message="Accepted breakout",
                    severity="info",
                )
            )
        if behaviour.acceptance == AcceptanceState.REJECTED_BREAKOUT:
            alerts.append(
                Alert(
                    alert_type=AlertType.REJECTED_BREAKOUT,
                    message="Rejected breakout",
                    severity="warning",
                )
            )
        for side, nearest in (("upside", liquidity.nearest_upside), ("downside", liquidity.nearest_downside)):
            if nearest and nearest.distance_ticks <= 8:
                alerts.append(
                    Alert(
                        alert_type=AlertType.LIQUIDITY_APPROACH,
                        message=f"Approaching {nearest.label} ({nearest.distance_ticks}t {side})",
                        severity="info",
                    )
                )
        if rr_long.valid or rr_short.valid:
            alerts.append(
                Alert(
                    alert_type=AlertType.HIGH_QUALITY_SETUP,
                    message="Setup meets minimum RR threshold",
                    severity="info",
                )
            )
        if not rr_long.valid and not rr_short.valid:
            alerts.append(
                Alert(
                    alert_type=AlertType.POOR_RR,
                    message="No trade meets 2:1 minimum RR",
                    severity="warning",
                )
            )
        return alerts

    def _append_reasons(
        self,
        decision: Decision,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        reasons: list[str],
    ) -> None:
        reasons.append(f"HTF bias score: {structure.bias_score}")
        reasons.append(f"Auction: {auction.value_position.value}")
        reasons.append(f"Control: {orderflow.control_state.value}")
        reasons.append(f"Behaviour: {behaviour.behaviour.value}")
        if decision == Decision.LONG and rr_long.plan.rr_ratio:
            reasons.append(f"RR: {rr_long.plan.rr_ratio}:1")
        elif decision == Decision.SHORT and rr_short.plan.rr_ratio:
            reasons.append(f"RR: {rr_short.plan.rr_ratio}:1")

    def _append_warnings(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        warnings: list[str],
    ) -> None:
        if behaviour.behaviour in self.ABSORPTION_STATES:
            warnings.append(f"Active {behaviour.behaviour.value} — aggression not working")
        if orderflow.control_state == ControlState.NEUTRAL:
            warnings.append("Order flow control is neutral")
        if behaviour.acceptance == AcceptanceState.REJECTED_BREAKOUT:
            warnings.append("Recent breakout rejection")

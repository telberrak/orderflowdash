from __future__ import annotations

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
    ControlState,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.trade_decision import Alert, AlertType, Decision, TradeDecision, TradePlan
from orderflowdash.engines.trade_scoring import MIN_RR, compute_trade_scores, _rr_ok


class DecisionEngine:
    """Section 7 — Final Decision: LONG / SHORT / WAIT with scoring model."""

    SCORE_THRESHOLD = 75
    SCORE_MARGIN = 20
    MIN_RR = MIN_RR

    ABSORPTION_STATES = {
        BehaviourState.BUYER_ABSORPTION,
        BehaviourState.SELLER_ABSORPTION,
    }

    INITIATIVE_LONG = {BehaviourState.INITIATIVE_BUYING, BehaviourState.RESPONSIVE_BUYING}
    INITIATIVE_SHORT = {BehaviourState.INITIATIVE_SELLING, BehaviourState.RESPONSIVE_SELLING}

    LONG_CONFLICT_BEHAVIOUR = INITIATIVE_SHORT | {
        BehaviourState.SELLER_ABSORPTION,
        BehaviourState.SELLER_EXHAUSTION,
    }
    SHORT_CONFLICT_BEHAVIOUR = INITIATIVE_LONG | {
        BehaviourState.BUYER_ABSORPTION,
        BehaviourState.BUYER_EXHAUSTION,
    }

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
        long_major = self._major_long_blockers(behaviour, orderflow, liquidity)
        short_major = self._major_short_blockers(behaviour, orderflow, liquidity)

        scores = compute_trade_scores(
            auction,
            structure,
            orderflow,
            behaviour,
            liquidity,
            rr_long,
            rr_short,
            long_blockers=long_major,
            short_blockers=short_major,
        )
        long_score = scores.long_score
        short_score = scores.short_score
        wait = scores.wait_score

        decision, confidence, plan = self._decide(
            long_score,
            short_score,
            wait,
            rr_long,
            rr_short,
            long_major,
            short_major,
        )

        reasons = self._build_reasons(
            decision,
            long_score,
            short_score,
            wait,
            auction,
            structure,
            orderflow,
            behaviour,
            rr_long,
            rr_short,
            long_major,
            short_major,
        )
        warnings = self._build_warnings(decision, orderflow, behaviour)
        alerts = self._generate_alerts(behaviour, rr_long, rr_short, liquidity)

        return TradeDecision(
            decision=decision,
            confidence=round(confidence, 1),
            long_score=long_score,
            short_score=short_score,
            wait_score=wait,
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

    def _rr_ok(self, rr: RiskRewardResult) -> bool:
        return _rr_ok(rr)

    def _major_long_blockers(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        liquidity: LiquidityResult,
    ) -> list[str]:
        blockers: list[str] = []
        if behaviour.behaviour in self.LONG_CONFLICT_BEHAVIOUR:
            blockers.append("Behaviour conflicts with long direction")
        if behaviour.acceptance in (
            AcceptanceState.REJECTED_BREAKOUT,
            AcceptanceState.FAILED_AUCTION,
        ):
            blockers.append("Behaviour conflicts with long direction")
        if orderflow.control_state in (
            ControlState.STRONG_SELLERS,
            ControlState.WEAK_SELLERS,
        ):
            blockers.append("Order flow favours sellers")
        nearest = liquidity.nearest_upside
        if nearest and nearest.distance_ticks <= 8:
            blockers.append(
                f"Price is at key resistance ({nearest.label})"
            )
        return blockers

    def _major_short_blockers(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        liquidity: LiquidityResult,
    ) -> list[str]:
        blockers: list[str] = []
        if behaviour.behaviour in self.SHORT_CONFLICT_BEHAVIOUR:
            blockers.append("Behaviour conflicts with short direction")
        if behaviour.acceptance in (
            AcceptanceState.REJECTED_BREAKOUT,
            AcceptanceState.FAILED_AUCTION,
        ):
            blockers.append("Behaviour conflicts with short direction")
        if orderflow.control_state in (
            ControlState.STRONG_BUYERS,
            ControlState.WEAK_BUYERS,
        ):
            blockers.append("Order flow favours buyers")
        nearest = liquidity.nearest_downside
        if nearest and nearest.distance_ticks <= 8:
            blockers.append(
                f"Price is at key support ({nearest.label})"
            )
        return blockers

    def _decide(
        self,
        long_score: float,
        short_score: float,
        wait: float,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        long_major: list[str],
        short_major: list[str],
    ) -> tuple[Decision, float, TradePlan]:
        long_ok = (
            long_score >= self.SCORE_THRESHOLD
            and long_score >= short_score + self.SCORE_MARGIN
            and self._rr_ok(rr_long)
            and not long_major
        )
        short_ok = (
            short_score >= self.SCORE_THRESHOLD
            and short_score >= long_score + self.SCORE_MARGIN
            and self._rr_ok(rr_short)
            and not short_major
        )

        if long_ok:
            return Decision.LONG, long_score, rr_long.plan
        if short_ok:
            return Decision.SHORT, short_score, rr_short.plan

        return Decision.WAIT, max(wait, long_score, short_score), TradePlan()

    def _build_reasons(
        self,
        decision: Decision,
        long_score: float,
        short_score: float,
        wait: float,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        long_major: list[str],
        short_major: list[str],
    ) -> list[str]:
        if decision == Decision.LONG:
            return self._long_reasons(
                long_score,
                short_score,
                auction,
                structure,
                orderflow,
                behaviour,
                rr_long,
            )
        if decision == Decision.SHORT:
            return self._short_reasons(
                short_score,
                long_score,
                auction,
                structure,
                orderflow,
                behaviour,
                rr_short,
            )
        return self._wait_reasons(
            long_score,
            short_score,
            wait,
            rr_long,
            rr_short,
            long_major,
            short_major,
        )

    def _long_reasons(
        self,
        long_score: float,
        short_score: float,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        rr_long: RiskRewardResult,
    ) -> list[str]:
        reasons = [
            f"Long score {long_score:.0f} exceeds short by {long_score - short_score:.0f}",
            f"HTF bias score: {structure.bias_score}",
            f"Auction: {auction.value_position.value}",
            f"Control: {orderflow.control_state.value}",
            f"Behaviour: {behaviour.behaviour.value}",
        ]
        if rr_long.plan.rr_ratio is not None:
            reasons.append(f"RR: {rr_long.plan.rr_ratio}:1")
        return reasons

    def _short_reasons(
        self,
        short_score: float,
        long_score: float,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        rr_short: RiskRewardResult,
    ) -> list[str]:
        reasons = [
            f"Short score {short_score:.0f} exceeds long by {short_score - long_score:.0f}",
            f"HTF bias score: {structure.bias_score}",
            f"Auction: {auction.value_position.value}",
            f"Control: {orderflow.control_state.value}",
            f"Behaviour: {behaviour.behaviour.value}",
        ]
        if rr_short.plan.rr_ratio is not None:
            reasons.append(f"RR: {rr_short.plan.rr_ratio}:1")
        return reasons

    def _wait_reasons(
        self,
        long_score: float,
        short_score: float,
        wait: float,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        long_major: list[str],
        short_major: list[str],
    ) -> list[str]:
        reasons: list[str] = []
        seen: set[str] = set()

        def add(text: str) -> None:
            if text not in seen:
                seen.add(text)
                reasons.append(text)

        if long_score < self.SCORE_THRESHOLD:
            add("Long score below threshold")
        if short_score < self.SCORE_THRESHOLD:
            add("Short score below threshold")
        if long_score < short_score + self.SCORE_MARGIN:
            add("Insufficient long edge vs short score")
        if short_score < long_score + self.SCORE_MARGIN:
            add("Insufficient short edge vs long score")

        long_rr_ok = self._rr_ok(rr_long)
        short_rr_ok = self._rr_ok(rr_short)
        if not long_rr_ok and not short_rr_ok:
            add("Risk/reward not good enough")
        elif not long_rr_ok:
            add("Risk/reward not good enough for long")
        elif not short_rr_ok:
            add("Risk/reward not good enough for short")

        for blocker in long_major + short_major:
            add(blocker)

        if not reasons:
            add(f"No directional edge (wait score {wait:.0f})")

        return reasons

    def _build_warnings(
        self,
        decision: Decision,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
    ) -> list[str]:
        if decision == Decision.WAIT:
            return []

        warnings: list[str] = []
        if orderflow.control_state == ControlState.NEUTRAL:
            warnings.append("Order flow control is neutral")
        if decision == Decision.LONG and behaviour.behaviour in self.ABSORPTION_STATES:
            warnings.append(f"Active {behaviour.behaviour.value} — monitor closely")
        if decision == Decision.SHORT and behaviour.behaviour in self.ABSORPTION_STATES:
            warnings.append(f"Active {behaviour.behaviour.value} — monitor closely")
        return warnings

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

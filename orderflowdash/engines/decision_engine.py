from __future__ import annotations

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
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
from orderflowdash.engines.conflict_engine import ConflictEngine, ConflictResult
from orderflowdash.engines.edge_bands import (
    ACTIVE_SCORE,
    OPPOSITE_MAX,
    SETUP_SCORE,
    TRADEABLE_SCORE,
    edge_band,
    is_tradeable_band,
    readiness_label,
)
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.reversal_continuation_engine import ReversalContinuationResult
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.engines.trade_scoring import MIN_RR, compute_trade_scores, _rr_ok
from orderflowdash.models.trade_decision import (
    Alert,
    AlertType,
    ChecklistItem,
    Decision,
    MarketBias,
    TradeDecision,
    TradePlan,
    TradeReadiness,
    TradeState,
)


class DecisionEngine:
    """Market bias + trade state + readiness (professional discretionary model)."""

    conflict_engine = ConflictEngine()

    INITIATIVE_LONG = {BehaviourState.INITIATIVE_BUYING, BehaviourState.RESPONSIVE_BUYING}
    INITIATIVE_SHORT = {BehaviourState.INITIATIVE_SELLING, BehaviourState.RESPONSIVE_SELLING}

    LONG_HARD_CONFLICT = INITIATIVE_SHORT | {
        BehaviourState.SELLER_ABSORPTION,
        BehaviourState.STRONG_SELLER_ABSORPTION,
        BehaviourState.SELLER_EXHAUSTION,
    }
    SHORT_HARD_CONFLICT = INITIATIVE_LONG | {
        BehaviourState.BUYER_ABSORPTION,
        BehaviourState.STRONG_BUYER_ABSORPTION,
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
        reversal: ReversalContinuationResult | None = None,
    ) -> TradeDecision:
        long_hard, long_soft = self._long_blockers(behaviour, orderflow, liquidity)
        short_hard, short_soft = self._short_blockers(behaviour, orderflow, liquidity)
        long_all = long_hard + long_soft
        short_all = short_hard + short_soft

        conflict = self.conflict_engine.analyze(auction, structure, orderflow, behaviour)
        scores = compute_trade_scores(
            auction,
            structure,
            orderflow,
            behaviour,
            liquidity,
            rr_long,
            rr_short,
            conflict,
            reversal,
            long_blockers=long_all,
            short_blockers=short_all,
        )
        long_score = scores.long_score
        short_score = scores.short_score
        wait = scores.wait_score

        market_bias, bias_reason = self._market_bias(
            long_score, short_score, structure, behaviour, orderflow, auction, reversal
        )

        to_long = self._to_become_long(auction, orderflow, behaviour, long_score, rr_long, long_all)
        to_short = self._to_become_short(
            auction, orderflow, behaviour, short_score, rr_short, short_all
        )
        readiness = self._trade_readiness(long_score, short_score, to_long, to_short, market_bias)

        trade_state, confidence, plan, legacy = self._trade_state(
            long_score,
            short_score,
            wait,
            market_bias,
            rr_long,
            rr_short,
            long_hard,
            short_hard,
            conflict,
        )

        major_blockers = self._major_blockers_display(
            trade_state, long_score, short_score, long_all, short_all, orderflow, behaviour
        )
        rejection = self._missing_items(trade_state, to_long, to_short, major_blockers)
        reasons = self._build_reasons(
            trade_state, market_bias, bias_reason, long_score, short_score, conflict, rejection
        )

        active_triggers = self._trigger_items("long", auction, orderflow, behaviour)
        if market_bias in (MarketBias.BEARISH, MarketBias.STRONG_BEARISH):
            active_triggers = self._trigger_items("short", auction, orderflow, behaviour)

        return TradeDecision(
            decision=legacy,
            trade_state=trade_state,
            confidence=round(confidence, 1),
            long_score=long_score,
            short_score=short_score,
            wait_score=wait,
            market_bias=market_bias,
            market_bias_reason=bias_reason,
            long_edge_band=edge_band(long_score),
            short_edge_band=edge_band(short_score),
            conflict_level=conflict.level,
            conflict_reasons=list(conflict.reasons),
            major_blockers=major_blockers,
            context_items=self._context_items(auction, structure, behaviour),
            trigger_items=active_triggers,
            to_become_long=to_long,
            to_become_short=to_short,
            trade_readiness=readiness,
            rejection_detail=rejection,
            reasons=reasons,
            warnings=self._build_warnings(trade_state, orderflow, behaviour),
            plan=plan,
            alerts=self._generate_alerts(behaviour, rr_long, rr_short, liquidity),
            context={
                "auction_summary": auction.summary,
                "structure_summary": structure.summary,
                "orderflow_summary": orderflow.summary,
                "behaviour_summary": behaviour.summary,
                "liquidity_summary": liquidity.summary,
            },
        )

    def _market_bias(
        self,
        long_score: float,
        short_score: float,
        structure: MarketStructureResult,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        auction: AuctionMapResult,
        reversal: ReversalContinuationResult | None,
    ) -> tuple[MarketBias, str]:
        bull = 0
        bear = 0

        gap = long_score - short_score
        if gap >= 25:
            bull += 2
        elif gap >= 12:
            bull += 1
        elif gap <= -25:
            bear += 2
        elif gap <= -12:
            bear += 1

        if behaviour.behaviour in self.INITIATIVE_LONG:
            bull += 1
        if behaviour.behaviour in self.INITIATIVE_SHORT:
            bear += 1
        if behaviour.behaviour in SELLER_ABSORPTION_STATES:
            bear += 1
        if behaviour.behaviour in BUYER_ABSORPTION_STATES:
            bull += 1

        if orderflow.control_state in (ControlState.STRONG_BUYERS, ControlState.WEAK_BUYERS):
            bull += 1
        if orderflow.control_state in (ControlState.STRONG_SELLERS, ControlState.WEAK_SELLERS):
            bear += 1

        if behaviour.acceptance == AcceptanceState.ACCEPTED_BREAKOUT:
            if auction.vwap_position == VwapPosition.ABOVE_VWAP:
                bull += 1
            elif auction.vwap_position == VwapPosition.BELOW_VWAP:
                bear += 1
        if behaviour.acceptance in (
            AcceptanceState.REJECTED_BREAKOUT,
            AcceptanceState.FAILED_AUCTION,
        ):
            bear += 1

        bull_htf = sum(
            1 for r in structure.timeframe_biases if r.data_available and r.bias == Bias.BULLISH
        )
        bear_htf = sum(
            1 for r in structure.timeframe_biases if r.data_available and r.bias == Bias.BEARISH
        )
        if bull_htf >= 3:
            bull += 1
        if bear_htf >= 3:
            bear += 1

        if reversal and reversal.primary_key != "none":
            if reversal.primary_key in ("bull_cont", "bull_rev"):
                bull += 1
            if reversal.primary_key in ("bear_cont", "bear_rev"):
                bear += 1

        net = bull - bear
        if net >= 3:
            return MarketBias.STRONG_BULLISH, "Aligned bullish flow, behaviour, and structure"
        if net >= 1:
            return MarketBias.BULLISH, "Bullish lean from live flow and scores"
        if net <= -3:
            return MarketBias.STRONG_BEARISH, "Aligned bearish flow, behaviour, and structure"
        if net <= -1:
            return MarketBias.BEARISH, "Bearish lean from live flow and scores"
        return MarketBias.NEUTRAL, "No clear directional agreement"

    def _trade_state(
        self,
        long_score: float,
        short_score: float,
        wait: float,
        market_bias: MarketBias,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        long_hard: list[str],
        short_hard: list[str],
        conflict: ConflictResult,
    ) -> tuple[TradeState, float, TradePlan, Decision]:
        if (
            long_score >= ACTIVE_SCORE
            and long_score >= short_score + 15
            and _rr_ok(rr_long)
            and not long_hard
        ):
            conf = long_score - conflict.penalty
            return TradeState.LONG_ACTIVE, max(conf, 0.0), rr_long.plan, Decision.LONG

        if (
            short_score >= ACTIVE_SCORE
            and short_score >= long_score + 15
            and _rr_ok(rr_short)
            and not short_hard
        ):
            conf = short_score - conflict.penalty
            return TradeState.SHORT_ACTIVE, max(conf, 0.0), rr_short.plan, Decision.SHORT

        if long_score >= SETUP_SCORE and short_score <= OPPOSITE_MAX and not long_hard:
            conf = max(long_score, wait) - conflict.penalty * 0.5
            return (
                TradeState.LONG_SETUP_FORMING,
                max(conf, 0.0),
                TradePlan(),
                Decision.WAIT,
            )

        if short_score >= SETUP_SCORE and long_score <= OPPOSITE_MAX and not short_hard:
            conf = max(short_score, wait) - conflict.penalty * 0.5
            return (
                TradeState.SHORT_SETUP_FORMING,
                max(conf, 0.0),
                TradePlan(),
                Decision.WAIT,
            )

        if market_bias in (MarketBias.BULLISH, MarketBias.STRONG_BULLISH):
            conf = max(long_score, wait) - conflict.penalty * 0.5
            return (
                TradeState.WAIT_FOR_LONG_CONFIRMATION,
                max(conf, 0.0),
                TradePlan(),
                Decision.WAIT,
            )

        if market_bias in (MarketBias.BEARISH, MarketBias.STRONG_BEARISH):
            conf = max(short_score, wait) - conflict.penalty * 0.5
            return (
                TradeState.WAIT_FOR_SHORT_CONFIRMATION,
                max(conf, 0.0),
                TradePlan(),
                Decision.WAIT,
            )

        conf = max(wait, long_score, short_score) * 0.5
        return TradeState.NEUTRAL, conf, TradePlan(), Decision.WAIT

    def _delta_expanding(self, orderflow: OrderFlowMetrics, *, bullish: bool) -> bool:
        if bullish:
            return orderflow.delta > 0 and orderflow.delta_trend == "RISING"
        return orderflow.delta < 0 and orderflow.delta_trend == "FALLING"

    def _to_become_long(
        self,
        auction: AuctionMapResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        long_score: float,
        rr_long: RiskRewardResult,
        blockers: list[str],
    ) -> list[ChecklistItem]:
        return [
            ChecklistItem("Hold above VWAP", auction.vwap_position == VwapPosition.ABOVE_VWAP),
            ChecklistItem(
                "Positive delta expansion",
                self._delta_expanding(orderflow, bullish=True),
            ),
            ChecklistItem(
                f"Long score > {TRADEABLE_SCORE:.0f}",
                is_tradeable_band(long_score),
            ),
            ChecklistItem(
                "Initiative or responsive buying",
                behaviour.behaviour in self.INITIATIVE_LONG,
            ),
            ChecklistItem(
                "Acceptance above VWAP / value",
                behaviour.acceptance == AcceptanceState.ACCEPTED_BREAKOUT
                or auction.vwap_position == VwapPosition.ABOVE_VWAP,
            ),
            ChecklistItem(f"RR ≥ {MIN_RR:.0f}:1", _rr_ok(rr_long)),
            ChecklistItem("No major long blockers", not blockers),
        ]

    def _to_become_short(
        self,
        auction: AuctionMapResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        short_score: float,
        rr_short: RiskRewardResult,
        blockers: list[str],
    ) -> list[ChecklistItem]:
        return [
            ChecklistItem(
                "Acceptance below session low / value",
                auction.value_position == ValuePosition.BELOW_VALUE
                or behaviour.acceptance == AcceptanceState.ACCEPTED_BREAKOUT,
            ),
            ChecklistItem("Initiative selling", behaviour.behaviour in self.INITIATIVE_SHORT),
            ChecklistItem(
                "Negative delta expansion",
                self._delta_expanding(orderflow, bullish=False),
            ),
            ChecklistItem(
                f"Short score > {TRADEABLE_SCORE:.0f}",
                is_tradeable_band(short_score),
            ),
            ChecklistItem(f"RR ≥ {MIN_RR:.0f}:1", _rr_ok(rr_short)),
            ChecklistItem("No major short blockers", not blockers),
        ]

    def _trade_readiness(
        self,
        long_score: float,
        short_score: float,
        to_long: list[ChecklistItem],
        to_short: list[ChecklistItem],
        market_bias: MarketBias,
    ) -> TradeReadiness:
        if market_bias in (MarketBias.BULLISH, MarketBias.STRONG_BULLISH) or long_score > short_score:
            items, direction = to_long, "long"
        elif market_bias in (MarketBias.BEARISH, MarketBias.STRONG_BEARISH):
            items, direction = to_short, "short"
        else:
            items = to_long if long_score >= short_score else to_short
            direction = "long" if long_score >= short_score else "short"

        met = sum(1 for i in items if i.met)
        total = max(len(items), 1)
        score = round(met / total * 100.0, 1)
        return TradeReadiness(
            score=score,
            direction=direction,
            label=readiness_label(score),
            missing=[i for i in items if not i.met],
        )

    def _major_long_blockers(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        liquidity: LiquidityResult,
    ) -> list[str]:
        hard, soft = self._long_blockers(behaviour, orderflow, liquidity)
        return hard + soft

    def _major_short_blockers(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        liquidity: LiquidityResult,
    ) -> list[str]:
        hard, soft = self._short_blockers(behaviour, orderflow, liquidity)
        return hard + soft

    def _long_blockers(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        liquidity: LiquidityResult,
    ) -> tuple[list[str], list[str]]:
        hard: list[str] = []
        soft: list[str] = []
        if behaviour.behaviour in self.LONG_HARD_CONFLICT:
            hard.append(f"Behaviour: {behaviour.behaviour.value}")
        if behaviour.acceptance in (
            AcceptanceState.REJECTED_BREAKOUT,
            AcceptanceState.FAILED_AUCTION,
        ):
            hard.append(f"Acceptance: {behaviour.acceptance.value}")
        if orderflow.control_state in (
            ControlState.STRONG_SELLERS,
            ControlState.WEAK_SELLERS,
        ) and behaviour.behaviour not in BUYER_ABSORPTION_STATES:
            hard.append("Order flow favours sellers")
        nearest = liquidity.nearest_upside
        if nearest and nearest.distance_ticks <= 8:
            soft.append(f"Price at {nearest.label}")
        if not self._delta_expanding(orderflow, bullish=True) and orderflow.delta <= 0:
            soft.append("No positive delta expansion")
        return hard, soft

    def _short_blockers(
        self,
        behaviour: BehaviourResult,
        orderflow: OrderFlowMetrics,
        liquidity: LiquidityResult,
    ) -> tuple[list[str], list[str]]:
        hard: list[str] = []
        soft: list[str] = []
        if behaviour.behaviour in self.SHORT_HARD_CONFLICT:
            hard.append(f"Behaviour: {behaviour.behaviour.value}")
        if behaviour.acceptance in (
            AcceptanceState.REJECTED_BREAKOUT,
            AcceptanceState.FAILED_AUCTION,
        ):
            hard.append(f"Acceptance: {behaviour.acceptance.value}")
        if orderflow.control_state in (
            ControlState.STRONG_BUYERS,
            ControlState.WEAK_BUYERS,
        ) and behaviour.behaviour not in SELLER_ABSORPTION_STATES:
            hard.append("Order flow favours buyers")
        nearest = liquidity.nearest_downside
        if nearest and nearest.distance_ticks <= 8:
            soft.append(f"Price at {nearest.label}")
        if not self._delta_expanding(orderflow, bullish=False) and orderflow.delta >= 0:
            soft.append("No negative delta expansion")
        return hard, soft

    def _major_blockers_display(
        self,
        trade_state: TradeState,
        long_score: float,
        short_score: float,
        long_blockers: list[str],
        short_blockers: list[str],
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
    ) -> list[str]:
        items: list[str] = []
        if trade_state in (
            TradeState.LONG_SETUP_FORMING,
            TradeState.WAIT_FOR_LONG_CONFIRMATION,
            TradeState.LONG_ACTIVE,
        ):
            if long_score < TRADEABLE_SCORE:
                items.append("Long score below tradeable threshold")
            if not self._delta_expanding(orderflow, bullish=True):
                items.append("No positive delta expansion")
            items.extend(long_blockers)
        elif trade_state in (
            TradeState.SHORT_SETUP_FORMING,
            TradeState.WAIT_FOR_SHORT_CONFIRMATION,
            TradeState.SHORT_ACTIVE,
        ):
            if short_score < TRADEABLE_SCORE:
                items.append("Short score below tradeable threshold")
            if not self._delta_expanding(orderflow, bullish=False):
                items.append("No negative delta expansion")
            items.extend(short_blockers)
        elif long_blockers or short_blockers:
            items.extend(long_blockers[:2])
            items.extend(short_blockers[:2])
        if behaviour.acceptance == AcceptanceState.FAILED_AUCTION:
            items.append("Failed auction")
        return list(dict.fromkeys(items))[:6]

    def _missing_items(
        self,
        trade_state: TradeState,
        to_long: list[ChecklistItem],
        to_short: list[ChecklistItem],
        major_blockers: list[str],
    ) -> list[str]:
        if trade_state in (
            TradeState.LONG_SETUP_FORMING,
            TradeState.WAIT_FOR_LONG_CONFIRMATION,
        ):
            return [f"Missing: {i.label}" for i in to_long if not i.met][:5]
        if trade_state in (
            TradeState.SHORT_SETUP_FORMING,
            TradeState.WAIT_FOR_SHORT_CONFIRMATION,
        ):
            return [f"Missing: {i.label}" for i in to_short if not i.met][:5]
        if major_blockers:
            return [f"Blocker: {b}" for b in major_blockers[:4]]
        return []

    def _context_items(
        self,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        behaviour: BehaviourResult,
    ) -> list[str]:
        items: list[str] = []
        for row in structure.timeframe_biases:
            if row.data_available:
                items.append(f"{row.timeframe} {row.bias.value}")
        if auction.value_position:
            items.append(f"Value: {auction.value_position.value}")
        if auction.vwap_position:
            items.append(f"VWAP: {auction.vwap_position.value}")
        return items[:6]

    def _trigger_items(
        self,
        side: str,
        auction: AuctionMapResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
    ) -> list[str]:
        triggers: list[str] = []
        if side == "long":
            if behaviour.behaviour in self.INITIATIVE_LONG:
                triggers.append("Initiative buying")
            if orderflow.delta > 0:
                triggers.append("Positive delta")
            if auction.vwap_position == VwapPosition.ABOVE_VWAP:
                triggers.append("Above VWAP")
        else:
            if behaviour.behaviour in self.INITIATIVE_SHORT:
                triggers.append("Initiative selling")
            if orderflow.delta < 0:
                triggers.append("Negative delta")
            if auction.vwap_position == VwapPosition.BELOW_VWAP:
                triggers.append("Below VWAP")
        return triggers

    def _build_reasons(
        self,
        trade_state: TradeState,
        market_bias: MarketBias,
        bias_reason: str,
        long_score: float,
        short_score: float,
        conflict: ConflictResult,
        rejection: list[str],
    ) -> list[str]:
        reasons = [
            f"{market_bias.value} — {bias_reason}",
            f"Trade state: {trade_state.value}",
            f"Long {long_score:.0f} / Short {short_score:.0f}",
        ]
        if conflict.reasons:
            reasons.append(f"Conflict {conflict.level}: {conflict.reasons[0]}")
        reasons.extend(rejection[:3])
        return reasons[:8]

    def _build_warnings(
        self,
        trade_state: TradeState,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
    ) -> list[str]:
        if trade_state not in (TradeState.LONG_ACTIVE, TradeState.SHORT_ACTIVE):
            return []
        warnings: list[str] = []
        if orderflow.control_state == ControlState.NEUTRAL:
            warnings.append("Order flow control is neutral")
        if behaviour.absorption_confidence == "High":
            warnings.append(f"High-confidence {behaviour.absorption}")
        return warnings

    def _generate_alerts(
        self,
        behaviour: BehaviourResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        liquidity: LiquidityResult,
    ) -> list[Alert]:
        del liquidity
        alerts: list[Alert] = []
        if behaviour.behaviour in BUYER_ABSORPTION_STATES | SELLER_ABSORPTION_STATES:
            msg = behaviour.behaviour.value
            if behaviour.absorption_strength > 0:
                msg += f" ({behaviour.absorption_strength:.0f}/100)"
            alerts.append(Alert(alert_type=AlertType.ABSORPTION, message=msg, severity="warning"))
        if not _rr_ok(rr_long) and not _rr_ok(rr_short):
            alerts.append(
                Alert(
                    alert_type=AlertType.POOR_RR,
                    message="No trade meets 2:1 minimum RR",
                    severity="warning",
                )
            )
        return alerts

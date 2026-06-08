"""Reversal & Continuation probability engine (OFD Prob Engine v2.0)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from orderflowdash.data.market_state import (
    AcceptanceState,
    Bar,
    BehaviourState,
    ControlState,
    DayType,
    MarketSnapshot,
    ValuePosition,
    VwapPosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    SELLER_ABSORPTION_STATES,
    BehaviourResult,
)
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.instrument_metadata import InstrumentMetadata

TF_ORDER = ("1m", "5m", "15m", "1H", "4H")
CONSENSUS_TFS = ("1m", "5m", "15m", "1H")

BIAS_LABELS = {
    "bear_rev": "BEAR REV",
    "bull_rev": "BULL REV",
    "bear_cont": "BEAR CONT",
    "bull_cont": "BULL CONT",
}

PRIMARY_LABELS = {
    "bear_rev": "BEARISH REVERSAL",
    "bull_rev": "BULLISH REVERSAL",
    "bear_cont": "BEARISH CONTINUATION",
    "bull_cont": "BULLISH CONTINUATION",
}

INITIATIVE_BUY = {BehaviourState.INITIATIVE_BUYING, BehaviourState.RESPONSIVE_BUYING}
INITIATIVE_SELL = {BehaviourState.INITIATIVE_SELLING, BehaviourState.RESPONSIVE_SELLING}


@dataclass
class ReasonContribution:
    text: str
    weight: float
    bucket: str


@dataclass
class SignalState:
    label: str
    active: bool
    interpretation: str
    tone: str  # bull | bear | neutral


@dataclass
class TimeframeProbability:
    timeframe: str
    bear_rev: int
    bull_rev: int
    bear_cont: int
    bull_cont: int
    bias_key: str
    selected: bool = False


@dataclass
class ReversalContinuationResult:
    bearish_reversal: int
    bullish_reversal: int
    bearish_continuation: int
    bullish_continuation: int
    primary_bias: str
    primary_key: str
    confidence_label: str
    confidence_pct: int
    stretch_score: int
    confirmation_score: int
    distance_from_pdc_pct: float
    distance_from_vwap_sd: float
    expected_move_utilization: float
    pdc_badge: str
    vwap_badge: str
    em_badge: str
    reasons: list[str] = field(default_factory=list)
    explanation: str = ""
    signals: list[SignalState] = field(default_factory=list)
    timeframe_results: list[TimeframeProbability] = field(default_factory=list)
    consensus_bias: str = ""
    consensus_pct: int = 0
    selected_timeframe: str = "5m"


class ReversalContinuationEngine:
    """Estimate reversal vs continuation probabilities from full market context."""

    def analyze(
        self,
        snapshot: MarketSnapshot,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        meta: InstrumentMetadata,
    ) -> ReversalContinuationResult:
        metrics = self._build_metrics(
            snapshot, auction, structure, orderflow, behaviour, liquidity, rr_long, rr_short, meta
        )
        raw, reason_log = self._raw_scores(metrics)
        probs = self._normalize(raw)

        primary_key = max(probs, key=probs.get)  # type: ignore[arg-type]
        top_pct = probs[primary_key]
        if top_pct < 50:
            primary_key = "none"
            primary_bias = "NO STATISTICAL EDGE"
        else:
            primary_bias = PRIMARY_LABELS[primary_key]
        stretch = self._stretch_score(metrics)
        confirmation = self._confirmation_score(metrics)

        tf_results = self._timeframe_table(
            snapshot,
            auction,
            structure,
            orderflow,
            behaviour,
            liquidity,
            rr_long,
            rr_short,
            meta,
            metrics,
            snapshot.timeframe,
        )
        consensus = self._consensus(tf_results)

        reasons = self._top_reasons(reason_log, primary_key if primary_key != "none" else max(probs, key=probs.get))  # type: ignore[arg-type]
        signals = self._signals(metrics)
        explanation = (
            "No outcome reaches 50% probability — treat as ambiguous, not directional."
            if primary_key == "none"
            else self._explanation(metrics, primary_key)
        )

        return ReversalContinuationResult(
            bearish_reversal=probs["bear_rev"],
            bullish_reversal=probs["bull_rev"],
            bearish_continuation=probs["bear_cont"],
            bullish_continuation=probs["bull_cont"],
            primary_bias=primary_bias,
            primary_key=primary_key,
            confidence_label=(
                "N/A" if primary_key == "none" else self._confidence_label(top_pct)
            ),
            confidence_pct=top_pct,
            stretch_score=stretch,
            confirmation_score=confirmation,
            distance_from_pdc_pct=metrics["pdc_pct"],
            distance_from_vwap_sd=metrics["vwap_sd"],
            expected_move_utilization=metrics["em_util"],
            pdc_badge=metrics["pdc_badge"],
            vwap_badge=metrics["vwap_badge"],
            em_badge=metrics["em_badge"],
            reasons=reasons,
            explanation=explanation,
            signals=signals,
            timeframe_results=tf_results,
            consensus_bias=PRIMARY_LABELS.get(consensus["key"], consensus["key"]),
            consensus_pct=consensus["pct"],
            selected_timeframe=snapshot.timeframe,
        )

    def _build_metrics(
        self,
        snapshot: MarketSnapshot,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        meta: InstrumentMetadata,
    ) -> dict:
        price = snapshot.current_price
        pdc = snapshot.pdc or snapshot.pdh or price
        vwap = snapshot.vwap or price
        vwap_sd = self._vwap_sd(snapshot, vwap, meta)

        pdc_pct = ((price - pdc) / pdc * 100.0) if pdc else 0.0
        vwap_sd_dist = (price - vwap) / vwap_sd if vwap_sd > 0 else 0.0

        em = self._expected_move(snapshot)
        em_util = (abs(price - pdc) / em * 100.0) if em > 0 else 0.0

        pos_div, neg_div = self._delta_divergence(snapshot.bars)
        buyer_abs = behaviour.behaviour in BUYER_ABSORPTION_STATES
        seller_abs = behaviour.behaviour in SELLER_ABSORPTION_STATES
        initiative_buy = behaviour.behaviour in INITIATIVE_BUY
        initiative_sell = behaviour.behaviour in INITIATIVE_SELL

        failed_bo = behaviour.acceptance in (
            AcceptanceState.FAILED_AUCTION,
            AcceptanceState.REJECTED_BREAKOUT,
        )
        failed_bd = (
            behaviour.acceptance
            in (AcceptanceState.FAILED_AUCTION, AcceptanceState.REJECTED_BREAKOUT)
            and price < (vwap if vwap else price)
        )

        extended_above = pdc_pct >= 0.60 or vwap_sd_dist >= 1.0
        extended_below = pdc_pct <= -0.60 or vwap_sd_dist <= -1.0
        buying_effort_weak = (
            behaviour.behaviour in BUYER_ABSORPTION_STATES
            and behaviour.effort >= 0.55
            and behaviour.result_score <= 15
            and orderflow.delta > 0
        )
        selling_effort_weak = (
            behaviour.behaviour in SELLER_ABSORPTION_STATES
            and behaviour.effort >= 0.55
            and behaviour.result_score <= 15
            and orderflow.delta < 0
        )

        failed_bo_level = self._failed_breakout_level(snapshot, meta, price)
        failed_bd_level = self._failed_breakdown_level(snapshot, meta, price)

        below_vwap = auction.vwap_position == VwapPosition.BELOW_VWAP or price < vwap
        above_vwap = auction.vwap_position == VwapPosition.ABOVE_VWAP or price > vwap
        below_value = auction.value_position == ValuePosition.BELOW_VALUE
        above_value = auction.value_position == ValuePosition.ABOVE_VALUE

        htf_bull = (structure.bias_score or 50.0) >= 55
        htf_bear = (structure.bias_score or 50.0) <= 45
        trend_up = structure.day_type == DayType.TREND_UP
        trend_down = structure.day_type == DayType.TREND_DOWN

        buyers = orderflow.control_state in (
            ControlState.STRONG_BUYERS,
            ControlState.WEAK_BUYERS,
        )
        sellers = orderflow.control_state in (
            ControlState.STRONG_SELLERS,
            ControlState.WEAK_SELLERS,
        )
        strong_buyers = orderflow.control_state == ControlState.STRONG_BUYERS
        strong_sellers = orderflow.control_state == ControlState.STRONG_SELLERS

        upside_liq = (
            liquidity.nearest_upside is not None
            and liquidity.nearest_upside.distance_ticks <= 80
        )
        downside_liq = (
            liquidity.nearest_downside is not None
            and liquidity.nearest_downside.distance_ticks <= 80
        )

        reversal_setup = (
            extended_above
            or extended_below
            or buyer_abs
            or seller_abs
            or pos_div
            or neg_div
            or failed_bo
            or failed_bd
            or bool(failed_bo_level)
            or bool(failed_bd_level)
        )

        bull_cont_factors = sum(
            1
            for flag in (
                above_vwap,
                above_value,
                htf_bull,
                trend_up,
                buyers,
                initiative_buy,
                upside_liq,
                rr_long.valid,
            )
            if flag
        )
        bear_cont_factors = sum(
            1
            for flag in (
                below_vwap,
                below_value,
                htf_bear,
                trend_down,
                sellers,
                initiative_sell,
                downside_liq,
                rr_short.valid,
            )
            if flag
        )

        bull_cont_inefficient = bull_cont_factors >= 3 and (
            buying_effort_weak or buyer_abs or neg_div
        )
        bear_cont_inefficient = bear_cont_factors >= 3 and (
            selling_effort_weak or seller_abs or pos_div
        )

        return {
            "price": price,
            "pdc_pct": round(pdc_pct, 2),
            "vwap_sd": round(vwap_sd_dist, 2),
            "em_util": round(em_util, 0),
            "pdc_badge": self._pdc_badge(pdc_pct),
            "vwap_badge": self._vwap_badge(vwap_sd_dist),
            "em_badge": self._em_badge(em_util),
            "pos_div": pos_div,
            "neg_div": neg_div,
            "buyer_abs": buyer_abs,
            "seller_abs": seller_abs,
            "initiative_buy": initiative_buy,
            "initiative_sell": initiative_sell,
            "failed_bo": failed_bo,
            "failed_bd": failed_bd,
            "failed_bo_level": failed_bo_level,
            "failed_bd_level": failed_bd_level,
            "extended_above": extended_above,
            "extended_below": extended_below,
            "buying_effort_weak": buying_effort_weak,
            "selling_effort_weak": selling_effort_weak,
            "below_vwap": below_vwap,
            "above_vwap": above_vwap,
            "below_value": below_value,
            "above_value": above_value,
            "htf_bull": htf_bull,
            "htf_bear": htf_bear,
            "trend_up": trend_up,
            "trend_down": trend_down,
            "buyers": buyers,
            "sellers": sellers,
            "strong_buyers": strong_buyers,
            "strong_sellers": strong_sellers,
            "upside_liq": upside_liq,
            "downside_liq": downside_liq,
            "long_rr_valid": rr_long.valid,
            "short_rr_valid": rr_short.valid,
            "reversal_setup": reversal_setup,
            "bull_cont_factors": bull_cont_factors,
            "bear_cont_factors": bear_cont_factors,
            "bull_cont_inefficient": bull_cont_inefficient,
            "bear_cont_inefficient": bear_cont_inefficient,
            "bias_score": structure.bias_score if structure.bias_score is not None else 50.0,
            "day_type": structure.day_type,
            "control_state": orderflow.control_state,
            "behaviour": behaviour.behaviour,
        }

    def _raw_scores(self, m: dict) -> tuple[dict[str, float], list[ReasonContribution]]:
        bear_rev = bull_rev = bear_cont = bull_cont = 5.0
        reasons: list[ReasonContribution] = []

        def boost(bucket: str, amount: float, text: str) -> None:
            nonlocal bear_rev, bull_rev, bear_cont, bull_cont
            if bucket == "bear_rev":
                bear_rev += amount
            elif bucket == "bull_rev":
                bull_rev += amount
            elif bucket == "bear_cont":
                bear_cont += amount
            elif bucket == "bull_cont":
                bull_cont += amount
            reasons.append(ReasonContribution(text=text, weight=amount, bucket=bucket))

        # --- Continuation: bearish (requires aligned context) ---
        if m["below_vwap"]:
            boost("bear_cont", 8.0, "PRICE BELOW VWAP")
        if m["below_value"]:
            boost("bear_cont", 8.0, "PRICE BELOW VALUE")
        if m["htf_bear"]:
            boost("bear_cont", 10.0, f"HTF BIAS BEARISH ({m['bias_score']:.0f})")
        if m["trend_down"]:
            boost("bear_cont", 12.0, "TREND DAY DOWN")
        if m["strong_sellers"]:
            boost("bear_cont", 12.0, "STRONG SELLERS IN CONTROL")
        elif m["sellers"]:
            boost("bear_cont", 8.0, "SELLERS IN CONTROL")
        if m["initiative_sell"]:
            boost("bear_cont", 12.0, "INITIATIVE SELLING ACTIVE")
        if m["downside_liq"]:
            boost("bear_cont", 8.0, "DOWNSIDE LIQUIDITY AVAILABLE")
        if m["short_rr_valid"]:
            boost("bear_cont", 10.0, "SHORT RR VALID (≥2:1)")

        if m["bear_cont_factors"] >= 4:
            boost(
                "bear_cont",
                8.0 + (m["bear_cont_factors"] - 4) * 4.0,
                f"BEARISH ALIGNMENT ({m['bear_cont_factors']}/8 FACTORS)",
            )

        # --- Continuation: bullish ---
        if m["above_vwap"]:
            boost("bull_cont", 8.0, "PRICE ABOVE VWAP")
        if m["above_value"]:
            boost("bull_cont", 8.0, "PRICE ABOVE VALUE")
        if m["htf_bull"]:
            boost("bull_cont", 10.0, f"HTF BIAS BULLISH ({m['bias_score']:.0f})")
        if m["trend_up"]:
            boost("bull_cont", 12.0, "TREND DAY UP")
        if m["strong_buyers"]:
            boost("bull_cont", 12.0, "STRONG BUYERS IN CONTROL")
        elif m["buyers"]:
            boost("bull_cont", 8.0, "BUYERS IN CONTROL")
        if m["initiative_buy"]:
            boost("bull_cont", 12.0, "INITIATIVE BUYING ACTIVE")
        if m["upside_liq"]:
            boost("bull_cont", 8.0, "UPSIDE LIQUIDITY AVAILABLE")
        if m["long_rr_valid"]:
            boost("bull_cont", 10.0, "LONG RR VALID (≥2:1)")

        if m["bull_cont_factors"] >= 4:
            boost(
                "bull_cont",
                8.0 + (m["bull_cont_factors"] - 4) * 4.0,
                f"BULLISH ALIGNMENT ({m['bull_cont_factors']}/8 FACTORS)",
            )

        # --- Reversal: only when extension, absorption, divergence, or failed auction ---
        if m["reversal_setup"]:
            if m["extended_above"]:
                boost(
                    "bear_rev",
                    15.0,
                    f"EXTENDED ABOVE VWAP/PDC ({m['pdc_pct']:+.2f}% / {m['vwap_sd']:+.2f} SD)",
                )
            if m["buying_effort_weak"]:
                boost("bear_rev", 12.0, "HIGH BUYING EFFORT, WEAK RESULT")
            if m["seller_abs"]:
                boost("bear_rev", 18.0, "SELLER ABSORPTION")
            if m["failed_bo"] or m["failed_bo_level"]:
                label = m["failed_bo_level"] or "KEY RESISTANCE"
                boost("bear_rev", 20.0, f"FAILED BREAKOUT ABOVE {label}")
            if m["neg_div"]:
                boost("bear_rev", 14.0, "NEGATIVE DELTA DIVERGENCE")
            if m["bull_cont_inefficient"]:
                boost("bear_rev", 10.0, "BULLISH CONTINUATION INEFFICIENT")

            if m["extended_below"]:
                boost(
                    "bull_rev",
                    15.0,
                    f"EXTENDED BELOW VWAP/PDC ({m['pdc_pct']:+.2f}% / {m['vwap_sd']:+.2f} SD)",
                )
            if m["selling_effort_weak"]:
                boost("bull_rev", 12.0, "HIGH SELLING EFFORT, WEAK RESULT")
            if m["buyer_abs"]:
                boost("bull_rev", 18.0, "BUYER ABSORPTION")
            if m["failed_bd"] or m["failed_bd_level"]:
                label = m["failed_bd_level"] or "KEY SUPPORT"
                boost("bull_rev", 20.0, f"FAILED BREAKDOWN BELOW {label}")
            if m["pos_div"]:
                boost("bull_rev", 14.0, "POSITIVE DELTA DIVERGENCE")
            if m["bear_cont_inefficient"]:
                boost("bull_rev", 10.0, "BEARISH CONTINUATION INEFFICIENT")

        return (
            {
                "bear_rev": max(bear_rev, 1.0),
                "bull_rev": max(bull_rev, 1.0),
                "bear_cont": max(bear_cont, 1.0),
                "bull_cont": max(bull_cont, 1.0),
            },
            reasons,
        )

    def _top_reasons(
        self, reason_log: list[ReasonContribution], primary_key: str, limit: int = 3
    ) -> list[str]:
        if not reason_log:
            return []
        primary = [r for r in reason_log if r.bucket == primary_key]
        secondary = [r for r in reason_log if r.bucket != primary_key]
        ordered = sorted(primary, key=lambda r: r.weight, reverse=True) + sorted(
            secondary, key=lambda r: r.weight, reverse=True
        )
        seen: set[str] = set()
        out: list[str] = []
        for item in ordered:
            if item.text in seen:
                continue
            seen.add(item.text)
            out.append(item.text)
            if len(out) >= limit:
                break
        return out

    def _normalize(self, raw: dict[str, float]) -> dict[str, int]:
        total = sum(raw.values())
        if total <= 0:
            return {k: 25 for k in raw}
        probs = {k: int(round(v / total * 100)) for k, v in raw.items()}
        diff = 100 - sum(probs.values())
        if diff:
            top = max(probs, key=probs.get)  # type: ignore[arg-type]
            probs[top] += diff
        return probs

    def _stretch_score(self, m: dict) -> int:
        score = 0.0
        score += min(40, abs(m["pdc_pct"]) * 30)
        score += min(35, abs(m["vwap_sd"]) * 15)
        score += min(25, max(0, m["em_util"] - 50) * 0.5)
        return max(0, min(100, int(round(score))))

    def _confirmation_score(self, m: dict) -> int:
        score = 0
        if m["neg_div"] or m["pos_div"]:
            score += 25
        if m["buyer_abs"] or m["seller_abs"]:
            score += 25
        if m["failed_bo"] or m["failed_bd"] or m["failed_bo_level"] or m["failed_bd_level"]:
            score += 30
        if m["reversal_setup"] and (m["extended_above"] or m["extended_below"]):
            score += 20
        return min(100, score)

    def _timeframe_table(
        self,
        snapshot: MarketSnapshot,
        auction: AuctionMapResult,
        structure: MarketStructureResult,
        orderflow: OrderFlowMetrics,
        behaviour: BehaviourResult,
        liquidity: LiquidityResult,
        rr_long: RiskRewardResult,
        rr_short: RiskRewardResult,
        meta: InstrumentMetadata,
        base_metrics: dict,
        selected_tf: str,
    ) -> list[TimeframeProbability]:
        rows: list[TimeframeProbability] = []
        htf = snapshot.htf_bars or {}

        for tf in TF_ORDER:
            bars = htf.get(tf) or (snapshot.bars if tf == snapshot.timeframe else [])
            if not bars:
                bars = snapshot.bars

            tf_metrics = dict(base_metrics)
            pos, neg = self._delta_divergence(bars)
            tf_metrics["pos_div"] = pos
            tf_metrics["neg_div"] = neg
            tf_metrics["reversal_setup"] = (
                base_metrics["reversal_setup"] or pos or neg
            )

            probs = self._normalize(self._raw_scores(tf_metrics)[0])
            key = max(probs, key=probs.get)  # type: ignore[arg-type]
            rows.append(
                TimeframeProbability(
                    timeframe=tf,
                    bear_rev=probs["bear_rev"],
                    bull_rev=probs["bull_rev"],
                    bear_cont=probs["bear_cont"],
                    bull_cont=probs["bull_cont"],
                    bias_key=key,
                    selected=(tf == selected_tf),
                )
            )
        return rows

    def _consensus(self, rows: list[TimeframeProbability]) -> dict:
        subset = [r for r in rows if r.timeframe in CONSENSUS_TFS]
        if not subset:
            subset = rows[:4]
        avg = {k: 0 for k in ("bear_rev", "bull_rev", "bear_cont", "bull_cont")}
        for row in subset:
            avg["bear_rev"] += row.bear_rev
            avg["bull_rev"] += row.bull_rev
            avg["bear_cont"] += row.bear_cont
            avg["bull_cont"] += row.bull_cont
        n = len(subset)
        avg = {k: int(round(v / n)) for k, v in avg.items()}
        diff = 100 - sum(avg.values())
        if diff:
            top = max(avg, key=avg.get)  # type: ignore[arg-type]
            avg[top] += diff
        key = max(avg, key=avg.get)  # type: ignore[arg-type]
        return {"key": key, "pct": avg[key]}

    def _signals(self, m: dict) -> list[SignalState]:
        return [
            SignalState(
                "NEGATIVE DELTA DIVERGENCE",
                m["neg_div"],
                "BEARISH FOR REVERSAL",
                "bear" if m["neg_div"] else "neutral",
            ),
            SignalState(
                "BUYER ABSORPTION",
                m["buyer_abs"],
                "BEARISH FOR REVERSAL",
                "bear" if m["buyer_abs"] else "neutral",
            ),
            SignalState(
                "FAILED BREAKOUT",
                bool(m["failed_bo"] or m["failed_bo_level"]),
                "BEARISH FOR REVERSAL",
                "bear" if m["failed_bo"] or m["failed_bo_level"] else "neutral",
            ),
            SignalState(
                "SELLER ABSORPTION",
                m["seller_abs"],
                "BULLISH FOR REVERSAL",
                "bull" if m["seller_abs"] else "neutral",
            ),
            SignalState(
                "POSITIVE DELTA DIVERGENCE",
                m["pos_div"],
                "BULLISH FOR REVERSAL",
                "bull" if m["pos_div"] else "neutral",
            ),
            SignalState(
                "HTF TREND ALIGNMENT",
                m["bull_cont_factors"] >= 4 or m["bear_cont_factors"] >= 4,
                "FAVORS CONTINUATION",
                "bull" if m["bull_cont_factors"] > m["bear_cont_factors"] else "bear",
            ),
        ]

    def _explanation(self, m: dict, primary_key: str) -> str:
        parts: list[str] = []
        if m["extended_above"] or m["extended_below"]:
            direction = "above" if m["extended_above"] else "below"
            parts.append(
                f"Price is extended {direction} key references "
                f"({m['pdc_pct']:+.2f}% from PDC, {m['vwap_sd']:+.2f} SD from VWAP)."
            )
        if m["bull_cont_factors"] >= 4 and primary_key == "bull_cont":
            parts.append(
                "Trend, location, control, and behaviour align for bullish continuation."
            )
        if m["bear_cont_factors"] >= 4 and primary_key == "bear_cont":
            parts.append(
                "Trend, location, control, and behaviour align for bearish continuation."
            )
        if m["buyer_abs"] or m["seller_abs"]:
            who = "buying" if m["buyer_abs"] else "selling"
            parts.append(f"Aggressive {who} is being absorbed with limited follow-through.")
        if m["failed_bo_level"]:
            parts.append(f"Failed breakout above {m['failed_bo_level']} supports reversal risk.")
        if m["failed_bd_level"]:
            parts.append(f"Failed breakdown below {m['failed_bd_level']} supports reversal risk.")
        bias = PRIMARY_LABELS.get(primary_key, primary_key).lower()
        parts.append(f"Conditions favor a {bias}.")
        return " ".join(parts)

    def _confidence_label(self, pct: int) -> str:
        if pct > 75:
            return "EXTREME"
        if pct >= 60:
            return "HIGH"
        if pct >= 40:
            return "MEDIUM"
        return "LOW"

    def _failed_breakout_level(
        self, snapshot: MarketSnapshot, meta: InstrumentMetadata, price: float
    ) -> str | None:
        near = meta.points_from_ticks(8)
        for label, attr in (("PDH", "pdh"), ("ONH", "onh"), ("VAH", "vah")):
            level = getattr(snapshot, attr, None)
            if level is None:
                continue
            if level - near <= price <= level + meta.points_from_ticks(2):
                return label
        return None

    def _failed_breakdown_level(
        self, snapshot: MarketSnapshot, meta: InstrumentMetadata, price: float
    ) -> str | None:
        near = meta.points_from_ticks(8)
        for label, attr in (("PDL", "pdl"), ("ONL", "onl"), ("VAL", "val")):
            level = getattr(snapshot, attr, None)
            if level is None:
                continue
            if level - meta.points_from_ticks(2) <= price <= level + near:
                return label
        return None

    def _vwap_sd(self, snapshot: MarketSnapshot, vwap: float, meta: InstrumentMetadata) -> float:
        bars = snapshot.bars[-40:] if snapshot.bars else []
        if len(bars) < 3:
            return meta.points_from_ticks(4)
        variance = sum((b.close - vwap) ** 2 for b in bars) / len(bars)
        return math.sqrt(variance) if variance > 0 else meta.points_from_ticks(4)

    def _expected_move(self, snapshot: MarketSnapshot) -> float:
        if snapshot.pdh is not None and snapshot.pdl is not None:
            return max(snapshot.pdh - snapshot.pdl, 1.0)
        if snapshot.session_high is not None and snapshot.session_low is not None:
            return max(snapshot.session_high - snapshot.session_low, 1.0)
        bars = snapshot.bars
        if bars:
            return max(max(b.high for b in bars) - min(b.low for b in bars), 1.0)
        return 1.0

    def _delta_divergence(self, bars: list[Bar]) -> tuple[bool, bool]:
        if len(bars) < 4:
            return False, False
        window = bars[-4:]
        price_up = window[-1].close > window[0].close
        delta = sum(b.buy_volume - b.sell_volume for b in window)
        if delta == 0 and len(bars) >= 2:
            delta = bars[-1].close - bars[-2].close
        neg = price_up and delta < 0
        pos = not price_up and delta > 0
        return pos, neg

    def _pdc_badge(self, pct: float) -> str:
        a = abs(pct)
        if a > 1.20:
            return "EXHAUSTED"
        if a > 0.90:
            return "EXTREME"
        if a > 0.60:
            return "EXTENDED"
        if a > 0.30:
            return "MODERATE"
        return "NEUTRAL"

    def _vwap_badge(self, sd: float) -> str:
        a = abs(sd)
        if a > 2.0:
            return "EXHAUSTED"
        if a > 1.5:
            return "EXTREME"
        if a > 1.0:
            return "EXTENDED"
        if a > 0.5:
            return "MODERATE"
        return "NEUTRAL"

    def _em_badge(self, util: float) -> str:
        if util > 100:
            return "EXHAUSTED"
        if util > 80:
            return "EXTENDED"
        if util > 50:
            return "ACTIVE"
        return "NORMAL"

from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.data.market_state import AcceptanceState, BehaviourState, MarketSnapshot
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.models.instrument_metadata import InstrumentMetadata

BUYER_ABSORPTION_STATES = {
    BehaviourState.BUYER_ABSORPTION,
    BehaviourState.STRONG_BUYER_ABSORPTION,
}
SELLER_ABSORPTION_STATES = {
    BehaviourState.SELLER_ABSORPTION,
    BehaviourState.STRONG_SELLER_ABSORPTION,
}
ALL_ABSORPTION_STATES = BUYER_ABSORPTION_STATES | SELLER_ABSORPTION_STATES


@dataclass
class BehaviourResult:
    behaviour: BehaviourState
    acceptance: AcceptanceState
    effort: float  # normalized aggression 0-1
    result: float  # |result_score| / 100 for legacy magnitude
    summary: str
    initiative_score: float  # -100 to +100
    price_direction: str = "FLAT"  # UP | DOWN | FLAT
    session_direction: str = "FLAT"
    session_phase: str = "UNCLEAR"  # PULLBACK | REVERSAL | CONTINUATION | UNCLEAR
    result_score: float = 0.0  # -100..+100 directional efficiency
    result_quality: str = "Neutral"
    absorption: str = "None"
    dominant_side: str = "neutral"  # buyers | sellers | neutral
    absorption_strength: float = 0.0  # 0–100 when absorption active
    absorption_confidence: str = "None"  # None | Low | Medium | High


class AbsorptionExhaustionEngine:
    """Section 4 — Behaviour: directional effort vs result."""

    WINDOW_BARS = 5
    SESSION_BARS = 10
    DOMINANCE = 0.55
    MIN_EFFORT = 0.35
    MOVE_THRESHOLD_RATIO = 0.15

    def analyze(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        orderflow: OrderFlowMetrics | None = None,
    ) -> BehaviourResult:
        window_bars = snapshot.bars[-self.WINDOW_BARS :] if snapshot.bars else []
        session_bars = snapshot.bars[-self.SESSION_BARS :] if snapshot.bars else []

        buy_vol = orderflow.buy_volume if orderflow else snapshot.buy_volume
        sell_vol = orderflow.sell_volume if orderflow else snapshot.sell_volume
        net_delta = buy_vol - sell_vol

        dominant_side = self._dominant_side(buy_vol, sell_vol, net_delta)
        effort = round(self._measure_effort(buy_vol, sell_vol, net_delta), 2)

        price_change, expected_move, price_direction = self._window_price(window_bars, meta)
        _session_change, _session_move, session_direction = self._window_price(session_bars, meta)

        result_score = self._directional_result_score(
            dominant_side, price_change, expected_move
        )
        behaviour, result_quality, absorption = self._classify_directional(
            dominant_side=dominant_side,
            effort=effort,
            price_change=price_change,
            expected_move=expected_move,
            net_delta=net_delta,
        )

        session_phase = self._detect_session_phase(
            price_direction,
            session_direction,
            net_delta,
            dominant_side,
            behaviour,
        )
        acceptance = self._classify_acceptance(snapshot, meta)
        initiative = self._initiative_score(dominant_side, effort, result_score)

        abs_strength, abs_conf = self._absorption_metrics(
            behaviour,
            effort=effort,
            result_score=result_score,
            net_delta=net_delta,
            buy_vol=buy_vol,
            sell_vol=sell_vol,
        )

        summary = behaviour.value
        if absorption != "None":
            summary += f" | {absorption}"
        if session_phase != "UNCLEAR":
            summary += f" | {session_phase}"

        return BehaviourResult(
            behaviour=behaviour,
            acceptance=acceptance,
            effort=effort,
            result=round(abs(result_score) / 100.0, 2),
            summary=summary,
            initiative_score=round(initiative, 1),
            price_direction=price_direction,
            session_direction=session_direction,
            session_phase=session_phase,
            result_score=round(result_score, 1),
            result_quality=result_quality,
            absorption=absorption,
            dominant_side=dominant_side,
            absorption_strength=abs_strength,
            absorption_confidence=abs_conf,
        )

    def _absorption_metrics(
        self,
        behaviour: BehaviourState,
        *,
        effort: float,
        result_score: float,
        net_delta: float,
        buy_vol: float,
        sell_vol: float,
    ) -> tuple[float, str]:
        if behaviour not in ALL_ABSORPTION_STATES:
            return 0.0, "None"

        total = buy_vol + sell_vol
        delta_div = 0.0
        if total > 0:
            delta_div = abs(net_delta) / total

        price_fail = max(0.0, 40.0 - abs(result_score) * 0.5)
        effort_pts = effort * 30.0
        div_pts = min(30.0, delta_div * 60.0)
        persist = 15.0 if behaviour in (
            BehaviourState.STRONG_BUYER_ABSORPTION,
            BehaviourState.STRONG_SELLER_ABSORPTION,
        ) else 8.0

        strength = min(100.0, price_fail + effort_pts + div_pts + persist)
        if strength >= 75:
            conf = "High"
        elif strength >= 50:
            conf = "Medium"
        else:
            conf = "Low"
        return round(strength, 1), conf

    def _dominant_side(
        self, buy_vol: float, sell_vol: float, net_delta: float
    ) -> str:
        total = buy_vol + sell_vol
        if total <= 0:
            return "neutral"
        buy_pct = buy_vol / total
        sell_pct = sell_vol / total
        if sell_pct >= self.DOMINANCE and sell_vol > buy_vol:
            return "sellers"
        if buy_pct >= self.DOMINANCE and buy_vol > sell_vol:
            return "buyers"
        if net_delta < 0 and sell_vol >= buy_vol:
            return "sellers"
        if net_delta > 0 and buy_vol >= sell_vol:
            return "buyers"
        return "neutral"

    def _measure_effort(self, buy_vol: float, sell_vol: float, net_delta: float) -> float:
        total = buy_vol + sell_vol
        if total <= 0:
            return 0.0
        dom = max(buy_vol, sell_vol) / total
        delta_ratio = abs(net_delta) / total
        return min(1.0, max(dom, delta_ratio * 2.0))

    def _window_price(
        self, bars: list, meta: InstrumentMetadata
    ) -> tuple[float, float, str]:
        if len(bars) < 2:
            return 0.0, meta.tick_size * 4, "FLAT"

        price_change = bars[-1].close - bars[0].open
        avg_range = sum(b.high - b.low for b in bars) / len(bars)
        expected_move = max(avg_range, meta.tick_size * 4)

        threshold = expected_move * self.MOVE_THRESHOLD_RATIO
        if price_change > threshold:
            direction = "UP"
        elif price_change < -threshold:
            direction = "DOWN"
        else:
            direction = "FLAT"
        return price_change, expected_move, direction

    def _directional_result_score(
        self, dominant_side: str, price_change: float, expected_move: float
    ) -> float:
        if dominant_side == "neutral" or expected_move <= 0:
            return 0.0
        if dominant_side == "buyers":
            directional = price_change / expected_move
        else:
            directional = -price_change / expected_move
        return max(-100.0, min(100.0, directional * 100.0))

    def _classify_directional(
        self,
        *,
        dominant_side: str,
        effort: float,
        price_change: float,
        expected_move: float,
        net_delta: float,
    ) -> tuple[BehaviourState, str, str]:
        threshold = expected_move * self.MOVE_THRESHOLD_RATIO

        if effort < self.MIN_EFFORT or dominant_side == "neutral":
            return BehaviourState.NEUTRAL, "Neutral", "None"

        if dominant_side == "sellers":
            if price_change < -threshold:
                return (
                    BehaviourState.INITIATIVE_SELLING,
                    "Successful",
                    "None",
                )
            if abs(price_change) <= threshold:
                return (
                    BehaviourState.BUYER_ABSORPTION,
                    "Poor",
                    "Buyer Absorbing Sellers",
                )
            return (
                BehaviourState.STRONG_BUYER_ABSORPTION,
                "Failed Selling",
                "Buyer Absorbing Sellers",
            )

        # buyers dominant
        if price_change > threshold:
            return (
                BehaviourState.INITIATIVE_BUYING,
                "Successful",
                "None",
            )
        if abs(price_change) <= threshold:
            return (
                BehaviourState.SELLER_ABSORPTION,
                "Poor",
                "Seller Absorbing Buyers",
            )
        return (
            BehaviourState.STRONG_SELLER_ABSORPTION,
            "Failed Buying",
            "Seller Absorbing Buyers",
        )

    def _detect_session_phase(
        self,
        recent_direction: str,
        session_direction: str,
        net_delta: float,
        dominant_side: str,
        behaviour: BehaviourState,
    ) -> str:
        if behaviour in BUYER_ABSORPTION_STATES and session_direction == "UP":
            return "PULLBACK"
        if behaviour in SELLER_ABSORPTION_STATES and session_direction == "DOWN":
            return "PULLBACK"
        if dominant_side == "sellers" and session_direction == "DOWN" and recent_direction == "DOWN":
            return "CONTINUATION"
        if dominant_side == "buyers" and session_direction == "UP" and recent_direction == "UP":
            return "CONTINUATION"
        if behaviour in BUYER_ABSORPTION_STATES and recent_direction == "DOWN":
            return "REVERSAL"
        if behaviour in SELLER_ABSORPTION_STATES and recent_direction == "UP":
            return "REVERSAL"
        if dominant_side == "sellers" and session_direction == "UP":
            return "PULLBACK"
        if dominant_side == "buyers" and session_direction == "DOWN":
            return "PULLBACK"
        return "UNCLEAR"

    def _classify_acceptance(
        self, snapshot: MarketSnapshot, meta: InstrumentMetadata
    ) -> AcceptanceState:
        price = snapshot.current_price
        vah, val = snapshot.vah, snapshot.val
        pdh, pdl = snapshot.pdh, snapshot.pdl

        key_levels = [lv for lv in (vah, val, pdh, pdl) if lv is not None]
        if not key_levels or not snapshot.bars:
            return AcceptanceState.NONE

        recent = snapshot.bars[-5:]
        broke_above = any(
            b.high > (vah or pdh or price) for b in recent[:-1]
        ) and price > (vah or pdh or 0)
        broke_below = any(
            b.low < (val or pdl or price) for b in recent[:-1]
        ) and price < (val or pdl or float("inf"))

        vol_confirm = abs(snapshot.delta) > 500

        if broke_above:
            if price > (vah or pdh or 0) and vol_confirm:
                return AcceptanceState.ACCEPTED_BREAKOUT
            if val and price < val:
                return AcceptanceState.REJECTED_BREAKOUT
            return AcceptanceState.FAILED_AUCTION

        if broke_below:
            if price < (val or pdl or float("inf")) and vol_confirm:
                return AcceptanceState.ACCEPTED_BREAKOUT
            if vah and price > vah:
                return AcceptanceState.REJECTED_BREAKOUT
            return AcceptanceState.FAILED_AUCTION

        return AcceptanceState.NONE

    def _initiative_score(
        self, dominant_side: str, effort: float, result_score: float
    ) -> float:
        if effort < 0.20 or dominant_side == "neutral":
            return 0.0
        sign = 1 if dominant_side == "buyers" else -1
        return sign * effort * abs(result_score)

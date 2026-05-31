from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.data.market_state import AcceptanceState, BehaviourState, MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata


@dataclass
class BehaviourResult:
    behaviour: BehaviourState
    acceptance: AcceptanceState
    effort: float  # normalized aggression
    result: float  # normalized price movement
    summary: str
    initiative_score: float  # -100 to +100
    price_direction: str = "FLAT"  # UP | DOWN | FLAT


class AbsorptionExhaustionEngine:
    """Section 4 — Behaviour: effort vs result, absorption, acceptance/rejection."""

    def analyze(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
    ) -> BehaviourResult:
        bars = snapshot.bars[-10:] if snapshot.bars else []
        effort = round(self._measure_effort(snapshot), 2)
        result, price_direction = self._measure_result(bars, meta)
        result = round(result, 2)
        behaviour = self._classify_behaviour(
            effort, result, snapshot, price_direction
        )
        acceptance = self._classify_acceptance(snapshot, meta)
        initiative = self._initiative_score(effort, result)

        summary = f"{behaviour.value}"
        if acceptance != AcceptanceState.NONE:
            summary += f" | {acceptance.value}"

        return BehaviourResult(
            behaviour=behaviour,
            acceptance=acceptance,
            effort=effort,
            result=result,
            summary=summary,
            initiative_score=round(initiative, 1),
            price_direction=price_direction,
        )

    def _measure_effort(self, snapshot: MarketSnapshot) -> float:
        total = snapshot.buy_volume + snapshot.sell_volume
        if total <= 0:
            return 0.0
        return min(1.0, abs(snapshot.delta) / total * 2)

    def _measure_result(self, bars: list, meta: InstrumentMetadata) -> tuple[float, str]:
        del meta
        if len(bars) < 2:
            return 0.0, "FLAT"

        price_move = bars[-1].close - bars[0].open
        avg_range = sum(b.high - b.low for b in bars) / len(bars)
        if avg_range <= 0:
            return 0.0, "FLAT"

        result = min(1.0, abs(price_move) / avg_range)
        if price_move > 0:
            return result, "UP"
        if price_move < 0:
            return result, "DOWN"
        return result, "FLAT"

    def _classify_behaviour(
        self,
        effort: float,
        result: float,
        snapshot: MarketSnapshot,
        price_direction: str,
    ) -> BehaviourState:
        delta = snapshot.delta

        if effort >= 0.50 and result <= 0.25:
            if delta > 0 and price_direction != "UP":
                return BehaviourState.SELLER_ABSORPTION
            if delta < 0 and price_direction != "DOWN":
                return BehaviourState.BUYER_ABSORPTION

        if effort >= 0.45 and result >= 0.55:
            if delta > 0 and price_direction == "UP":
                return BehaviourState.INITIATIVE_BUYING
            if delta < 0 and price_direction == "DOWN":
                return BehaviourState.INITIATIVE_SELLING

        if effort >= 0.60 and result <= 0.15:
            if delta > 0 and price_direction != "UP":
                return BehaviourState.BUYER_EXHAUSTION
            if delta < 0 and price_direction != "DOWN":
                return BehaviourState.SELLER_EXHAUSTION

        if effort < 0.30 and result >= 0.40:
            if delta > 0 and price_direction == "UP":
                return BehaviourState.RESPONSIVE_BUYING
            if delta < 0 and price_direction == "DOWN":
                return BehaviourState.RESPONSIVE_SELLING

        return BehaviourState.NEUTRAL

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

    def _initiative_score(self, effort: float, result: float) -> float:
        if effort < 0.2:
            return 0.0
        direction = 1 if result > 0.3 else -1 if result < 0.15 else 0
        magnitude = effort * result * 100
        return direction * magnitude

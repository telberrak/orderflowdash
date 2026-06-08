from __future__ import annotations

import math
from dataclasses import dataclass

from orderflowdash.data.market_state import BehaviourState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import (
    BUYER_ABSORPTION_STATES,
    SELLER_ABSORPTION_STATES,
    BehaviourResult,
)
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.trade_decision import TradePlan


@dataclass
class RiskRewardResult:
    plan: TradePlan
    direction: str  # long | short | none
    valid: bool
    summary: str
    status: str = "INVALID"  # VALID | MARGINAL | INVALID


class RiskRewardEngine:
    """Section 6 — Risk/Reward: entry, stop, targets from invalidation + liquidity."""

    MIN_RR = 2.0
    MARGINAL_RR = 1.5
    STOP_BUFFER_TICKS = 2
    ENTRY_BAND_TICKS = 2

    def analyze(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity: LiquidityResult,
        bias_direction: str,
        behaviour: BehaviourResult | None = None,
    ) -> RiskRewardResult:
        if bias_direction == "long":
            return self._build_long(snapshot, meta, liquidity, behaviour)
        if bias_direction == "short":
            return self._build_short(snapshot, meta, liquidity, behaviour)
        return RiskRewardResult(
            plan=TradePlan(),
            direction="none",
            valid=False,
            status="INVALID",
            summary="No directional bias — RR not computed",
        )

    def _latest_price(self, snapshot: MarketSnapshot) -> float:
        if snapshot.recent_ticks:
            return snapshot.recent_ticks[-1].price
        if snapshot.bars:
            return snapshot.bars[-1].close
        return snapshot.current_price

    def _valid_price(self, value: float | None) -> bool:
        if value is None:
            return False
        try:
            return math.isfinite(float(value))
        except (TypeError, ValueError):
            return False

    def _swing_low(self, snapshot: MarketSnapshot) -> float | None:
        bars = snapshot.bars[-30:] if snapshot.bars else []
        if len(bars) < 5:
            return None
        for i in range(2, len(bars) - 2):
            b = bars[i]
            if b.low <= bars[i - 1].low and b.low <= bars[i + 1].low:
                return b.low
        return min(b.low for b in bars)

    def _swing_high(self, snapshot: MarketSnapshot) -> float | None:
        bars = snapshot.bars[-30:] if snapshot.bars else []
        if len(bars) < 5:
            return None
        for i in range(2, len(bars) - 2):
            b = bars[i]
            if b.high >= bars[i - 1].high and b.high >= bars[i + 1].high:
                return b.high
        return max(b.high for b in bars)

    def _absorption_level(
        self,
        behaviour: BehaviourResult | None,
        snapshot: MarketSnapshot,
        *,
        long_side: bool,
    ) -> float | None:
        if behaviour is None or not snapshot.bars:
            return None
        window = snapshot.bars[-5:]
        if long_side and behaviour.behaviour in BUYER_ABSORPTION_STATES:
            return min(b.low for b in window)
        if not long_side and behaviour.behaviour in SELLER_ABSORPTION_STATES:
            return max(b.high for b in window)
        return None

    def _long_entry_zone(
        self,
        price: float,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        behaviour: BehaviourResult | None,
    ) -> tuple[float, float]:
        tick = meta.tick_size
        vwap = snapshot.vwap
        if (
            self._valid_price(vwap)
            and behaviour is not None
            and behaviour.behaviour
            in (BehaviourState.RESPONSIVE_BUYING, BehaviourState.INITIATIVE_BUYING)
            and abs(price - float(vwap)) <= 4 * tick
        ):
            anchor = float(vwap)
        else:
            anchor = price
        low = meta.round_to_tick(anchor - tick * self.ENTRY_BAND_TICKS)
        high = meta.round_to_tick(anchor + tick * self.ENTRY_BAND_TICKS)
        return low, high

    def _short_entry_zone(
        self,
        price: float,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        behaviour: BehaviourResult | None,
    ) -> tuple[float, float]:
        tick = meta.tick_size
        vwap = snapshot.vwap
        if (
            self._valid_price(vwap)
            and behaviour is not None
            and behaviour.behaviour
            in (BehaviourState.RESPONSIVE_SELLING, BehaviourState.INITIATIVE_SELLING)
            and abs(price - float(vwap)) <= 4 * tick
        ):
            anchor = float(vwap)
        else:
            anchor = price
        low = meta.round_to_tick(anchor - tick * self.ENTRY_BAND_TICKS)
        high = meta.round_to_tick(anchor + tick * self.ENTRY_BAND_TICKS)
        return low, high

    def _long_stop(
        self,
        entry: float,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        behaviour: BehaviourResult | None,
    ) -> float | None:
        tick = meta.tick_size
        candidates: list[float] = []
        for level in (
            snapshot.vwap,
            snapshot.val,
            snapshot.onl,
            snapshot.pdl,
            self._swing_low(snapshot),
            self._absorption_level(behaviour, snapshot, long_side=True),
        ):
            if self._valid_price(level) and float(level) < entry:
                candidates.append(float(level))

        if not candidates:
            return None
        invalidation = max(candidates)
        return meta.round_to_tick(invalidation - tick * self.STOP_BUFFER_TICKS)

    def _short_stop(
        self,
        entry: float,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        behaviour: BehaviourResult | None,
    ) -> float | None:
        tick = meta.tick_size
        candidates: list[float] = []
        for level in (
            snapshot.vwap,
            snapshot.vah,
            snapshot.onh,
            snapshot.pdh,
            self._swing_high(snapshot),
            self._absorption_level(behaviour, snapshot, long_side=False),
        ):
            if self._valid_price(level) and float(level) > entry:
                candidates.append(float(level))

        if not candidates:
            return None
        invalidation = min(candidates)
        return meta.round_to_tick(invalidation + tick * self.STOP_BUFFER_TICKS)

    def _long_targets(
        self,
        entry: float,
        risk: float,
        liquidity: LiquidityResult,
        meta: InstrumentMetadata,
    ) -> tuple[float, float]:
        min_t1 = meta.round_to_tick(entry + risk * 2)
        min_t2 = meta.round_to_tick(entry + risk * 3)
        upside = [lvl.price for lvl in liquidity.upside if lvl.price > entry]
        upside.sort()

        if upside and upside[0] >= min_t1:
            target_1 = meta.round_to_tick(upside[0])
        else:
            target_1 = min_t1

        next_liq = next((p for p in upside if p > target_1 + meta.tick_size), None)
        target_2 = meta.round_to_tick(next_liq) if next_liq else min_t2
        if target_2 <= target_1:
            target_2 = min_t2
        return target_1, target_2

    def _short_targets(
        self,
        entry: float,
        risk: float,
        liquidity: LiquidityResult,
        meta: InstrumentMetadata,
    ) -> tuple[float, float]:
        min_t1 = meta.round_to_tick(entry - risk * 2)
        min_t2 = meta.round_to_tick(entry - risk * 3)
        downside = [lvl.price for lvl in liquidity.downside if lvl.price < entry]
        downside.sort(reverse=True)

        if downside and downside[0] <= min_t1:
            target_1 = meta.round_to_tick(downside[0])
        else:
            target_1 = min_t1

        next_liq = next((p for p in downside if p < target_1 - meta.tick_size), None)
        target_2 = meta.round_to_tick(next_liq) if next_liq else min_t2
        if target_2 >= target_1:
            target_2 = min_t2
        return target_1, target_2

    def _status_from_rr(self, rr: float, *, has_plan: bool) -> tuple[bool, str]:
        if not has_plan:
            return False, "INVALID"
        if rr >= self.MIN_RR:
            return True, "VALID"
        if rr >= self.MARGINAL_RR:
            return False, "MARGINAL"
        return False, "INVALID"

    def _build_long(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity: LiquidityResult,
        behaviour: BehaviourResult | None,
    ) -> RiskRewardResult:
        price = self._latest_price(snapshot)
        entry_low, entry_high = self._long_entry_zone(price, snapshot, meta, behaviour)
        entry = (entry_low + entry_high) / 2.0

        stop = self._long_stop(entry, snapshot, meta, behaviour)
        if stop is None or stop >= entry:
            return self._invalid("long", "No valid invalidation level below entry")

        risk = entry - stop
        if risk <= 0:
            return self._invalid("long", "Risk must be greater than zero")

        target_1, target_2 = self._long_targets(entry, risk, liquidity, meta)
        if target_1 <= entry or target_2 <= entry:
            return self._invalid("long", "Targets must be above entry")

        reward = target_1 - entry
        rr = reward / risk
        valid, status = self._status_from_rr(rr, has_plan=True)

        plan = TradePlan(
            entry_zone=(entry_low, entry_high),
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            risk_points=round(risk, 4),
            reward_points=round(reward, 4),
            rr_ratio=round(rr, 2),
        )
        summary = f"LONG {status} | RR {rr:.1f}:1 | Risk {meta.ticks_from_points(risk)}t"
        return RiskRewardResult(
            plan=plan, direction="long", valid=valid, status=status, summary=summary
        )

    def _build_short(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity: LiquidityResult,
        behaviour: BehaviourResult | None,
    ) -> RiskRewardResult:
        price = self._latest_price(snapshot)
        entry_low, entry_high = self._short_entry_zone(price, snapshot, meta, behaviour)
        entry = (entry_low + entry_high) / 2.0

        stop = self._short_stop(entry, snapshot, meta, behaviour)
        if stop is None or stop <= entry:
            return self._invalid("short", "No valid invalidation level above entry")

        risk = stop - entry
        if risk <= 0:
            return self._invalid("short", "Risk must be greater than zero")

        target_1, target_2 = self._short_targets(entry, risk, liquidity, meta)
        if target_1 >= entry or target_2 >= entry:
            return self._invalid("short", "Targets must be below entry")

        reward = entry - target_1
        rr = reward / risk
        valid, status = self._status_from_rr(rr, has_plan=True)

        plan = TradePlan(
            entry_zone=(entry_low, entry_high),
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            risk_points=round(risk, 4),
            reward_points=round(reward, 4),
            rr_ratio=round(rr, 2),
        )
        summary = f"SHORT {status} | RR {rr:.1f}:1 | Risk {meta.ticks_from_points(risk)}t"
        return RiskRewardResult(
            plan=plan, direction="short", valid=valid, status=status, summary=summary
        )

    def _invalid(self, direction: str, reason: str) -> RiskRewardResult:
        return RiskRewardResult(
            plan=TradePlan(),
            direction=direction,
            valid=False,
            status="INVALID",
            summary=reason,
        )

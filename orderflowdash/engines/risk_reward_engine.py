from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.trade_decision import TradePlan


@dataclass
class RiskRewardResult:
    plan: TradePlan
    direction: str  # long | short | none
    valid: bool
    summary: str


class RiskRewardEngine:
    """Section 6 — Risk/Reward: entry, stop, targets. Minimum 2:1 RR."""

    MIN_RR = 2.0

    def analyze(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity: LiquidityResult,
        bias_direction: str,
    ) -> RiskRewardResult:
        price = snapshot.current_price
        tick = meta.tick_size

        if bias_direction == "long":
            return self._build_long(snapshot, meta, liquidity, price, tick)
        if bias_direction == "short":
            return self._build_short(snapshot, meta, liquidity, price, tick)
        return RiskRewardResult(
            plan=TradePlan(),
            direction="none",
            valid=False,
            summary="No directional bias — RR not computed",
        )

    def _build_long(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity: LiquidityResult,
        price: float,
        tick: float,
    ) -> RiskRewardResult:
        stop_candidates = [
            snapshot.val,
            snapshot.onl,
            snapshot.pdl,
            liquidity.nearest_downside.price if liquidity.nearest_downside else None,
        ]
        stops = [s for s in stop_candidates if s is not None and s < price]
        if not stops:
            stop = meta.round_to_tick(price - meta.points_from_ticks(12))
        else:
            stop = meta.round_to_tick(max(stops) - tick * 2)

        risk = price - stop
        if risk <= 0:
            return self._invalid("long", "Invalid stop above entry")

        target_1 = meta.round_to_tick(price + risk * 2)
        target_2 = None
        if liquidity.nearest_upside and liquidity.nearest_upside.price > target_1:
            target_2 = liquidity.nearest_upside.price
        else:
            target_2 = meta.round_to_tick(price + risk * 3)

        reward = target_1 - price
        rr = reward / risk if risk > 0 else 0
        valid = rr >= self.MIN_RR

        entry_low = meta.round_to_tick(price - tick * 2)
        entry_high = meta.round_to_tick(price + tick * 2)

        plan = TradePlan(
            entry_zone=(entry_low, entry_high),
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            risk_points=round(risk, 4),
            reward_points=round(reward, 4),
            rr_ratio=round(rr, 2),
        )
        summary = f"LONG RR {rr:.1f}:1 | Risk {meta.ticks_from_points(risk)}t"
        if not valid:
            summary += " (below minimum)"

        return RiskRewardResult(plan=plan, direction="long", valid=valid, summary=summary)

    def _build_short(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
        liquidity: LiquidityResult,
        price: float,
        tick: float,
    ) -> RiskRewardResult:
        stop_candidates = [
            snapshot.vah,
            snapshot.onh,
            snapshot.pdh,
            liquidity.nearest_upside.price if liquidity.nearest_upside else None,
        ]
        stops = [s for s in stop_candidates if s is not None and s > price]
        if not stops:
            stop = meta.round_to_tick(price + meta.points_from_ticks(12))
        else:
            stop = meta.round_to_tick(min(stops) + tick * 2)

        risk = stop - price
        if risk <= 0:
            return self._invalid("short", "Invalid stop below entry")

        target_1 = meta.round_to_tick(price - risk * 2)
        target_2 = None
        if liquidity.nearest_downside and liquidity.nearest_downside.price < target_1:
            target_2 = liquidity.nearest_downside.price
        else:
            target_2 = meta.round_to_tick(price - risk * 3)

        reward = price - target_1
        rr = reward / risk if risk > 0 else 0
        valid = rr >= self.MIN_RR

        entry_low = meta.round_to_tick(price - tick * 2)
        entry_high = meta.round_to_tick(price + tick * 2)

        plan = TradePlan(
            entry_zone=(entry_low, entry_high),
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            risk_points=round(risk, 4),
            reward_points=round(reward, 4),
            rr_ratio=round(rr, 2),
        )
        summary = f"SHORT RR {rr:.1f}:1 | Risk {meta.ticks_from_points(risk)}t"
        if not valid:
            summary += " (below minimum)"

        return RiskRewardResult(plan=plan, direction="short", valid=valid, summary=summary)

    def _invalid(self, direction: str, reason: str) -> RiskRewardResult:
        return RiskRewardResult(
            plan=TradePlan(),
            direction=direction,
            valid=False,
            summary=reason,
        )

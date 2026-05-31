from __future__ import annotations

from dataclasses import dataclass

from orderflowdash.data.market_state import ControlState, MarketSnapshot


@dataclass
class OrderFlowMetrics:
    buy_volume: float
    sell_volume: float
    delta: float
    cumulative_delta: float
    trade_count: int
    avg_trade_size: float
    buyer_control_pct: float
    seller_control_pct: float
    control_state: ControlState
    control_score: float  # 0-100, 50 = neutral
    summary: str
    price_direction: float = 0.0
    tick_momentum: float = 0.0
    volume_trend: str = "FLAT"
    delta_trend: str = "FLAT"


class OrderFlowMetricsEngine:
    """Section 3 — Order Flow Control: delta, aggression, control classification."""

    DOMINANCE_PCT = 55.0
    TICK_CONFIRM = 0.10

    def analyze(self, snapshot: MarketSnapshot) -> OrderFlowMetrics:
        buy = snapshot.buy_volume
        sell = snapshot.sell_volume
        total = buy + sell

        delta = buy - sell
        buyer_pct = (buy / total * 100.0) if total > 0 else 50.0
        seller_pct = 100.0 - buyer_pct

        price_direction = self._price_direction(snapshot)
        tick_momentum = self._tick_momentum(snapshot)
        volume_trend = self._volume_trend(snapshot)
        delta_trend = self._delta_trend(snapshot)

        control_state = self._classify_control(
            buyer_pct=buyer_pct,
            seller_pct=seller_pct,
            price_direction=price_direction,
            tick_momentum=tick_momentum,
            volume_trend=volume_trend,
            delta_trend=delta_trend,
        )
        control_score = self._control_score(control_state, buyer_pct, price_direction, tick_momentum)

        summary = (
            f"{control_state.value} | Δ {delta:+.0f} | "
            f"Buy {buyer_pct:.0f}% / Sell {seller_pct:.0f}%"
        )

        return OrderFlowMetrics(
            buy_volume=buy,
            sell_volume=sell,
            delta=delta,
            cumulative_delta=snapshot.cumulative_delta,
            trade_count=snapshot.trade_count,
            avg_trade_size=snapshot.avg_trade_size,
            buyer_control_pct=round(buyer_pct, 1),
            seller_control_pct=round(seller_pct, 1),
            control_state=control_state,
            control_score=round(control_score, 1),
            summary=summary,
            price_direction=price_direction,
            tick_momentum=tick_momentum,
            volume_trend=volume_trend,
            delta_trend=delta_trend,
        )

    def _price_direction(self, snapshot: MarketSnapshot) -> float:
        bars = snapshot.bars
        if len(bars) < 2:
            return 0.0
        return bars[-1].close - bars[-2].close

    def _tick_momentum(self, snapshot: MarketSnapshot) -> float:
        ticks = snapshot.recent_ticks
        if len(ticks) < 5:
            return 0.0
        up = sum(1 for t in ticks[-10:] if t.side == "buy")
        down = sum(1 for t in ticks[-10:] if t.side == "sell")
        total = up + down
        if total == 0:
            return 0.0
        return (up - down) / total

    def _volume_trend(self, snapshot: MarketSnapshot) -> str:
        bars = snapshot.bars[-5:] if snapshot.bars else []
        if len(bars) < 2:
            return "FLAT"
        vols = [b.volume for b in bars]
        avg_prior = sum(vols[:-1]) / max(len(vols) - 1, 1)
        if avg_prior <= 0:
            return "FLAT"
        if vols[-1] > avg_prior * 1.1:
            return "RISING"
        if vols[-1] < avg_prior * 0.9:
            return "FALLING"
        return "FLAT"

    def _delta_trend(self, snapshot: MarketSnapshot) -> str:
        bars = snapshot.bars[-5:] if snapshot.bars else []
        if len(bars) < 2:
            return "FLAT"
        deltas = [b.buy_volume - b.sell_volume for b in bars]
        if not any(deltas):
            return "FLAT"
        recent = deltas[-1]
        prior = sum(deltas[:-1]) / max(len(deltas) - 1, 1)
        if recent > prior * 1.05:
            return "RISING"
        if recent < prior * 0.95:
            return "FALLING"
        return "FLAT"

    def _buyers_dominate(self, buyer_pct: float, seller_pct: float) -> bool:
        return buyer_pct >= self.DOMINANCE_PCT and buyer_pct > seller_pct

    def _sellers_dominate(self, buyer_pct: float, seller_pct: float) -> bool:
        return seller_pct >= self.DOMINANCE_PCT and seller_pct > buyer_pct

    def _price_moving_up(self, price_direction: float) -> bool:
        return price_direction > 0

    def _price_moving_down(self, price_direction: float) -> bool:
        return price_direction < 0

    def _buyer_response_poor(
        self,
        price_direction: float,
        tick_momentum: float,
        volume_trend: str,
        delta_trend: str,
    ) -> bool:
        if self._price_moving_down(price_direction):
            return True
        if not self._price_moving_up(price_direction):
            return (
                tick_momentum < 0
                or volume_trend == "FALLING"
                or delta_trend == "FALLING"
            )
        return tick_momentum <= -self.TICK_CONFIRM and delta_trend == "FALLING"

    def _seller_response_poor(
        self,
        price_direction: float,
        tick_momentum: float,
        volume_trend: str,
        delta_trend: str,
    ) -> bool:
        if self._price_moving_up(price_direction):
            return True
        if not self._price_moving_down(price_direction):
            return (
                tick_momentum > 0
                or volume_trend == "FALLING"
                or delta_trend == "RISING"
            )
        return tick_momentum >= self.TICK_CONFIRM and delta_trend == "RISING"

    def _classify_control(
        self,
        *,
        buyer_pct: float,
        seller_pct: float,
        price_direction: float,
        tick_momentum: float,
        volume_trend: str,
        delta_trend: str,
    ) -> ControlState:
        buyers = self._buyers_dominate(buyer_pct, seller_pct)
        sellers = self._sellers_dominate(buyer_pct, seller_pct)

        if not buyers and not sellers:
            return ControlState.NEUTRAL

        if buyers:
            if self._price_moving_up(price_direction) and not self._buyer_response_poor(
                price_direction, tick_momentum, volume_trend, delta_trend
            ):
                return ControlState.STRONG_BUYERS
            return ControlState.WEAK_BUYERS

        if sellers:
            if self._price_moving_down(price_direction) and not self._seller_response_poor(
                price_direction, tick_momentum, volume_trend, delta_trend
            ):
                return ControlState.STRONG_SELLERS
            return ControlState.WEAK_SELLERS

        return ControlState.NEUTRAL

    def _control_score(
        self,
        state: ControlState,
        buyer_pct: float,
        price_direction: float,
        tick_momentum: float,
    ) -> float:
        base = {
            ControlState.STRONG_BUYERS: 78.0,
            ControlState.WEAK_BUYERS: 62.0,
            ControlState.NEUTRAL: 50.0,
            ControlState.WEAK_SELLERS: 38.0,
            ControlState.STRONG_SELLERS: 22.0,
        }[state]
        pct_adj = (buyer_pct - 50.0) * 0.15
        price_adj = max(-5.0, min(5.0, price_direction * 2.0))
        tick_adj = tick_momentum * 8.0
        return max(0.0, min(100.0, base + pct_adj + price_adj + tick_adj))

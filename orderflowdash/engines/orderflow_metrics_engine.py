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


class OrderFlowMetricsEngine:
    """Section 3 — Order Flow Control: delta, aggression, control classification."""

    def analyze(self, snapshot: MarketSnapshot) -> OrderFlowMetrics:
        buy = snapshot.buy_volume
        sell = snapshot.sell_volume
        total = buy + sell
        buyer_pct = (buy / total * 100) if total > 0 else 50.0
        seller_pct = 100.0 - buyer_pct

        delta = snapshot.delta if snapshot.delta else buy - sell
        cum_delta = snapshot.cumulative_delta

        price_direction = self._price_direction(snapshot)
        tick_momentum = self._tick_momentum(snapshot)
        vol_confirm = self._volume_confirmation(buy, sell, price_direction)

        control_score = self._control_score(
            delta=delta,
            buyer_pct=buyer_pct,
            price_direction=price_direction,
            vol_confirm=vol_confirm,
            tick_momentum=tick_momentum,
        )
        control_state = self._classify_control(control_score)

        summary = (
            f"{control_state.value} | Δ {delta:+.0f} | "
            f"Buy {buyer_pct:.0f}% / Sell {seller_pct:.0f}%"
        )

        return OrderFlowMetrics(
            buy_volume=buy,
            sell_volume=sell,
            delta=delta,
            cumulative_delta=cum_delta,
            trade_count=snapshot.trade_count,
            avg_trade_size=snapshot.avg_trade_size,
            buyer_control_pct=round(buyer_pct, 1),
            seller_control_pct=round(seller_pct, 1),
            control_state=control_state,
            control_score=round(control_score, 1),
            summary=summary,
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

    def _volume_confirmation(self, buy: float, sell: float, price_dir: float) -> float:
        if price_dir == 0:
            return 0.0
        dominant = buy if price_dir > 0 else sell
        total = buy + sell
        if total <= 0:
            return 0.0
        aligned = dominant / total
        return (aligned - 0.5) * 2 if price_dir > 0 else (0.5 - aligned) * 2

    def _control_score(
        self,
        delta: float,
        buyer_pct: float,
        price_direction: float,
        vol_confirm: float,
        tick_momentum: float,
    ) -> float:
        delta_norm = max(-1, min(1, delta / 5000)) * 25
        buyer_norm = (buyer_pct - 50) * 0.5
        price_norm = max(-1, min(1, price_direction * 10)) * 15
        vol_norm = vol_confirm * 10
        tick_norm = tick_momentum * 10
        return 50 + delta_norm + buyer_norm + price_norm + vol_norm + tick_norm

    def _classify_control(self, score: float) -> ControlState:
        if score >= 70:
            return ControlState.STRONG_BUYERS
        if score >= 58:
            return ControlState.WEAK_BUYERS
        if score <= 30:
            return ControlState.STRONG_SELLERS
        if score <= 42:
            return ControlState.WEAK_SELLERS
        return ControlState.NEUTRAL

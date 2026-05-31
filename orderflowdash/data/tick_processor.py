from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from orderflowdash.data.market_state import Tick


@dataclass
class OrderFlowMetrics:
    buy_volume: float = 0.0
    sell_volume: float = 0.0
    delta: float = 0.0
    cumulative_delta: float = 0.0
    trade_count: int = 0
    avg_trade_size: float = 0.0
    recent_ticks: list[Tick] = field(default_factory=list)


class TickProcessor:
    """Classify trades at bid/ask and aggregate order flow metrics."""

    def __init__(self, max_ticks: int = 5000) -> None:
        self.max_ticks = max_ticks
        self._ticks: deque[Tick] = deque(maxlen=max_ticks)
        self._cum_delta: float = 0.0
        self._buy_volume: float = 0.0
        self._sell_volume: float = 0.0
        self._trade_count: int = 0
        self._last_bid: float | None = None
        self._last_ask: float | None = None

    @property
    def cumulative_delta(self) -> float:
        return self._cum_delta

    def reset_session(self) -> None:
        self._ticks.clear()
        self._cum_delta = 0.0
        self._buy_volume = 0.0
        self._sell_volume = 0.0
        self._trade_count = 0

    def update_quote(self, bid: float | None, ask: float | None) -> None:
        if bid is not None:
            self._last_bid = bid
        if ask is not None:
            self._last_ask = ask

    def add_trade(
        self,
        timestamp,
        price: float,
        size: float,
        bid: float | None = None,
        ask: float | None = None,
    ) -> Tick:
        if bid is not None:
            self._last_bid = bid
        if ask is not None:
            self._last_ask = ask

        side = self._classify_side(price, bid, ask)
        tick = Tick(timestamp=timestamp, price=price, size=size, side=side)
        self._ticks.append(tick)
        self._trade_count += 1

        if side == "buy":
            self._buy_volume += size
            self._cum_delta += size
        elif side == "sell":
            self._sell_volume += size
            self._cum_delta -= size

        return tick

    def add_tick(self, tick: Tick, bid: float | None = None, ask: float | None = None) -> Tick:
        if tick.side == "unknown":
            tick = Tick(
                timestamp=tick.timestamp,
                price=tick.price,
                size=tick.size,
                side=self._classify_side(tick.price, bid, ask),
            )
        self._ticks.append(tick)
        self._trade_count += 1
        if tick.side == "buy":
            self._buy_volume += tick.size
            self._cum_delta += tick.size
        elif tick.side == "sell":
            self._sell_volume += tick.size
            self._cum_delta -= tick.size
        return tick

    def metrics(self) -> OrderFlowMetrics:
        total = self._buy_volume + self._sell_volume
        return OrderFlowMetrics(
            buy_volume=self._buy_volume,
            sell_volume=self._sell_volume,
            delta=self._buy_volume - self._sell_volume,
            cumulative_delta=self._cum_delta,
            trade_count=self._trade_count,
            avg_trade_size=total / max(self._trade_count, 1),
            recent_ticks=list(self._ticks)[-100:],
        )

    def _classify_side(
        self,
        price: float,
        bid: float | None = None,
        ask: float | None = None,
    ) -> str:
        bid = bid if bid is not None else self._last_bid
        ask = ask if ask is not None else self._last_ask

        if bid is not None and ask is not None:
            if price >= ask:
                return "buy"
            if price <= bid:
                return "sell"
            mid = (bid + ask) / 2
            return "buy" if price >= mid else "sell"
        if bid is not None:
            return "buy" if price > bid else "sell"
        if ask is not None:
            return "buy" if price >= ask else "sell"
        return "unknown"

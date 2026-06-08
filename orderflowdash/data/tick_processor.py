from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone

from orderflowdash.data.bar_builder import bar_bucket_start, resolve_htf_timezone, timeframe_minutes
from orderflowdash.data.market_state import Bar, Tick


@dataclass
class OrderFlowMetrics:
    buy_volume: float = 0.0
    sell_volume: float = 0.0
    delta: float = 0.0
    cumulative_delta: float = 0.0
    trade_count: int = 0
    avg_trade_size: float = 0.0
    recent_ticks: list[Tick] = field(default_factory=list)


def classify_ticks_tick_rule(ticks: list[Tick]) -> list[Tick]:
    """Classify unknown sides using uptick/downtick rule (standard for historical ticks)."""
    if not ticks:
        return []
    ordered = sorted(ticks, key=lambda t: t.timestamp)
    out: list[Tick] = []
    prev_price: float | None = None
    for tick in ordered:
        side = tick.side
        if side == "unknown" and prev_price is not None:
            if tick.price > prev_price:
                side = "buy"
            elif tick.price < prev_price:
                side = "sell"
        out.append(
            Tick(
                timestamp=tick.timestamp,
                price=tick.price,
                size=tick.size,
                side=side,
            )
        )
        prev_price = tick.price
    return out


def bar_buy_sell_delta(bar: Bar) -> tuple[float, float, float]:
    """Return (buy, sell, delta) for one bar, inferring from OHLC if needed."""
    buy = float(getattr(bar, "buy_volume", 0.0) or 0.0)
    sell = float(getattr(bar, "sell_volume", 0.0) or 0.0)
    vol = bar.volume or 0.0
    if buy + sell <= 0 and vol > 0:
        if bar.close >= bar.open:
            buy = vol * 0.55
            sell = vol * 0.45
        else:
            buy = vol * 0.45
            sell = vol * 0.55
    return buy, sell, buy - sell


def cumulative_delta_from_bars(bars: list[Bar]) -> float:
    return sum(bar_buy_sell_delta(b)[2] for b in bars)


def metrics_for_timeframe(
    ticks: list[Tick],
    timeframe: str,
    bars: list[Bar] | None = None,
    *,
    timezone_name: str | None = None,
    recent_limit: int = 100,
    min_ticks: int = 10,
) -> OrderFlowMetrics:
    """
    Delta for the chart timeframe:
    - ``delta``: current (forming) bar only
    - ``cumulative_delta``: sum of bar deltas across loaded ``bars`` for that TF
    """
    tz = timezone_name or resolve_htf_timezone()
    minutes = timeframe_minutes(timeframe)
    chart_bars = list(bars or [])

    if chart_bars:
        bucket = bar_bucket_start(chart_bars[-1].timestamp, minutes, timezone_name=tz)
    else:
        bucket = bar_bucket_start(datetime.now(timezone.utc), minutes, timezone_name=tz)

    classified = classify_ticks_tick_rule(ticks)
    in_bar = [
        t
        for t in classified
        if bar_bucket_start(t.timestamp, minutes, timezone_name=tz) == bucket
    ]

    if len(in_bar) >= min_ticks:
        current = metrics_from_ticks(in_bar, recent_limit=recent_limit)
    elif chart_bars:
        buy, sell, delta = bar_buy_sell_delta(chart_bars[-1])
        total = buy + sell
        current = OrderFlowMetrics(
            buy_volume=buy,
            sell_volume=sell,
            delta=delta,
            cumulative_delta=delta,
            trade_count=max(1, int(total)),
            avg_trade_size=total / max(int(total), 1),
            recent_ticks=in_bar[-recent_limit:] if in_bar else [],
        )
    else:
        recent = [
            t
            for t in classified
            if bar_bucket_start(t.timestamp, minutes, timezone_name=tz) == bucket
        ]
        if recent:
            current = metrics_from_ticks(recent, recent_limit=recent_limit)
        else:
            current = OrderFlowMetrics(recent_ticks=[])

    cum = cumulative_delta_from_bars(chart_bars) if chart_bars else current.delta
    current.cumulative_delta = cum
    return current


def metrics_from_ticks(ticks: list[Tick], *, recent_limit: int = 100) -> OrderFlowMetrics:
    """Aggregate buy/sell/delta from classified ticks (no duplicate inflation)."""
    buy = 0.0
    sell = 0.0
    cum = 0.0
    counted = 0
    for tick in ticks:
        if tick.side == "buy":
            buy += tick.size
            cum += tick.size
            counted += 1
        elif tick.side == "sell":
            sell += tick.size
            cum -= tick.size
            counted += 1
    total = buy + sell
    return OrderFlowMetrics(
        buy_volume=buy,
        sell_volume=sell,
        delta=buy - sell,
        cumulative_delta=cum,
        trade_count=counted,
        avg_trade_size=total / max(counted, 1),
        recent_ticks=ticks[-recent_limit:],
    )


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

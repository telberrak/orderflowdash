"""Build overnight session metrics from bars and ticks."""

from __future__ import annotations

from orderflowdash.data.market_state import Bar, Tick
from orderflowdash.models.overnight_session import OvernightSession
from orderflowdash.settings import SessionSettings


def _is_overnight_timestamp(ts, settings: SessionSettings) -> bool:
    hour = ts.hour
    minute = ts.minute
    rth_h = settings.rth_start_hour_et
    rth_m = settings.rth_start_minute_et
    return hour < rth_h or (hour == rth_h and minute < rth_m)


def overnight_bars(bars: list[Bar], settings: SessionSettings) -> list[Bar]:
    return [bar for bar in bars if _is_overnight_timestamp(bar.timestamp, settings)]


def overnight_ticks(ticks: list[Tick], settings: SessionSettings) -> list[Tick]:
    return [tick for tick in ticks if _is_overnight_timestamp(tick.timestamp, settings)]


def rth_ticks(ticks: list[Tick], settings: SessionSettings) -> list[Tick]:
    """Ticks at or after RTH open (9:30 ET by default). Timestamps converted to ET."""
    from zoneinfo import ZoneInfo

    et = ZoneInfo("America/New_York")
    rth_h = settings.rth_start_hour_et
    rth_m = settings.rth_start_minute_et
    out: list[Tick] = []
    for tick in ticks:
        ts = tick.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ZoneInfo("UTC"))
        ts_et = ts.astimezone(et)
        if ts_et.hour > rth_h or (ts_et.hour == rth_h and ts_et.minute >= rth_m):
            out.append(tick)
    return out


def build_overnight_session(
    *,
    bars: list[Bar] | None = None,
    ticks: list[Tick] | None = None,
    settings: SessionSettings | None = None,
) -> OvernightSession | None:
    from orderflowdash.settings import load_settings

    session_settings = settings or load_settings().session
    on_bars = overnight_bars(bars or [], session_settings)
    on_ticks = overnight_ticks(ticks or [], session_settings)

    if not on_bars and not on_ticks:
        return None

    high: float | None = None
    low: float | None = None
    open_: float | None = None
    close: float | None = None
    buy_volume = 0.0
    sell_volume = 0.0
    delta = 0.0
    has_flow = False

    if on_bars:
        high = max(bar.high for bar in on_bars)
        low = min(bar.low for bar in on_bars)
        open_ = on_bars[0].open
        close = on_bars[-1].close
        buy_volume = sum(bar.buy_volume for bar in on_bars)
        sell_volume = sum(bar.sell_volume for bar in on_bars)
        if buy_volume > 0 or sell_volume > 0:
            has_flow = True
            delta = buy_volume - sell_volume

    if on_ticks:
        tick_prices = [tick.price for tick in on_ticks]
        if tick_prices:
            high = max(tick_prices) if high is None else max(high, max(tick_prices))
            low = min(tick_prices) if low is None else min(low, min(tick_prices))
            open_ = tick_prices[0] if open_ is None else open_
            close = tick_prices[-1] if close is None else close
        tick_buy = sum(tick.size for tick in on_ticks if tick.side == "buy")
        tick_sell = sum(tick.size for tick in on_ticks if tick.side == "sell")
        unknown = sum(
            tick.size
            for tick in on_ticks
            if tick.side not in ("buy", "sell")
        )
        if unknown:
            tick_buy += unknown * 0.5
            tick_sell += unknown * 0.5
        if tick_buy > 0 or tick_sell > 0:
            has_flow = True
            buy_volume = tick_buy
            sell_volume = tick_sell
            delta = tick_buy - tick_sell

    if high is None or low is None or high <= low:
        return None
    if not has_flow:
        return OvernightSession(
            high=high,
            low=low,
            open=open_,
            close=close,
        )

    return OvernightSession(
        high=high,
        low=low,
        open=open_,
        close=close,
        delta=delta,
        buy_volume=buy_volume,
        sell_volume=sell_volume,
    )

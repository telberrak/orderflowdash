"""Build OHLCV bars from tick streams."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, Tick
from orderflowdash.models.instrument_metadata import InstrumentMetadata

TIMEFRAME_MINUTES: dict[str, int] = {
    "1m": 1,
    "2m": 2,
    "5m": 5,
    "15m": 15,
    "1H": 60,
    "4H": 240,
    "Daily": 1440,
    "Weekly": 10080,
    "Monthly": 43200,
}


def timeframe_minutes(timeframe: str) -> int:
    return TIMEFRAME_MINUTES.get(timeframe, 5)


def _ensure_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)


def bar_bucket_start(ts: datetime, bar_minutes: int) -> datetime:
    ts = _ensure_utc(ts)
    if bar_minutes >= 1440:
        return ts.replace(hour=0, minute=0, second=0, microsecond=0)
    minute_of_day = ts.hour * 60 + ts.minute
    bucket_minute = (minute_of_day // bar_minutes) * bar_minutes
    return ts.replace(
        hour=bucket_minute // 60,
        minute=bucket_minute % 60,
        second=0,
        microsecond=0,
    )


def build_bars_from_ticks(
    ticks: list[Tick],
    timeframe: str,
    meta: InstrumentMetadata | None = None,
) -> list[Bar]:
    if not ticks:
        return []

    bar_minutes = timeframe_minutes(timeframe)
    buckets: dict[datetime, list[Tick]] = {}
    for tick in sorted(ticks, key=lambda t: t.timestamp):
        bucket = bar_bucket_start(tick.timestamp, bar_minutes)
        buckets.setdefault(bucket, []).append(tick)

    bars: list[Bar] = []
    for ts in sorted(buckets.keys()):
        bucket_ticks = buckets[ts]
        prices = [t.price for t in bucket_ticks]
        vol = sum(t.size for t in bucket_ticks)
        buy = sum(t.size for t in bucket_ticks if t.side == "buy")
        sell = sum(t.size for t in bucket_ticks if t.side == "sell")
        if buy == 0 and sell == 0:
            buy = vol * 0.5
            sell = vol * 0.5
        bars.append(
            Bar(
                timestamp=ts,
                open=prices[0],
                high=max(prices),
                low=min(prices),
                close=prices[-1],
                volume=vol,
                buy_volume=buy,
                sell_volume=sell,
            )
        )

    if meta:
        for bar in bars:
            bar.open = meta.round_to_tick(bar.open)
            bar.high = meta.round_to_tick(bar.high)
            bar.low = meta.round_to_tick(bar.low)
            bar.close = meta.round_to_tick(bar.close)

    return bars


def build_htf_bars_from_ticks(
    ticks: list[Tick],
    meta: InstrumentMetadata,
    timeframes: tuple[str, ...] = ("Daily", "4H", "1H", "15m", "5m"),
) -> dict[str, list[Bar]]:
    return {tf: build_bars_from_ticks(ticks, tf, meta) for tf in timeframes}


def session_ohlc(ticks: list[Tick]) -> tuple[float | None, float | None]:
    if not ticks:
        return None, None
    highs = [t.price for t in ticks]
    return max(highs), min(highs)

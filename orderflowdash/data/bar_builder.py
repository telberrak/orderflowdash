"""Build OHLCV bars from tick streams."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from orderflowdash.data.market_state import Bar, Tick
from orderflowdash.models.instrument_metadata import InstrumentMetadata

_NY = ZoneInfo("America/New_York")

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


def resolve_htf_timezone(tz: str | None = None) -> str:
    """HTF bucket timezone from config (default UTC)."""
    if tz:
        return tz
    try:
        from orderflowdash.settings import load_settings

        return load_settings().session.htf_bar_timezone or "UTC"
    except Exception:
        return "UTC"


def utc_bar_bucket_start(ts: datetime, bar_minutes: int) -> datetime:
    """Floor timestamp to UTC bucket open (00:00, 04:00, 08:00 … for 4H)."""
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


def ny_bar_bucket_start(ts: datetime, bar_minutes: int) -> datetime:
    """Floor timestamp to NY-time bucket open."""
    ts = _ensure_utc(ts)
    ny = ts.astimezone(_NY)
    if bar_minutes >= 1440:
        start_ny = datetime(ny.year, ny.month, ny.day, 0, 0, 0, tzinfo=_NY)
    else:
        day0 = datetime(ny.year, ny.month, ny.day, 0, 0, 0, tzinfo=_NY)
        mins = int((ny - day0).total_seconds() // 60)
        flo = (mins // bar_minutes) * bar_minutes
        start_ny = day0 + timedelta(minutes=flo)
    return start_ny.astimezone(timezone.utc)


def bar_bucket_start(
    ts: datetime, bar_minutes: int, *, timezone_name: str | None = None
) -> datetime:
    tz = resolve_htf_timezone(timezone_name).upper()
    if tz in ("UTC", "ETC/UTC", "GMT"):
        return utc_bar_bucket_start(ts, bar_minutes)
    if tz in ("NY", "ET", "US/EASTERN", "AMERICA/NEW_YORK"):
        return ny_bar_bucket_start(ts, bar_minutes)
    try:
        z = ZoneInfo(resolve_htf_timezone(timezone_name))
    except Exception:
        return utc_bar_bucket_start(ts, bar_minutes)
    ts = _ensure_utc(ts)
    local = ts.astimezone(z)
    if bar_minutes >= 1440:
        start = datetime(local.year, local.month, local.day, 0, 0, 0, tzinfo=z)
    else:
        day0 = datetime(local.year, local.month, local.day, 0, 0, 0, tzinfo=z)
        mins = int((local - day0).total_seconds() // 60)
        flo = (mins // bar_minutes) * bar_minutes
        start = day0 + timedelta(minutes=flo)
    return start.astimezone(timezone.utc)


def build_bars_from_ticks(
    ticks: list[Tick],
    timeframe: str,
    meta: InstrumentMetadata | None = None,
    *,
    timezone_name: str | None = None,
) -> list[Bar]:
    if not ticks:
        return []

    bar_minutes = timeframe_minutes(timeframe)
    buckets: dict[datetime, list[Tick]] = {}
    for tick in sorted(ticks, key=lambda t: t.timestamp):
        bucket = bar_bucket_start(tick.timestamp, bar_minutes, timezone_name=timezone_name)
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


def bars_in_htf_bucket(
    source_bars: list[Bar],
    source_timeframe: str,
    htf_timeframe: str,
    bucket: datetime,
    *,
    timezone_name: str | None = None,
) -> list[Bar]:
    """Finer bars that belong to one HTF bucket (e.g. 5m bars inside the current UTC 4H)."""
    htf_minutes = timeframe_minutes(htf_timeframe)
    src_minutes = timeframe_minutes(source_timeframe)
    matched = [
        b
        for b in source_bars
        if bar_bucket_start(b.timestamp, htf_minutes, timezone_name=timezone_name) == bucket
        or (
            src_minutes < htf_minutes
            and bar_bucket_start(b.timestamp, src_minutes, timezone_name=timezone_name)
            >= bucket
            and bar_bucket_start(b.timestamp, src_minutes, timezone_name=timezone_name)
            < bucket + timedelta(minutes=htf_minutes)
        )
    ]
    return sorted(matched, key=lambda b: b.timestamp)


def merge_live_candle(
    htf_bars: list[Bar],
    timeframe: str,
    source_bars: list[Bar],
    live_price: float,
    meta: InstrumentMetadata | None = None,
    *,
    source_timeframe: str = "5m",
    timezone_name: str | None = None,
) -> list[Bar]:
    """
    Build the in-progress candle for ``timeframe`` from finer bars in the same bucket + live price.
    Never uses the previous HTF close as open (that caused false bullish bias on dips).
    """
    if live_price <= 0:
        return htf_bars

    now = datetime.now(timezone.utc)
    minutes = timeframe_minutes(timeframe)
    tz = resolve_htf_timezone(timezone_name)
    bucket = bar_bucket_start(now, minutes, timezone_name=tz)

    in_bucket = bars_in_htf_bucket(
        source_bars, source_timeframe, timeframe, bucket, timezone_name=tz
    )
    if in_bucket:
        o = in_bucket[0].open
        h = max(max(b.high for b in in_bucket), live_price)
        l = min(min(b.low for b in in_bucket), live_price)
        vol = sum(b.volume for b in in_bucket)
    else:
        o = live_price
        h = l = live_price
        vol = 0.0

    live = Bar(
        timestamp=bucket,
        open=o,
        high=h,
        low=l,
        close=live_price,
        volume=vol,
    )
    if meta:
        live = Bar(
            timestamp=bucket,
            open=meta.round_to_tick(live.open),
            high=meta.round_to_tick(live.high),
            low=meta.round_to_tick(live.low),
            close=meta.round_to_tick(live.close),
            volume=vol,
        )

    if not htf_bars:
        return [live]

    out = [
        b
        for b in htf_bars
        if bar_bucket_start(b.timestamp, minutes, timezone_name=tz) < bucket
    ]
    out.append(live)
    return out


def resample_bars(
    bars: list[Bar],
    target_timeframe: str,
    *,
    timezone_name: str | None = None,
) -> list[Bar]:
    """Aggregate lower-timeframe bars (e.g. 1H → 4H) using configured HTF timezone."""
    if not bars:
        return []
    target_minutes = timeframe_minutes(target_timeframe)
    buckets: dict[datetime, list[Bar]] = {}
    for bar in sorted(bars, key=lambda b: b.timestamp):
        bucket = bar_bucket_start(bar.timestamp, target_minutes, timezone_name=timezone_name)
        buckets.setdefault(bucket, []).append(bar)

    out: list[Bar] = []
    for ts in sorted(buckets.keys()):
        group = buckets[ts]
        out.append(
            Bar(
                timestamp=ts,
                open=group[0].open,
                high=max(b.high for b in group),
                low=min(b.low for b in group),
                close=group[-1].close,
                volume=sum(b.volume for b in group),
                buy_volume=sum(b.buy_volume for b in group),
                sell_volume=sum(b.sell_volume for b in group),
            )
        )
    return out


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

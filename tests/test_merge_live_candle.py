"""Live HTF candle merge tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from orderflowdash.data.bar_builder import bar_bucket_start, merge_live_candle
from orderflowdash.data.market_state import Bar, Bias, MarketSnapshot
from orderflowdash.engines.market_structure_engine import MarketStructureEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry

_NY = ZoneInfo("America/New_York")


def _bar(ts: datetime, o: float, h: float, l: float, c: float) -> Bar:
    return Bar(ts, o, h, l, c, 1000.0)


def test_merge_live_candle_bearish_current_4h_bucket() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    now = datetime.now(timezone.utc)
    bucket = bar_bucket_start(now, 240, timezone_name="UTC")

    # Prior completed 4H bars (bullish)
    prior = [
        _bar(bucket - timedelta(hours=32), 5880, 5890, 5878, 5888),
        _bar(bucket - timedelta(hours=28), 5888, 5900, 5886, 5898),
        _bar(bucket - timedelta(hours=24), 5898, 5910, 5896, 5908),
        _bar(bucket - timedelta(hours=20), 5908, 5920, 5906, 5918),
        _bar(bucket - timedelta(hours=16), 5918, 5930, 5916, 5925),
    ]
    # 1H bars in current 4H bucket — sold off from open
    open_4h = 5920.0
    live_price = 5910.0
    one_h_in_bucket = [
        _bar(bucket, open_4h, open_4h + 2, open_4h - 1, open_4h + 1),
        _bar(bucket + timedelta(hours=1), open_4h + 1, open_4h + 1, open_4h - 5, open_4h - 2),
        _bar(bucket + timedelta(hours=2), open_4h - 2, open_4h, open_4h - 8, open_4h - 6),
    ]
    # Stale last 4H bar was the previous bullish close (wrong)
    stale_4h = [
        *prior,
        _bar(bucket - timedelta(hours=4), 5918, 5930, 5916, 5925),
    ]

    merged = merge_live_candle(
        stale_4h,
        "4H",
        one_h_in_bucket,
        live_price,
        meta,
        source_timeframe="1H",
        timezone_name="UTC",
    )
    current = merged[-1]
    assert current.timestamp == bucket
    assert current.open == open_4h
    assert current.close == live_price
    assert current.close < current.open

    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=live_price,
        htf_bars={"4H": merged, "1H": one_h_in_bucket, "Daily": prior, "15m": [], "5m": []},
    )
    result = MarketStructureEngine().analyze(snap)
    four_h = next(r for r in result.timeframe_biases if r.timeframe == "4H")
    assert four_h.bias == Bias.BEARISH

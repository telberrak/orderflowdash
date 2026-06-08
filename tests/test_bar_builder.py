"""Bar builder / resample tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.bar_builder import (
    bar_bucket_start,
    resample_bars,
    utc_bar_bucket_start,
)
from orderflowdash.data.market_state import Bar


def _hourly_bars(count: int = 12, *, step: float = 1.0) -> list[Bar]:
    base = datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc)
    bars: list[Bar] = []
    price = 5900.0
    for i in range(count):
        o = price
        c = price + step
        bars.append(
            Bar(
                timestamp=base + timedelta(hours=i),
                open=o,
                high=max(o, c) + 0.5,
                low=min(o, c) - 0.5,
                close=c,
                volume=1000,
            )
        )
        price = c
    return bars


def test_resample_1h_to_4h() -> None:
    hourly = _hourly_bars(12)
    four_h = resample_bars(hourly, "4H", timezone_name="UTC")
    assert len(four_h) >= 2
    assert four_h[0].open == hourly[0].open
    assert four_h[-1].close == hourly[-1].close


def test_utc_4h_bucket_at_midnight_boundaries() -> None:
    # 03:30 UTC → current 4H bucket starts 00:00 UTC
    ts = datetime(2025, 6, 2, 3, 30, tzinfo=timezone.utc)
    bucket = utc_bar_bucket_start(ts, 240)
    assert bucket == datetime(2025, 6, 2, 0, 0, tzinfo=timezone.utc)

    # 07:30 UTC → bucket starts 04:00 UTC
    ts2 = datetime(2025, 6, 2, 7, 30, tzinfo=timezone.utc)
    bucket2 = utc_bar_bucket_start(ts2, 240)
    assert bucket2 == datetime(2025, 6, 2, 4, 0, tzinfo=timezone.utc)

    assert bar_bucket_start(ts, 240, timezone_name="UTC") == bucket

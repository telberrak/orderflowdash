"""Day Type panel and engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, DayType, MarketSnapshot
from orderflowdash.engines.day_type_engine import DayQuality, DayTypeEngine
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.ui.panels.day_type_state import render_day_type_panel


def _trend_up_bars() -> list[Bar]:
    bars: list[Bar] = []
    start = datetime(2025, 6, 2, 14, 30, tzinfo=timezone.utc)
    price = 5888.0
    for i in range(12):
        o = price
        c = price + 3.0
        bars.append(
            Bar(
                start + timedelta(minutes=5 * i),
                o,
                c + 1.0,
                o - 0.5,
                c,
                1000.0,
            )
        )
        price = c
    return bars


def test_day_type_engine_trend_up() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5924.0,
        pdh=5922.5,
        pdl=5864.25,
        pdc=5895.0,
        session_high=5925.0,
        session_low=5888.0,
        bars=_trend_up_bars(),
    )
    structure = MarketStructureResult(day_type=DayType.TREND_UP, bias_score=68.0)
    result = DayTypeEngine().analyze(snap, structure, meta)

    assert result.day_type_label == "TREND DAY UP"
    assert result.day_quality in DayQuality
    assert result.open_type
    assert result.inside_day in ("YES", "NO")
    assert result.balance_status in ("INSIDE", "OUTSIDE", "TESTING")


def test_day_type_panel_renders_headline_and_rows() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5924.0,
        pdh=5922.5,
        pdl=5864.25,
        pdc=5895.0,
        session_high=5925.0,
        session_low=5888.0,
        bars=_trend_up_bars(),
    )
    structure = MarketStructureResult(day_type=DayType.TREND_UP, bias_score=68.0)
    result = DayTypeEngine().analyze(snap, structure, meta)
    html = render_day_type_panel(result)

    assert "day-panel" in html
    assert "day-headline" in html
    assert "TREND DAY UP" in html
    assert "DAY QUALITY" in html
    assert "OPEN TYPE" in html
    assert "INSIDE DAY" in html
    assert "BALANCE STATUS" in html

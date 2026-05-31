"""Volatility State panel and engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.engines.volatility_engine import (
    VolatilityEngine,
    VolatilityState,
    compute_atr,
    true_range,
)
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.ui.panels.volatility_state import render_volatility_panel


def _bars(count: int = 20, *, base: float = 5900.0, spread: float = 4.0) -> list[Bar]:
    bars: list[Bar] = []
    start = datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc)
    for i in range(count):
        o = base + i * 0.25
        bars.append(
            Bar(
                start + timedelta(minutes=5 * i),
                o,
                o + spread,
                o - spread * 0.5,
                o + spread * 0.25,
                1000.0,
            )
        )
    return bars


def _daily_bars(count: int = 30) -> list[Bar]:
    bars: list[Bar] = []
    start = datetime(2025, 4, 1, tzinfo=timezone.utc)
    for i in range(count):
        o = 5800.0 + i * 2
        bars.append(
            Bar(
                start + timedelta(days=i),
                o,
                o + 50,
                o - 45,
                o + 10,
                50000.0,
            )
        )
    return bars


def test_true_range_formula() -> None:
    prev_close = 102.0
    bar = Bar(datetime.now(timezone.utc), 102.0, 108.0, 100.0, 106.0, 1000.0)
    assert true_range(bar, prev_close) == 8.0


def test_compute_atr_requires_fourteen_periods() -> None:
    assert compute_atr(_bars(10)) is None
    assert compute_atr(_bars(20)) is not None


def test_compute_atr_wilder_smoothing() -> None:
    bars: list[Bar] = []
    start = datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc)
    close = 100.0
    for i in range(20):
        bars.append(
            Bar(
                start + timedelta(minutes=i),
                close,
                close + 2.0,
                close - 1.0,
                close + 1.0,
                1000.0,
            )
        )
        close += 1.0
    atr = compute_atr(bars, 14)
    assert atr is not None
    assert 2.0 <= atr <= 4.0


def test_atr_uses_selected_timeframe_bars() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    bars_5m = _bars(20, spread=5.0)
    bars_15m = _bars(20, spread=2.0)
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        bars=bars_5m,
        htf_bars={"5m": bars_5m, "15m": bars_15m},
    )
    result_5m = VolatilityEngine().analyze(snap, meta, timeframe="5m")
    result_15m = VolatilityEngine().analyze(snap, meta, timeframe="15m")
    assert result_5m.atr_timeframe == "5m"
    assert result_15m.atr_timeframe == "15m"
    assert result_5m.atr_14 != result_15m.atr_14


def test_todays_range_uses_session_high_low_only() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        session_high=5912.0,
        session_low=5853.75,
        bars=_bars(20),
        htf_bars={"5m": _bars(20), "Daily": _daily_bars(30)},
    )
    result = VolatilityEngine().analyze(snap, meta, timeframe="5m")
    assert result.todays_range == 58.25


def test_missing_session_range_is_na() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        bars=_bars(20),
        htf_bars={"5m": _bars(20), "Daily": _daily_bars(30)},
    )
    result = VolatilityEngine().analyze(snap, meta, timeframe="5m")
    assert result.todays_range is None
    assert result.range_completion_pct is None
    assert result.vs_30d_avg_pct is None


def test_range_completion_uses_prior_day_or_30d_avg() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        pdh=5922.5,
        pdl=5864.25,
        session_high=5912.0,
        session_low=5853.75,
        bars=_bars(20),
        htf_bars={"5m": _bars(20), "Daily": _daily_bars(30)},
    )
    result = VolatilityEngine().analyze(snap, meta, timeframe="5m")
    assert result.expected_range == 58.25
    assert result.range_completion_pct == 100.0


def test_vs_30d_uses_today_range_only() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        session_high=5912.0,
        session_low=5853.75,
        bars=_bars(20),
        htf_bars={"5m": _bars(20), "Daily": _daily_bars(30)},
    )
    result = VolatilityEngine().analyze(snap, meta, timeframe="5m")
    assert result.vs_30d_avg_pct is not None
    assert result.vs_30d_avg_pct < 0


def test_volatility_state_thresholds() -> None:
    assert (
        VolatilityEngine().analyze(
            _snap(session_high=5912.0, session_low=5853.75, pdh=5922.5, pdl=5864.25),
            InstrumentRegistry.from_yaml().get("ES"),
            timeframe="5m",
        ).volatility_state
        == VolatilityState.EXTREME
    )
    assert (
        VolatilityEngine().analyze(
            _snap(session_high=5913.0, session_low=5863.0, pdh=5922.5, pdl=5864.25),
            InstrumentRegistry.from_yaml().get("ES"),
            timeframe="5m",
        ).volatility_state
        == VolatilityState.HIGH
    )
    assert (
        VolatilityEngine().analyze(
            _snap(session_high=5820.0, session_low=5800.0),
            InstrumentRegistry.from_yaml().get("ES"),
            timeframe="5m",
        ).volatility_state
        == VolatilityState.LOW
    )


def _snap(**kwargs) -> MarketSnapshot:
    defaults = {
        "symbol": "ES",
        "timeframe": "5m",
        "current_price": 5910.0,
        "bars": _bars(20),
        "htf_bars": {"5m": _bars(20), "Daily": _daily_bars(30)},
    }
    defaults.update(kwargs)
    return MarketSnapshot(**defaults)


def test_volatility_panel_renders_timeframe_label() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        pdh=5922.5,
        pdl=5864.25,
        session_high=5912.0,
        session_low=5853.75,
        bars=_bars(20),
        htf_bars={"5m": _bars(20), "Daily": _daily_bars(30)},
    )
    result = VolatilityEngine().analyze(snap, meta, timeframe="5m")
    html = render_volatility_panel(result)

    assert "vol-panel" in html
    assert "ATR (14) 5m" in html
    assert "TODAY" in html and "RANGE" in html
    assert "RANGE COMPLETION" in html
    assert "VS 30D AVG" in html
    assert "VOLATILITY STATE" in html
    assert result.volatility_state.value in html

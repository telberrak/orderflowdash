"""Chart builder tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot, Tick
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.ui.charts import (
    build_price_chart,
    latest_trade_price,
    sync_forming_bar,
    vwap_for_display_bars,
    vwap_series,
)
from orderflowdash.ui.panels.chart import CHART_SHELL_HTML, build_chart_payload


def _bars(n: int = 5, start: float = 5900.0) -> list[Bar]:
    bars: list[Bar] = []
    for i in range(n):
        p = start + i * 0.25
        bars.append(
            Bar(
                timestamp=datetime(2025, 6, 2, 5, i * 5, tzinfo=timezone.utc),
                open=p,
                high=p + 0.5,
                low=p - 0.25,
                close=p + 0.25,
                volume=1000 + i * 100,
            )
        )
    return bars


def test_vwap_series_uses_typical_price() -> None:
    bars = _bars(3)
    series = vwap_series(bars)
    assert len(series) == 3
    typical = (bars[0].high + bars[0].low + bars[0].close) / 3.0
    assert series[0] == typical


def test_vwap_for_display_keeps_session_start() -> None:
    bars = _bars(10)
    display = bars[-3:]
    display_vwap = vwap_for_display_bars(bars, display)
    full_vwap = vwap_series(bars)
    assert display_vwap[0] == full_vwap[-3]
    assert display_vwap[-1] == full_vwap[-1]


def test_latest_trade_price_prefers_ticks() -> None:
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        recent_ticks=[Tick(datetime.now(timezone.utc), 5902.5, 1.0, "buy")],
    )
    assert latest_trade_price(snap) == 5902.5


def test_sync_forming_bar_updates_close_to_latest_trade() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    bars = _bars(3)
    updated = sync_forming_bar(bars, 5905.0, meta)
    assert updated[-1].close == meta.round_to_tick(5905.0)
    assert updated[-1].high >= updated[-1].close
    assert updated[-1].low <= updated[-1].close


def test_build_price_chart_candlestick_and_tick_axis() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    bars = _bars(4)
    fig = build_price_chart(
        bars,
        tick_size=meta.tick_size,
        poc=5901.0,
        vah=5904.0,
        val=5897.0,
        onh=5909.25,
        onl=5893.25,
        pdh=5922.5,
        pdl=5885.29,
        session_high=5908.0,
        session_low=5890.0,
        current_price=5901.75,
    )
    assert len(fig.data) >= 2
    assert fig.layout.yaxis.side == "right"
    assert fig.layout.yaxis.dtick == meta.tick_size


def test_build_price_chart_skips_invalid_levels() -> None:
    bars = _bars(4)
    fig = build_price_chart(
        bars,
        poc=float("nan"),
        vah=None,
        onh=5910.0,
        current_price=5901.0,
    )
    layout_str = str(fig.layout)
    assert "nan" not in layout_str.lower()


def test_build_chart_payload_includes_session_and_mode() -> None:
    registry = InstrumentRegistry.from_yaml()
    meta = registry.get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5901.75,
        bars=_bars(4),
        poc=5898.76,
        vah=5904.0,
        val=5897.0,
        onh=5909.25,
        onl=5893.25,
        pdl=5885.29,
        session_high=5908.0,
        session_low=5890.0,
        recent_ticks=[Tick(datetime.now(timezone.utc), 5902.0, 2.0, "buy")],
    )
    payload = build_chart_payload(
        snap,
        meta,
        "5m",
        session="NY OPEN",
        data_mode="SIMULATION",
    )
    assert payload["chart_key"] == "ES:5m:NY OPEN:SIMULATION"
    assert payload["symbol_label"] == "ES · 5m · NY OPEN · SIMULATION"
    assert payload["latest_price"] == meta.round_to_tick(5902.0)
    assert "C: 5902.00" in payload["ohlc"]
    assert "data" in payload["figure"]
    assert "layout" in payload["figure"]


def test_chart_shell_has_plot_div() -> None:
    assert "ofdash-price-chart" in CHART_SHELL_HTML
    assert "chart-subhead" in CHART_SHELL_HTML

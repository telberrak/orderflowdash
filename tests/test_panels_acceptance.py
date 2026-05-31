"""Acceptance / Rejection panel tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import Bar, MarketSnapshot
from orderflowdash.engines.acceptance_engine import AcceptanceEngine
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.ui.panels.acceptance import render_acceptance_panel


def _bars_hold_above_vwap() -> list[Bar]:
    vwap = 5900.0
    return [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5899.0, 5901.0, 5898.0, vwap + 0.5, 1000.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), vwap + 0.5, vwap + 2.0, vwap + 0.25, vwap + 1.0, 1000.0),
        Bar(datetime(2025, 6, 2, 14, 10, tzinfo=timezone.utc), vwap + 1.0, vwap + 3.0, vwap + 0.75, vwap + 2.0, 1000.0),
    ]


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5902.0,
        vwap=5900.0,
        vah=5904.00,
        val=5896.00,
        onh=5909.25,
        onl=5893.25,
        pdh=5922.50,
        pdl=5885.25,
        session_high=5905.0,
        session_low=5892.0,
        bars=_bars_hold_above_vwap(),
    )


def test_acceptance_panel_renders_sections() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = AcceptanceEngine().analyze(_snapshot(), meta)
    html = render_acceptance_panel(result)

    assert "accept-panel" in html
    assert "NaN" not in html
    assert "ABOVE VWAP" in html and "ACCEPTED" in html
    assert "ABOVE VAH" in html
    assert "BELOW VAL" in html
    assert "AT ONH" in html
    assert "AT PDH" in html
    assert "AT SESSION HIGH" in html
    assert "LATEST BREAK" in html and "FAILED AUCTION" in html
    assert "REJECTION LEVEL" in html


def test_acceptance_panel_shows_rejection_footer() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snapshot()
    snap.bars = [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5899.0, 5902.0, 5898.0, 5901.0, 1000.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5901.0, 5903.0, 5900.0, 5902.0, 1000.0),
        Bar(datetime(2025, 6, 2, 14, 10, tzinfo=timezone.utc), 5902.0, 5902.5, 5898.0, 5899.0, 1000.0),
    ]
    snap.current_price = 5899.0
    snap.vwap = 5900.0
    result = AcceptanceEngine().analyze(snap, meta)
    html = render_acceptance_panel(result)

    assert "REJECTED" in html
    assert "VWAP" in html
    assert result.rejection_level == "VWAP"

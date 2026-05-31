"""HTF Bias panel tests."""

from __future__ import annotations

from orderflowdash.data.market_state import Bias
from orderflowdash.engines.market_structure_engine import MarketStructureResult, TimeframeBias
from orderflowdash.ui.panels.htf import render_htf_panel, _score_display


def _structure() -> MarketStructureResult:
    return MarketStructureResult(
        timeframe_biases=[
            TimeframeBias("Daily", Bias.BULLISH, 40.0),
            TimeframeBias("4H", Bias.BULLISH, 35.0),
            TimeframeBias("1H", Bias.PULLBACK, 5.0),
            TimeframeBias("15m", Bias.BULLISH, 30.0),
            TimeframeBias("5m", Bias.BULLISH, 28.0),
        ],
        bias_score=58.0,
    )


def test_htf_panel_renders_table_and_score() -> None:
    html = render_htf_panel(_structure())

    assert "htf-panel" in html
    assert "TIMEFRAME" in html and "TREND" in html and "BIAS" in html
    assert "DAILY" in html and "15M" in html and "5M" in html
    assert "BULLISH" in html and "PULLBACK" in html
    assert "↑" in html and "→" in html
    assert "BIAS SCORE" in html
    assert "/50" in html


def test_htf_panel_renders_na_for_missing_data() -> None:
    html = render_htf_panel(
        MarketStructureResult(
            timeframe_biases=[
                TimeframeBias("Daily", Bias.BULLISH, 40.0, data_available=True),
                TimeframeBias("4H", Bias.NEUTRAL, 0.0, data_available=False),
            ],
            bias_score=65.0,
        )
    )

    assert "N/A" in html
    assert "BULLISH" in html


def test_score_display_handles_missing_score() -> None:
    txt, cls = _score_display(None)
    assert txt == "N/A"
    assert cls == "neutral"


def test_score_display_maps_to_fifty_scale() -> None:
    txt, cls = _score_display(58.0)
    assert txt == "29/50"
    assert cls == "score-warn"

    txt_bull, cls_bull = _score_display(70.0)
    assert txt_bull == "35/50"
    assert cls_bull == "bull"

    txt_bear, cls_bear = _score_display(30.0)
    assert txt_bear == "15/50"
    assert cls_bear == "bear"

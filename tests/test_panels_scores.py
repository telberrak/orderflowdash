"""Scores panel tests."""

from __future__ import annotations

from orderflowdash.models.trade_decision import MarketBias, TradeDecision, TradeReadiness, TradeState
from orderflowdash.ui.panels.scores import render_scores_panel


def test_scores_panel_renders_rows_and_state() -> None:
    from orderflowdash.models.trade_decision import Decision

    decision = TradeDecision(
        decision=Decision.WAIT,
        trade_state=TradeState.LONG_SETUP_FORMING,
        confidence=72.0,
        long_score=72.0,
        short_score=8.0,
        market_bias=MarketBias.BULLISH,
        long_edge_band="DEVELOPING",
        short_edge_band="NO EDGE",
        trade_readiness=TradeReadiness(67.0, "long", label="Developing"),
    )
    html = render_scores_panel(decision)

    assert "scores-panel" in html
    assert "LONG SCORE" in html and "72 / 100" in html
    assert "LONG EDGE" in html and "DEVELOPING" in html
    assert "LONG SETUP FORMING" in html
    assert "BULLISH BIAS" in html


def test_scores_panel_neutral_state() -> None:
    from orderflowdash.models.trade_decision import Decision

    decision = TradeDecision(
        decision=Decision.WAIT,
        trade_state=TradeState.NEUTRAL,
        confidence=40.0,
        long_score=45.0,
        short_score=42.0,
        market_bias=MarketBias.NEUTRAL,
        trade_readiness=TradeReadiness(50.0, "neutral", label="Weak"),
    )
    html = render_scores_panel(decision)

    assert "NEUTRAL" in html
    assert "TRADE READINESS" in html

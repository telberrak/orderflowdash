"""Final Decision panel tests."""

from __future__ import annotations

from datetime import datetime, timezone

from orderflowdash.data.market_state import (
    AcceptanceState,
    Bar,
    BehaviourState,
    ControlState,
    MarketSnapshot,
    ValuePosition,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.trade_decision import (
    ChecklistItem,
    Decision,
    MarketBias,
    TradeDecision,
    TradePlan,
    TradeReadiness,
    TradeState,
)
from orderflowdash.ui.panels.decision_panel import render_decision_panel


def _bars() -> list[Bar]:
    return [
        Bar(datetime(2025, 6, 2, 14, 0, tzinfo=timezone.utc), 5900.0, 5909.5, 5899.0, 5901.0, 1000.0),
        Bar(datetime(2025, 6, 2, 14, 5, tzinfo=timezone.utc), 5901.0, 5902.0, 5900.0, 5901.75, 800.0),
    ]


def _snapshot() -> MarketSnapshot:
    return MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5901.75,
        onh=5909.25,
        pdh=5922.50,
        bars=_bars(),
    )


def _bundle() -> AnalysisBundle:
    long_score = 72.0
    short_score = 21.0
    return AnalysisBundle(
        auction=AuctionMapResult(
            current_price=5901.75,
            levels=[],
            value_position=ValuePosition.INSIDE_VALUE,
            vwap_position=None,
            nearest_support=None,
            nearest_resistance=None,
            summary="",
        ),
        structure=MarketStructureResult(bias_score=55.0),
        orderflow=OrderFlowMetrics(
            buy_volume=1000,
            sell_volume=400,
            delta=600,
            cumulative_delta=2000,
            trade_count=100,
            avg_trade_size=5.0,
            buyer_control_pct=71.0,
            seller_control_pct=29.0,
            control_state=ControlState.STRONG_BUYERS,
            control_score=70.0,
            summary="",
        ),
        behaviour=BehaviourResult(
            behaviour=BehaviourState.INITIATIVE_BUYING,
            acceptance=AcceptanceState.NONE,
            effort=0.84,
            result=0.42,
            summary="",
            initiative_score=35.0,
        ),
        liquidity=LiquidityResult(upside=[], downside=[], nearest_upside=None, nearest_downside=None, summary=""),
        rr_long=RiskRewardResult(plan=TradePlan(rr_ratio=1.8), direction="long", valid=False, summary=""),
        rr_short=RiskRewardResult(plan=TradePlan(), direction="short", valid=False, summary=""),
        decision=TradeDecision(
            decision=Decision.WAIT,
            trade_state=TradeState.LONG_SETUP_FORMING,
            confidence=72.0,
            long_score=long_score,
            short_score=short_score,
            wait_score=58.0,
            market_bias=MarketBias.BULLISH,
            trade_readiness=TradeReadiness(67.0, "long", label="Developing"),
            major_blockers=["Long score below tradeable threshold"],
            to_become_long=[
                ChecklistItem("Hold above VWAP", True),
                ChecklistItem("Long score > 75", False),
            ],
            to_become_short=[ChecklistItem("Initiative selling", False)],
            reasons=["BULLISH BIAS"],
            warnings=[],
        ),
    )


def test_decision_panel_renders_verdict_and_blockers() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    html = render_decision_panel(_bundle(), _snapshot(), meta)

    assert "fd-panel" in html
    assert "TRADE STATE" in html
    assert "MARKET BIAS" in html
    assert "READINESS" in html
    assert "LONG SETUP FORMING" in html
    assert "BULLISH BIAS" in html
    assert "67/100" in html
    assert "Developing" in html
    assert "fd-bullet" in html
    assert "TO BECOME LONG" in html
    assert "MAJOR BLOCKERS" in html
    assert "Long score below tradeable threshold" in html
    assert "Hold above VWAP" in html

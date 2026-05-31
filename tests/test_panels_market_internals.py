"""Market Internals panel and engine tests."""

from __future__ import annotations

from orderflowdash.data.market_state import AcceptanceState, BehaviourState, ControlState, MarketSnapshot
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_internals_engine import InternalsBias, MarketInternalsEngine
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.market_internals_feed import MarketInternalsFeed
from orderflowdash.models.trade_decision import Decision, TradeDecision, TradePlan
from orderflowdash.ui.panels.market_internals import render_market_internals_panel


def _bundle(bias_score: float = 68.0, buyer_pct: float = 72.0) -> AnalysisBundle:
    return AnalysisBundle(
        auction=AuctionMapResult(
            current_price=5900.0,
            levels=[],
            value_position=None,
            vwap_position=None,
            nearest_support=None,
            nearest_resistance=None,
            summary="",
        ),
        structure=MarketStructureResult(bias_score=bias_score),
        orderflow=OrderFlowMetrics(
            buy_volume=1200,
            sell_volume=400,
            delta=800,
            cumulative_delta=2000,
            trade_count=100,
            avg_trade_size=5.0,
            buyer_control_pct=buyer_pct,
            seller_control_pct=100 - buyer_pct,
            control_state=ControlState.STRONG_BUYERS,
            control_score=72.0,
            summary="",
        ),
        behaviour=BehaviourResult(
            behaviour=BehaviourState.NEUTRAL,
            acceptance=AcceptanceState.NONE,
            effort=0.5,
            result=0.4,
            summary="",
            initiative_score=30.0,
        ),
        liquidity=LiquidityResult(upside=[], downside=[], nearest_upside=None, nearest_downside=None, summary=""),
        rr_long=RiskRewardResult(plan=TradePlan(), direction="long", valid=False, summary=""),
        rr_short=RiskRewardResult(plan=TradePlan(), direction="short", valid=False, summary=""),
        decision=TradeDecision(
            decision=Decision.WAIT,
            confidence=50.0,
            long_score=60.0,
            short_score=30.0,
        ),
    )


def test_market_internals_simulation_metrics() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        data_source="simulation",
    )
    result = MarketInternalsEngine().analyze(
        snap, _bundle(), meta, data_mode=DataMode.SIMULATION
    )

    assert result.simulated is True
    assert result.equity.value is not None
    assert result.vix.value is not None
    assert result.tick_metric.value is not None
    assert result.add_metric.value is not None
    assert result.internals_bias == InternalsBias.BULLISH
    assert result.confirmation_count >= 4


def test_market_internals_live_shows_na_metrics() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        data_source="ibkr",
    )
    result = MarketInternalsEngine().analyze(snap, _bundle(), meta, data_mode=DataMode.LIVE)

    assert result.simulated is False
    assert result.equity.value is None
    assert result.vix.value is None
    assert result.tick_metric.value is None
    assert result.add_metric.value is None
    assert result.internals_bias == InternalsBias.NEUTRAL


def test_market_internals_live_uses_attached_feed() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        data_source="ibkr",
        internals_feed=MarketInternalsFeed(
            spy_pct=0.45,
            vix_pct=-1.2,
            tick=350,
            add=900,
            sector_breadth_pct=0.2,
            source="live",
        ),
    )
    result = MarketInternalsEngine().analyze(snap, _bundle(), meta, data_mode=DataMode.LIVE)

    assert result.equity.value == 0.45
    assert result.internals_bias == InternalsBias.BULLISH
    assert result.simulated is False


def test_market_internals_replayed_feed_in_simulation() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        data_source="simulation",
        internals_feed=MarketInternalsFeed(
            spy_pct=-0.35,
            vix_pct=0.8,
            tick=-120,
            add=-300,
            sector_breadth_pct=-0.1,
            source="replayed",
        ),
    )
    result = MarketInternalsEngine().analyze(
        snap, _bundle(), meta, data_mode=DataMode.SIMULATION
    )

    assert result.replayed is True
    assert result.simulated is False
    assert result.internals_bias == InternalsBias.BEARISH


def test_market_internals_nq_uses_qqq_label() -> None:
    meta = InstrumentRegistry.from_yaml().get("NQ")
    snap = MarketSnapshot(
        symbol="NQ",
        timeframe="5m",
        current_price=21000.0,
        data_source="simulation",
    )
    result = MarketInternalsEngine().analyze(
        snap, _bundle(), meta, data_mode=DataMode.SIMULATION
    )

    assert result.equity_label == "QQQ"
    assert result.confirmation_count >= 6


def test_market_internals_panel_renders_rows() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5900.0,
        data_source="simulation",
    )
    result = MarketInternalsEngine().analyze(
        snap, _bundle(), meta, data_mode=DataMode.SIMULATION
    )
    html = render_market_internals_panel(result)

    assert "mkt-panel" in html
    assert "SPY" in html
    assert "VIX" in html
    assert "TICK" in html
    assert "ADD" in html
    assert "INTERNALS BIAS" in html
    assert "BULLISH" in html
    assert "SIM" in html
    assert "SIMULATED DATA" in html
    assert "mkt-bias-row" in html

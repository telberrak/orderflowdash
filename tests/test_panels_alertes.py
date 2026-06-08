"""ALERTES panel and alert log engine tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from orderflowdash.data.market_state import (
    AcceptanceState,
    BehaviourState,
    ControlState,
    MarketSnapshot,
)
from orderflowdash.engines.absorption_exhaustion_engine import BehaviourResult
from orderflowdash.engines.alert_log_engine import AlertLogEngine
from orderflowdash.engines.auction_levels_engine import AuctionMapResult
from orderflowdash.engines.liquidity_engine import LiquidityResult
from orderflowdash.engines.market_structure_engine import MarketStructureResult
from orderflowdash.engines.orderflow_metrics_engine import OrderFlowMetrics
from orderflowdash.engines.pipeline import AnalysisBundle
from orderflowdash.engines.risk_reward_engine import RiskRewardResult
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.trade_decision import Decision, TradeDecision, TradePlan
from orderflowdash.ui.panels.alertes import render_alertes_panel


def _bundle(**overrides) -> AnalysisBundle:
    defaults = dict(
        auction=AuctionMapResult(
            current_price=5908.0,
            levels=[],
            value_position=None,
            vwap_position=None,
            nearest_support=None,
            nearest_resistance=None,
            summary="",
        ),
        structure=MarketStructureResult(bias_score=62.0),
        orderflow=OrderFlowMetrics(
            buy_volume=1200,
            sell_volume=400,
            delta=800,
            cumulative_delta=2000,
            trade_count=100,
            avg_trade_size=5.0,
            buyer_control_pct=75.0,
            seller_control_pct=25.0,
            control_state=ControlState.STRONG_BUYERS,
            control_score=72.0,
            summary="",
        ),
        behaviour=BehaviourResult(
            behaviour=BehaviourState.NEUTRAL,
            acceptance=AcceptanceState.NONE,
            effort=0.30,
            result=0.50,
            summary="",
            initiative_score=0.0,
        ),
        liquidity=LiquidityResult(
            upside=[], downside=[], nearest_upside=None, nearest_downside=None, summary=""
        ),
        rr_long=RiskRewardResult(plan=TradePlan(rr_ratio=2.5), direction="long", valid=True, summary=""),
        rr_short=RiskRewardResult(plan=TradePlan(rr_ratio=2.5), direction="short", valid=True, summary=""),
        decision=TradeDecision(
            decision=Decision.WAIT,
            confidence=50.0,
            long_score=60.0,
            short_score=30.0,
            reasons=[],
            warnings=[],
        ),
    )
    defaults.update(overrides)
    return AnalysisBundle(**defaults)


def _snap(**kwargs) -> MarketSnapshot:
    base = dict(
        symbol="ES",
        timeframe="5m",
        current_price=5908.0,
        timestamp=datetime(2025, 6, 2, 13, 42, 10, tzinfo=timezone.utc),
        onh=5909.25,
        vwap=5900.0,
        bars=[],
        delta=0,
        connected=True,
    )
    base.update(kwargs)
    return MarketSnapshot(**base)


def test_initiative_alert_fires_once_on_state_change() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(current_price=5880.0, onh=5909.25)

    bundle_neutral = _bundle()
    assert engine.analyze(snap, bundle_neutral, meta) == []

    bundle_buy = _bundle(
        behaviour=BehaviourResult(
            behaviour=BehaviourState.INITIATIVE_BUYING,
            acceptance=AcceptanceState.NONE,
            effort=0.72,
            result=0.22,
            summary="",
            initiative_score=40.0,
        )
    )
    entries = engine.analyze(snap, bundle_buy, meta)
    assert len(entries) == 1
    assert entries[0].severity == "INFO"
    assert entries[0].category == "ORDER FLOW"
    assert "Initiative buying" in entries[0].message

    repeat = engine.analyze(snap, bundle_buy, meta)
    assert repeat == entries


def test_liquidity_approach_within_20_ticks() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(current_price=5909.0, onh=5909.25)

    entries = engine.analyze(snap, _bundle(), meta)
    liq = [e for e in entries if e.category == "LIQUIDITY" and "ONH" in e.message]
    assert len(liq) == 1
    assert liq[0].severity == "INFO"


def test_absorption_alert_conditions() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(delta=500)
    bundle = _bundle(
        behaviour=BehaviourResult(
            behaviour=BehaviourState.SELLER_ABSORPTION,
            acceptance=AcceptanceState.NONE,
            effort=0.72,
            result=0.20,
            summary="",
            initiative_score=0.0,
            result_score=5.0,
        )
    )
    entries = engine.analyze(snap, bundle, meta)
    assert any("Seller absorption detected" in e.message for e in entries)
    assert any(e.severity == "WARN" and e.category == "ORDER FLOW" for e in entries)


def test_buyer_absorption_alert_when_sellers_fail() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(delta=-500)
    bundle = _bundle(
        behaviour=BehaviourResult(
            behaviour=BehaviourState.STRONG_BUYER_ABSORPTION,
            acceptance=AcceptanceState.NONE,
            effort=0.78,
            result=0.35,
            summary="",
            initiative_score=-40.0,
            result_score=-35.0,
        )
    )
    entries = engine.analyze(snap, bundle, meta)
    assert any("Buyer absorption detected" in e.message for e in entries)


def test_poor_rr_warn() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap()
    bundle = _bundle(
        rr_long=RiskRewardResult(plan=TradePlan(rr_ratio=1.5), direction="long", valid=False, summary=""),
    )
    entries = engine.analyze(snap, bundle, meta)
    assert any(e.message == "Long setup RR below threshold." for e in entries)


def test_setup_alert_critical() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap()
    bundle = _bundle(
        decision=TradeDecision(
            decision=Decision.LONG,
            confidence=80.0,
            long_score=80.0,
            short_score=20.0,
            reasons=[],
            warnings=[],
        ),
        rr_long=RiskRewardResult(plan=TradePlan(rr_ratio=2.5), direction="long", valid=True, summary=""),
    )
    entries = engine.analyze(snap, bundle, meta)
    assert any("LONG setup" in e.message and e.severity == "CRITICAL" for e in entries)


def test_duplicate_suppression_within_60_seconds() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(current_price=5909.0, onh=5909.25)

    first = engine.analyze(snap, _bundle(), meta)
    assert len(first) >= 1

    engine.analyze(snap, _bundle(), meta)
    engine.analyze(snap, _bundle(), meta)
    assert len(engine.analyze(snap, _bundle(), meta)) == len(first)


def test_realert_after_inactive_then_active() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    base = datetime(2025, 6, 2, 13, 42, 10, tzinfo=timezone.utc)

    near = _snap(current_price=5909.0, onh=5909.25, timestamp=base)
    far = _snap(current_price=5880.0, onh=5909.25, timestamp=base + timedelta(seconds=30))
    near_again = _snap(current_price=5909.0, onh=5909.25, timestamp=base + timedelta(seconds=90))

    engine.analyze(near, _bundle(), meta)
    engine.analyze(far, _bundle(), meta)
    entries = engine.analyze(near_again, _bundle(), meta)
    liq = [e for e in entries if "approaching ONH" in e.message]
    assert len(liq) >= 2


def test_simulation_timestamp_format() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(current_price=5909.0, onh=5909.25)
    entries = engine.analyze(snap, _bundle(), meta, data_mode=DataMode.SIMULATION)
    assert entries[0].simulation is True
    assert "2025-06-02" in entries[0].time_label()
    assert entries[0].time_label().endswith("ET")


def test_live_timestamp_format() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(current_price=5909.0, onh=5909.25)
    entries = engine.analyze(snap, _bundle(), meta, data_mode=DataMode.LIVE)
    label = entries[0].time_label()
    assert "2025-" not in label
    assert label.endswith("ET")


def test_feed_failure_in_live_mode() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    snap = _snap(connected=False)
    entries = engine.analyze(snap, _bundle(), meta, data_mode=DataMode.LIVE)
    assert any(e.category == "SYSTEM" and e.severity == "CRITICAL" for e in entries)


def test_max_ten_alerts_newest_first() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    engine = AlertLogEngine()
    base = datetime(2025, 6, 2, 13, 0, 0, tzinfo=timezone.utc)

    for i in range(12):
        snap = _snap(
            timestamp=base + timedelta(minutes=i),
            current_price=5880.0 + i,
            onh=5909.25,
        )
        bundle = _bundle(
            behaviour=BehaviourResult(
                behaviour=BehaviourState.INITIATIVE_BUYING if i % 2 == 0 else BehaviourState.INITIATIVE_SELLING,
                acceptance=AcceptanceState.NONE,
                effort=0.72,
                result=0.22,
                summary="",
                initiative_score=40.0,
            )
        )
        engine.analyze(snap, bundle, meta)

    visible = engine.analyze(
        _snap(timestamp=base + timedelta(minutes=12), current_price=5892.0, onh=5909.25),
        _bundle(),
        meta,
    )
    assert len(visible) <= 10
    if len(visible) >= 2:
        assert visible[0].timestamp >= visible[1].timestamp


def test_alertes_panel_renders_category_and_severity() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    snap = _snap(current_price=5909.0, onh=5909.25)
    entries = AlertLogEngine().analyze(snap, _bundle(), meta)
    html = render_alertes_panel(entries)

    assert "alt-panel" in html
    assert "[INFO]" in html or "[WARN]" in html or "[CRITICAL]" in html
    assert "[LIQUIDITY]" in html or "[ORDER FLOW]" in html


def test_alertes_panel_empty_state() -> None:
    html = render_alertes_panel([])
    assert "No active alerts" in html

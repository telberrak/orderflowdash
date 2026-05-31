from datetime import datetime, timezone

import pytest

from orderflowdash.alerts.alert_service import AlertService
from orderflowdash.data.market_state import Bar, Tick
from orderflowdash.data.session_store import SessionStore
from orderflowdash.data.tick_processor import TickProcessor
from orderflowdash.engines.volume_profile_engine import VolumeProfileEngine
from orderflowdash.models.trade_decision import Alert, AlertType, Decision, TradeDecision


def _bars(prices: list[float], volume: float = 1000.0) -> list[Bar]:
    bars = []
    for i, p in enumerate(prices):
        bars.append(
            Bar(
                timestamp=datetime(2025, 1, 1, 10, i, tzinfo=timezone.utc),
                open=p,
                high=p + 0.25,
                low=p - 0.25,
                close=p,
                volume=volume,
            )
        )
    return bars


def test_volume_profile_poc_and_value_area() -> None:
    engine = VolumeProfileEngine(value_area_pct=0.70)
    prices = [100.0] * 5 + [101.0] * 10 + [102.0] * 3
    result = engine.from_bars(_bars(prices), tick_size=0.25)
    assert result is not None
    assert 100.0 <= result.poc <= 101.25
    assert result.val <= result.poc <= result.vah
    assert result.total_volume > 0


def test_volume_profile_hvn_lvn() -> None:
    engine = VolumeProfileEngine()
    prices = [100.0, 100.0, 101.0, 101.0, 101.0, 101.0, 102.0, 102.0]
    result = engine.from_bars(_bars(prices, volume=500), tick_size=0.25)
    assert result is not None
    assert 101.0 in result.hvn_levels


def test_tick_processor_classifies_at_bid_ask() -> None:
    proc = TickProcessor()
    proc.add_trade(datetime.now(timezone.utc), 100.25, 10, bid=100.0, ask=100.25)
    proc.add_trade(datetime.now(timezone.utc), 100.0, 5, bid=100.0, ask=100.25)
    metrics = proc.metrics()
    assert metrics.buy_volume == 10
    assert metrics.sell_volume == 5
    assert metrics.delta == 5
    assert metrics.trade_count == 2


def test_session_store_persists_levels(tmp_path) -> None:
    store = SessionStore(cache_dir=tmp_path)
    daily = [
        Bar(datetime(2025, 1, 1, tzinfo=timezone.utc), 100, 105, 99, 103, 50000),
        Bar(datetime(2025, 1, 2, tzinfo=timezone.utc), 103, 108, 102, 106, 60000),
    ]
    intraday = [
        Bar(datetime(2025, 1, 2, 8, 0, tzinfo=timezone.utc), 105, 106, 104, 105, 1000),
        Bar(datetime(2025, 1, 2, 10, 0, tzinfo=timezone.utc), 105, 107, 104, 106, 2000),
    ]
    levels = store.update_from_bars("ES", daily, intraday)
    assert levels.pdh == 105
    assert levels.pdl == 99
    assert levels.pdc == 103
    loaded = store.get("ES")
    assert loaded is not None
    assert loaded.pdh == 105


def test_alert_service_deduplication() -> None:
    from orderflowdash.settings import AlertSettings

    svc = AlertService(AlertSettings(enabled=True, cooldown_sec=300, sound=False, desktop=False))
    alert = Alert(alert_type=AlertType.ABSORPTION, message="Seller absorption", severity="warning")
    first = svc.process([alert], symbol="ES")
    second = svc.process([alert], symbol="ES")
    assert len(first) == 1
    assert len(second) == 0


def test_alert_service_decision_alert() -> None:
    from orderflowdash.models.trade_decision import TradePlan
    from orderflowdash.settings import AlertSettings

    svc = AlertService(AlertSettings(enabled=True, cooldown_sec=0, sound=False, desktop=False))
    decision = TradeDecision(
        decision=Decision.LONG,
        confidence=88,
        long_score=85,
        short_score=40,
        plan=TradePlan(rr_ratio=2.5),
    )
    delivered = svc.process([], decision, symbol="NQ")
    assert any("LONG" in a.message for a in delivered)


def test_alert_rules_filter_by_instrument() -> None:
    from orderflowdash.alerts.alert_rules import AlertRuleRegistry

    rules = AlertRuleRegistry.from_yaml()
    alerts = [
        Alert(alert_type=AlertType.POOR_RR, message="test", severity="warning"),
        Alert(alert_type=AlertType.ABSORPTION, message="absorption", severity="warning"),
    ]
    filtered = rules.filter_alerts("ES", alerts)
    types = {a.alert_type for a in filtered}
    assert AlertType.ABSORPTION in types
    assert AlertType.POOR_RR not in types


def test_tick_aggregator_persistence(tmp_path) -> None:
    from orderflowdash.data.tick_aggregator import SessionTickAggregator

    agg = SessionTickAggregator("ES", max_ticks=100, cache_dir=tmp_path)
    tick = Tick(datetime.now(timezone.utc), 5200.0, 5.0, "buy")
    agg.add(tick)
    assert len(agg) == 1

    reloaded = SessionTickAggregator("ES", max_ticks=100, cache_dir=tmp_path)
    assert len(reloaded) == 1
    assert reloaded.ticks()[0].price == 5200.0


def test_htf_bars_used_in_structure() -> None:
    from orderflowdash.data.data_provider import MockDataProvider
    from orderflowdash.engines.market_structure_engine import MarketStructureEngine
    from orderflowdash.models.instrument_metadata import InstrumentRegistry

    provider = MockDataProvider(InstrumentRegistry.from_yaml())
    snap = provider.generate_snapshot("ES", "5m")
    assert "Daily" in snap.htf_bars
    assert len(snap.htf_bars["Daily"]) > 0

    result = MarketStructureEngine().analyze(snap)
    assert len(result.timeframe_biases) == 5
    assert result.timeframe_biases[0].timeframe == "Daily"


def test_double_distribution_detection() -> None:
    from orderflowdash.data.market_state import MarketSnapshot
    from orderflowdash.engines.market_structure_engine import MarketStructureEngine

    snap = MarketSnapshot(
        symbol="ES",
        timeframe="5m",
        current_price=5200.0,
        session_high=5210.0,
        session_low=5190.0,
        hvn_levels=[5195.0, 5205.0],
        lvn_levels=[5200.0],
    )
    engine = MarketStructureEngine()
    assert engine._is_double_distribution(snap)

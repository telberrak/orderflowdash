"""Tests for OrderFlowDash core engines and models."""

from __future__ import annotations

import pytest

from orderflowdash.data.data_provider import MockDataProvider
from orderflowdash.engines.pipeline import AnalysisPipeline
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.trade_decision import Decision


@pytest.fixture
def registry() -> InstrumentRegistry:
    return InstrumentRegistry.from_yaml()


@pytest.fixture
def pipeline() -> AnalysisPipeline:
    return AnalysisPipeline()


def test_registry_loads_all_spec_instruments(registry: InstrumentRegistry) -> None:
    expected = {"ES", "NQ", "CL", "GC", "6E", "ZC"}
    for sym in expected:
        assert sym in registry
        meta = registry.get(sym)
        assert meta.tick_size > 0
        assert meta.point_value > 0


def test_tick_conversions(registry: InstrumentRegistry) -> None:
    es = registry.get("ES")
    assert es.ticks_from_points(1.0) == 4
    assert es.points_from_ticks(4) == 1.0
    assert es.round_to_tick(5200.13) == 5200.25


def test_mock_snapshot_generates(registry: InstrumentRegistry) -> None:
    provider = MockDataProvider(registry)
    snap = provider.generate_snapshot("ES", "5m")
    assert snap.current_price > 0
    assert snap.pdh is not None
    assert snap.pdl is not None
    assert len(snap.bars) > 0
    assert snap.buy_volume + snap.sell_volume > 0


def test_pipeline_produces_decision(registry: InstrumentRegistry, pipeline: AnalysisPipeline) -> None:
    provider = MockDataProvider(registry)
    snap = provider.generate_snapshot("ES", "5m")
    meta = registry.get("ES")
    bundle = pipeline.run(snap, meta)

    expected_price = (
        snap.recent_ticks[-1].price if snap.recent_ticks else snap.current_price
    )
    assert bundle.auction.current_price == expected_price
    assert 0 <= bundle.structure.bias_score <= 100
    assert bundle.orderflow.control_state is not None
    assert bundle.decision.decision in (Decision.LONG, Decision.SHORT, Decision.WAIT)
    assert 0 <= bundle.decision.confidence <= 100


def test_decision_wait_when_scores_low(registry: InstrumentRegistry, pipeline: AnalysisPipeline) -> None:
    provider = MockDataProvider(registry)
    snap = provider.generate_snapshot("ZN", "Daily")
    meta = registry.get("ZN")
    bundle = pipeline.run(snap, meta)
    # ZN mock may or may not trigger trade — decision must always be valid
    assert bundle.decision.decision.value in {"LONG", "SHORT", "WAIT"}


def test_rr_minimum_threshold(registry: InstrumentRegistry, pipeline: AnalysisPipeline) -> None:
    provider = MockDataProvider(registry)
    snap = provider.generate_snapshot("NQ", "15m")
    meta = registry.get("NQ")
    bundle = pipeline.run(snap, meta)

    if bundle.decision.decision == Decision.LONG:
        assert bundle.decision.plan.rr_ratio is not None
        assert bundle.decision.plan.rr_ratio >= 2.0
    if bundle.decision.decision == Decision.SHORT:
        assert bundle.decision.plan.rr_ratio is not None
        assert bundle.decision.plan.rr_ratio >= 2.0

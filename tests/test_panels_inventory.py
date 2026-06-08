"""Inventory (Futures) panel and engine tests."""

from __future__ import annotations

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.engines.inventory_engine import InventoryBias, InventoryEngine, InventoryRisk
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.models.overnight_session import OvernightSession
from orderflowdash.ui.panels.inventory_state import render_inventory_panel


def _overnight(**kwargs) -> OvernightSession:
    defaults = {
        "high": 5912.0,
        "low": 5888.0,
        "open": 5890.0,
        "close": 5908.0,
        "delta": 800.0,
        "buy_volume": 5000.0,
        "sell_volume": 2000.0,
    }
    defaults.update(kwargs)
    return OvernightSession(**defaults)


def _snapshot(**overrides: object) -> MarketSnapshot:
    base = dict(
        symbol="ES",
        timeframe="5m",
        current_price=5910.0,
        pdc=5895.0,
        vwap=5905.0,
        onh=5912.0,
        onl=5888.0,
        overnight_session=_overnight(),
    )
    base.update(overrides)
    return MarketSnapshot(**base)  # type: ignore[arg-type]


def test_long_pct_formula() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = InventoryEngine().analyze(_snapshot(), meta)

    assert result.data_available is True
    assert result.inventory_long_pct == 81
    assert result.inventory_bias == InventoryBias.LONG
    assert result.inventory_risk == InventoryRisk.HIGH


def test_inventory_bias_thresholds() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")

    long_result = InventoryEngine().analyze(
        _snapshot(
            current_price=5911.0,
            overnight_session=_overnight(delta=1500, buy_volume=7000, sell_volume=1000),
        ),
        meta,
    )
    assert long_result.inventory_bias == InventoryBias.LONG

    short_result = InventoryEngine().analyze(
        _snapshot(
            current_price=5889.0,
            overnight_session=_overnight(delta=-1200, buy_volume=1000, sell_volume=5000),
        ),
        meta,
    )
    assert short_result.inventory_bias == InventoryBias.SHORT


def test_inventory_risk_thresholds() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    high = InventoryEngine().analyze(_snapshot(), meta)
    assert high.inventory_risk == InventoryRisk.HIGH

    medium = InventoryEngine().analyze(
        _snapshot(
            current_price=5900.0,
            overnight_session=_overnight(delta=200, buy_volume=3000, sell_volume=2500),
        ),
        meta,
    )
    assert medium.inventory_risk in (InventoryRisk.MEDIUM, InventoryRisk.LOW)


def test_insufficient_data_when_overnight_flow_missing() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = InventoryEngine().analyze(
        _snapshot(
            overnight_session=OvernightSession(high=5912.0, low=5888.0, open=5890.0, close=5900.0)
        ),
        meta,
    )

    assert result.data_available is False
    assert result.overnight_inventory == "INSUFFICIENT DATA"
    assert result.inventory_bias is None
    assert result.inventory_risk is None
    assert result.likely_motive == "N/A"


def test_crowded_long_liquidation_motive() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = InventoryEngine().analyze(
        _snapshot(
            current_price=5904.0,
            vwap=5906.0,
            overnight_session=_overnight(delta=1500, buy_volume=7000, sell_volume=1000),
        ),
        meta,
    )

    assert result.inventory_long_pct is not None and result.inventory_long_pct >= 70
    assert result.likely_motive == "LONG LIQUIDATION / INVENTORY CORRECTION"


def test_neutral_motive_when_inventory_balanced() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = InventoryEngine().analyze(
        _snapshot(
            current_price=5905.5,
            pdc=5910.0,
            overnight_session=_overnight(delta=0.0, buy_volume=2500, sell_volume=2500),
        ),
        meta,
    )

    assert result.inventory_bias == InventoryBias.NEUTRAL
    assert result.likely_motive == "RANGE CONTINUATION"


def test_inventory_panel_renders_rows() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = InventoryEngine().analyze(_snapshot(), meta)
    html = render_inventory_panel(result)

    assert "inv-panel" in html
    assert "OVERNIGHT INVENTORY" in html
    assert "INVENTORY BIAS" in html
    assert "INVENTORY RISK" in html
    assert "LIKELY MOTIVE" in html
    assert result.inventory_bias.value in html


def test_inventory_panel_insufficient_data() -> None:
    meta = InstrumentRegistry.from_yaml().get("ES")
    result = InventoryEngine().analyze(
        _snapshot(overnight_session=None),
        meta,
    )
    html = render_inventory_panel(result)

    assert "INSUFFICIENT DATA" in html
    assert html.count("INSUFFICIENT DATA") >= 3

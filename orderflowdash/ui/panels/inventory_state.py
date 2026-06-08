"""Inventory (Futures) intel panel — overnight inventory, bias, risk, motive."""

from __future__ import annotations

from orderflowdash.engines.inventory_engine import InventoryBias, InventoryResult, InventoryRisk
from orderflowdash.ui import format as F


def _overnight_cls(result: InventoryResult) -> str:
    if not result.data_available:
        return "neutral"
    if result.extremity_pct >= 60:
        return "bear" if result.inventory_bias == InventoryBias.LONG else "bull"
    if result.extremity_pct >= 40:
        return "amber"
    return "neutral"


def _bias_cls(bias: InventoryBias | None) -> str:
    if bias == InventoryBias.LONG:
        return "bull"
    if bias == InventoryBias.SHORT:
        return "bear"
    return "neutral"


def _risk_cls(risk: InventoryRisk | None) -> str:
    if risk == InventoryRisk.HIGH:
        return "bear"
    if risk == InventoryRisk.MEDIUM:
        return "amber"
    return "info"


def _motive_cls(motive: str) -> str:
    if "CORRECTION" in motive or "LIQUIDATION" in motive or "COVERING" in motive:
        return "amber"
    if "BUILDING" in motive:
        return "info"
    return "neutral"


def _row(label: str, value: str, cls: str = "neutral") -> str:
    return (
        f'<div class="inv-row">'
        f"<span>{F.esc(label)}</span>"
        f'<span class="inv-val {cls}">{F.esc(value)}</span>'
        f"</div>"
    )


def render_inventory_panel(result: InventoryResult) -> str:
    if not result.data_available:
        insufficient = "INSUFFICIENT DATA"
        rows = [
            _row("OVERNIGHT INVENTORY", result.overnight_inventory, "neutral"),
            _row("INVENTORY BIAS", insufficient, "neutral"),
            _row("INVENTORY RISK", insufficient, "neutral"),
            _row("LIKELY MOTIVE", insufficient, "neutral"),
        ]
        return f'<div class="inv-panel">{"".join(rows)}</div>'

    rows = [
        _row("OVERNIGHT INVENTORY", result.overnight_inventory, _overnight_cls(result)),
        _row(
            "INVENTORY BIAS",
            result.inventory_bias.value if result.inventory_bias else F.NAN,
            _bias_cls(result.inventory_bias),
        ),
        _row(
            "INVENTORY RISK",
            result.inventory_risk.value if result.inventory_risk else F.NAN,
            _risk_cls(result.inventory_risk),
        ),
        _row("LIKELY MOTIVE", result.likely_motive, _motive_cls(result.likely_motive)),
    ]
    return f'<div class="inv-panel">{"".join(rows)}</div>'

"""Futures inventory engine — overnight positioning, bias, risk, motive."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.models.instrument_metadata import InstrumentMetadata
from orderflowdash.models.overnight_session import OvernightSession


class InventoryBias(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"
    NEUTRAL = "NEUTRAL"


class InventoryRisk(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass
class InventoryResult:
    overnight_inventory: str
    inventory_long_pct: int | None
    inventory_bias: InventoryBias | None
    inventory_risk: InventoryRisk | None
    likely_motive: str
    data_available: bool = True
    extremity_pct: int = 0


class InventoryEngine:
    """Overnight futures inventory from overnight session data only."""

    INSUFFICIENT = "INSUFFICIENT DATA"
    NA = "N/A"

    def analyze(
        self,
        snapshot: MarketSnapshot,
        meta: InstrumentMetadata,
    ) -> InventoryResult:
        del meta
        overnight = self._overnight_session(snapshot)
        if not self._has_sufficient_data(overnight):
            return InventoryResult(
                overnight_inventory=self.INSUFFICIENT,
                inventory_long_pct=None,
                inventory_bias=None,
                inventory_risk=None,
                likely_motive=self.NA,
                data_available=False,
            )

        assert overnight is not None
        long_pct = self._long_inventory_pct(snapshot, overnight)
        bias = self._inventory_bias(long_pct)
        risk = self._inventory_risk(long_pct)
        motive = self._likely_motive(long_pct, bias, snapshot, overnight)
        extremity = abs(long_pct - 50) * 2

        return InventoryResult(
            overnight_inventory=self._overnight_label(long_pct),
            inventory_long_pct=long_pct,
            inventory_bias=bias,
            inventory_risk=risk,
            likely_motive=motive,
            data_available=True,
            extremity_pct=int(round(extremity)),
        )

    def _overnight_session(self, snapshot: MarketSnapshot) -> OvernightSession | None:
        attached = snapshot.overnight_session
        if isinstance(attached, OvernightSession):
            return attached
        return None

    def _has_sufficient_data(self, overnight: OvernightSession | None) -> bool:
        if overnight is None:
            return False
        if not overnight.has_price_range():
            return False
        return overnight.has_flow_data()

    def _long_inventory_pct(
        self,
        snapshot: MarketSnapshot,
        overnight: OvernightSession,
    ) -> int:
        price = snapshot.current_price
        assert overnight.high is not None and overnight.low is not None
        range_position = (price - overnight.low) / (overnight.high - overnight.low)
        range_position = max(0.0, min(1.0, range_position))

        total_vol = max(overnight.total_volume, 1.0)
        delta = overnight.delta or 0.0
        delta_skew = delta / total_vol
        delta_component = 0.5 + delta_skew / 2.0
        delta_component = max(0.0, min(1.0, delta_component))

        pdc = snapshot.pdc
        pdc_position = 1.0 if pdc is not None and price > pdc else 0.0

        long_pct = (
            range_position * 0.45 + delta_component * 0.35 + pdc_position * 0.20
        ) * 100.0
        return max(0, min(100, int(round(long_pct))))

    def _overnight_label(self, long_pct: int) -> str:
        if long_pct >= 50:
            return f"{long_pct}% LONG"
        return f"{100 - long_pct}% SHORT"

    def _inventory_bias(self, long_pct: int) -> InventoryBias:
        if long_pct >= 58:
            return InventoryBias.LONG
        if long_pct <= 42:
            return InventoryBias.SHORT
        return InventoryBias.NEUTRAL

    def _inventory_risk(self, long_pct: int) -> InventoryRisk:
        if long_pct >= 70 or long_pct <= 30:
            return InventoryRisk.HIGH
        if long_pct >= 60 or long_pct <= 40:
            return InventoryRisk.MEDIUM
        return InventoryRisk.LOW

    def _likely_motive(
        self,
        long_pct: int,
        bias: InventoryBias,
        snapshot: MarketSnapshot,
        overnight: OvernightSession,
    ) -> str:
        price = snapshot.current_price
        onh = overnight.high or snapshot.onh
        onl = overnight.low or snapshot.onl
        pdc = snapshot.pdc
        vwap = snapshot.vwap

        crowded_long = long_pct >= 70
        crowded_short = long_pct <= 30
        moderate_long = 58 <= long_pct < 70
        moderate_short = 30 < long_pct <= 42

        if crowded_long and self._failing_above(price, onh, pdc, vwap):
            return "LONG LIQUIDATION / INVENTORY CORRECTION"
        if crowded_short and self._failing_below(price, onl, pdc, vwap):
            return "SHORT COVERING / INVENTORY CORRECTION"
        if moderate_long:
            return "LONG INVENTORY BUILDING"
        if moderate_short:
            return "SHORT INVENTORY BUILDING"
        if bias == InventoryBias.NEUTRAL:
            return "RANGE CONTINUATION"
        if bias == InventoryBias.LONG:
            return "LONG INVENTORY BUILDING"
        return "SHORT INVENTORY BUILDING"

    def _failing_above(
        self,
        price: float,
        onh: float | None,
        pdc: float | None,
        vwap: float | None,
    ) -> bool:
        levels = [level for level in (onh, pdc, vwap) if level is not None]
        if not levels:
            return False
        return price < max(levels)

    def _failing_below(
        self,
        price: float,
        onl: float | None,
        pdc: float | None,
        vwap: float | None,
    ) -> bool:
        levels = [level for level in (onl, pdc, vwap) if level is not None]
        if not levels:
            return False
        return price > min(levels)

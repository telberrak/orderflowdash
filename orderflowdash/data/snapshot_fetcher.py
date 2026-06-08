"""Fetch market snapshots from live, mock, or simulation sources."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from orderflowdash.data.ibkr_client import IBKRClient
from orderflowdash.data.market_state import MarketSnapshot, normalize_snapshot
from orderflowdash.data.simulation_provider import SimulationProvider, SimulationStatus
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.settings import AppSettings, load_settings

logger = logging.getLogger(__name__)


class SnapshotFetcher:
    """Low-level snapshot fetch — used by DataWorker (background thread)."""

    def __init__(
        self,
        mode: DataMode = DataMode.LIVE,
        use_ibkr: bool = False,
        settings: AppSettings | None = None,
        registry: InstrumentRegistry | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.registry = registry or InstrumentRegistry.from_yaml()
        self.mode = mode
        self.use_ibkr = use_ibkr and mode == DataMode.LIVE
        from orderflowdash.data.data_provider import MockDataProvider

        self._mock = MockDataProvider(self.registry, self.settings)
        self._ibkr: IBKRClient | None = (
            IBKRClient(self.registry, self.settings) if self.use_ibkr else None
        )
        self._simulation: SimulationProvider | None = (
            SimulationProvider(self.registry, self.settings) if mode == DataMode.SIMULATION else None
        )
        self._last_update: datetime | None = None

    def connect(self) -> bool:
        if self.mode == DataMode.SIMULATION and self._simulation:
            return self._simulation.connect()
        if self._ibkr:
            return self._ibkr.connect()
        return True

    def disconnect(self) -> None:
        if self._simulation:
            self._simulation.disconnect()
        if self._ibkr:
            self._ibkr.disconnect()

    def fetch(self, symbol: str, timeframe: str, *, full: bool = True) -> MarketSnapshot:
        if self.mode == DataMode.SIMULATION and self._simulation:
            snap = self._simulation.get_snapshot(symbol, timeframe)
            self._last_update = datetime.now(timezone.utc)
            return normalize_snapshot(snap)

        if self._ibkr:
            if self._ibkr.reconnect_if_needed():
                try:
                    snap = self._ibkr.build_snapshot(symbol, timeframe, full=full)
                    self._last_update = datetime.now(timezone.utc)
                    return normalize_snapshot(snap)
                except Exception as exc:
                    logger.warning("IBKR snapshot failed for %s/%s: %s", symbol, timeframe, exc)

        snap = self._mock.generate_snapshot(symbol, timeframe)
        if self.use_ibkr:
            snap.connected = False
            snap.data_source = "mock (IBKR offline)"
        self._last_update = datetime.now(timezone.utc)
        return normalize_snapshot(snap)

    def get_simulation_status(self, symbol: str) -> SimulationStatus | None:
        if self._simulation:
            return self._simulation.get_status(symbol)
        return None

    def reset_simulation(self, symbol: str) -> SimulationStatus | None:
        if self._simulation:
            return self._simulation.reset(symbol)
        return None

    def reset_all_simulations(self, symbols: list[str]) -> None:
        if self._simulation:
            self._simulation.reset_all(symbols)

    def set_simulation_playing(self, playing: bool) -> None:
        if self._simulation:
            self._simulation.set_playing(playing)

    def set_simulation_speed(self, multiplier: int) -> None:
        if self._simulation:
            self._simulation.set_speed_multiplier(multiplier)

    def fast_forward_simulation(self, symbol: str) -> None:
        if self._simulation:
            self._simulation.fast_forward(symbol)

    def step_simulation(self, symbol: str, ticks: int | None = None) -> None:
        if self._simulation:
            self._simulation.step(symbol, ticks)

    @property
    def last_update(self) -> datetime | None:
        return self._last_update

    @property
    def connected(self) -> bool:
        if self.mode == DataMode.SIMULATION and self._simulation:
            return self._simulation.connected
        if self._ibkr:
            return self._ibkr.connected
        return True

    def ibkr_connected(self, symbol: str) -> bool:
        if self.mode == DataMode.SIMULATION:
            return self._simulation.connected if self._simulation else False
        if self._ibkr:
            return self._ibkr.connected
        return True

    def market_data_active(self, symbol: str, snapshot=None) -> bool:
        if snapshot is not None:
            if snapshot.bars or snapshot.recent_ticks:
                return True
            if snapshot.current_price > 0:
                return True
        if self.mode == DataMode.SIMULATION and self._simulation:
            status = self._simulation.get_status(symbol)
            return status.total_ticks > 0 and status.connected
        return False

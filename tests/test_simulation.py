"""Tests for simulation mode and bar building."""

from datetime import datetime, timedelta, timezone

from orderflowdash.data.bar_builder import build_bars_from_ticks
from orderflowdash.data.market_state import Tick
from orderflowdash.data.simulation_provider import SimulationProvider
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.settings import AppSettings, SimulationSettings, WorkerSettings


def _make_ticks(prices: list[float], base_time: datetime | None = None) -> list[Tick]:
    base = base_time or datetime(2025, 1, 15, 14, 30, tzinfo=timezone.utc)
    ticks = []
    for i, price in enumerate(prices):
        side = "buy" if i % 2 == 0 else "sell"
        ticks.append(
            Tick(
                timestamp=base + timedelta(seconds=i),
                price=price,
                size=10.0,
                side=side,
            )
        )
    return ticks


def test_build_bars_from_ticks_5m() -> None:
    registry = InstrumentRegistry.from_yaml()
    meta = registry.get("ES")
    ticks = _make_ticks([5200.0, 5200.25, 5200.5, 5200.25, 5200.0])
    bars = build_bars_from_ticks(ticks, "5m", meta)
    assert len(bars) >= 1
    assert bars[0].volume > 0


class FakeTickStore:
    def __init__(self, ticks: list[Tick]) -> None:
        self._ticks = ticks
        self._connected = True

    @property
    def connected(self) -> bool:
        return self._connected

    def connect(self) -> bool:
        return True

    def disconnect(self) -> None:
        pass

    def get_range(self, symbol, start=None, end=None):
        from orderflowdash.data.postgres_tick_store import TickRange

        return TickRange(
            symbol=symbol,
            count=len(self._ticks),
            start=self._ticks[0].timestamp if self._ticks else None,
            end=self._ticks[-1].timestamp if self._ticks else None,
        )

    def fetch_ticks(self, symbol, start=None, end=None, after=None, limit=5000):
        return self._ticks[:limit]

    def fetch_ticks_for_day(self, symbol, day):
        return []


def test_simulation_replay_advances_cursor() -> None:
    ticks = _make_ticks([5200.0 + i * 0.25 for i in range(200)])
    store = FakeTickStore(ticks)
    settings = AppSettings(simulation=SimulationSettings(ticks_per_step=10, max_ticks_load=500))
    provider = SimulationProvider(settings=settings, store=store)
    provider.connect()
    provider.reset("ES")

    snap1 = provider.get_snapshot("ES", "5m")
    assert snap1.data_source == "simulation"
    assert snap1.current_price > 0

    status1 = provider.get_status("ES")
    provider.step("ES", 50)
    status2 = provider.get_status("ES")
    assert status2.cursor > status1.cursor
    assert status2.progress_pct > status1.progress_pct


def test_simulation_tick_advances_cursor() -> None:
    from orderflowdash.data.data_provider import DataService
    from orderflowdash.settings import SimulationSettings, WorkerSettings

    ticks = _make_ticks([5200.0 + i * 0.25 for i in range(200)])
    store = FakeTickStore(ticks)
    settings = AppSettings(
        simulation=SimulationSettings(ticks_per_step=10, max_ticks_load=500),
        worker=WorkerSettings(enabled=False),
    )
    service = DataService(mode=DataMode.SIMULATION, settings=settings)
    service._fetcher._simulation.store = store  # type: ignore[union-attr]
    service.initialize()
    service.reset_simulation("ES")

    status1 = service.get_simulation_status("ES")
    service.tick_simulation("ES", "5m")
    status2 = service.get_simulation_status("ES")
    assert status2.cursor > status1.cursor

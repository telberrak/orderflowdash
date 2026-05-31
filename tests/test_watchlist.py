from orderflowdash.data.data_provider import DataService
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.watchlist import WatchlistConfig
from orderflowdash.settings import AppSettings, WorkerSettings


def test_watchlist_config_loads() -> None:
    cfg = WatchlistConfig.from_yaml()
    assert "ES" in cfg.symbols()
    assert len(cfg.default) >= 4


def test_data_service_watchlist_symbols_focus_only_by_default() -> None:
    settings = AppSettings(worker=WorkerSettings(symbols=[]))
    service = DataService(mode=DataMode.LIVE, settings=settings)
    symbols = service.watchlist_symbols("MES")
    assert symbols == ["MES"]


def test_simulation_mode_never_enables_ibkr() -> None:
    settings = AppSettings(worker=WorkerSettings(enabled=True, mock_poll_interval_sec=0.1))
    service = DataService(mode=DataMode.SIMULATION, use_ibkr=True, settings=settings)
    assert service.use_ibkr is False
    assert service._fetcher.use_ibkr is False
    assert service._fetcher._ibkr is None
    assert service._fetcher._simulation is not None
    service.disconnect()


def test_reset_all_simulations() -> None:
    from datetime import datetime, timedelta, timezone

    from orderflowdash.data.market_state import Tick
    from orderflowdash.data.simulation_provider import SimulationProvider
    from orderflowdash.settings import SimulationSettings

    ticks = [
        Tick(
            datetime(2025, 1, 15, 14, 30, tzinfo=timezone.utc) + timedelta(seconds=i),
            5200.0 + i * 0.25,
            5.0,
            "buy",
        )
        for i in range(100)
    ]

    class FakeStore:
        connected = True

        def connect(self) -> bool:
            return True

        def disconnect(self) -> None:
            pass

        def get_range(self, symbol, start=None, end=None):
            from orderflowdash.data.postgres_tick_store import TickRange

            return TickRange(symbol=symbol, count=len(ticks), start=ticks[0].timestamp, end=ticks[-1].timestamp)

        def fetch_ticks(self, symbol, start=None, end=None, after=None, limit=5000):
            return ticks[:limit]

        def fetch_ticks_for_day(self, symbol, day):
            return []

    settings = AppSettings(simulation=SimulationSettings(max_ticks_load=500))
    provider = SimulationProvider(settings=settings, store=FakeStore())
    provider.connect()
    results = provider.reset_all(["ES", "NQ"])
    assert "ES" in results
    assert "NQ" in results
    assert results["ES"].total_ticks == 100

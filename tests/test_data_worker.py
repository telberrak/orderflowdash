import time

from orderflowdash.data.data_worker import DataWorker, WorkerSubscription
from orderflowdash.data.market_state_store import MarketStateStore
from orderflowdash.data.snapshot_fetcher import SnapshotFetcher
from orderflowdash.models.data_mode import DataMode
from orderflowdash.settings import AppSettings, WorkerSettings


def test_worker_polls_mock_data() -> None:
    settings = AppSettings(worker=WorkerSettings(enabled=True, mock_poll_interval_sec=0.1))
    store = MarketStateStore()
    fetcher = SnapshotFetcher(mode=DataMode.LIVE, use_ibkr=False, settings=settings)
    fetcher.connect()
    worker = DataWorker(store, fetcher, settings=settings)
    worker.set_subscriptions([WorkerSubscription("ES", "5m")])
    worker.start()

    try:
        deadline = time.time() + 3.0
        while time.time() < deadline:
            entry = store.get("ES", "5m")
            if entry and entry.bundle:
                assert entry.snapshot.symbol == "ES"
                assert entry.bundle.decision is not None
                return
            time.sleep(0.05)
        raise AssertionError("Worker did not populate store in time")
    finally:
        worker.stop()
        fetcher.disconnect()


def test_worker_two_symbols_no_cross_contamination() -> None:
    settings = AppSettings(worker=WorkerSettings(enabled=True, mock_poll_interval_sec=0.1))
    store = MarketStateStore()
    fetcher = SnapshotFetcher(mode=DataMode.LIVE, use_ibkr=False, settings=settings)
    fetcher.connect()
    worker = DataWorker(store, fetcher, settings=settings)
    worker.set_subscriptions([
        WorkerSubscription("ES", "5m"),
        WorkerSubscription("NQ", "5m"),
    ])
    worker.start()

    try:
        deadline = time.time() + 4.0
        while time.time() < deadline:
            es = store.get("ES", "5m")
            nq = store.get("NQ", "5m")
            if es and nq and es.bundle and nq.bundle:
                assert es.snapshot.symbol == "ES"
                assert nq.snapshot.symbol == "NQ"
                return
            time.sleep(0.05)
        raise AssertionError("Worker did not poll both symbols")
    finally:
        worker.stop()
        fetcher.disconnect()


def test_data_service_uses_worker() -> None:
    from orderflowdash.data.data_provider import DataService

    settings = AppSettings(worker=WorkerSettings(enabled=True, mock_poll_interval_sec=0.1))
    service = DataService(mode=DataMode.LIVE, settings=settings)
    service.initialize()
    service.update_subscription("ES", "5m")

    try:
        deadline = time.time() + 3.0
        while time.time() < deadline:
            bundle = service.get_bundle("ES", "5m")
            if bundle:
                assert service.worker_enabled
                assert service.worker_health.running
                return
            time.sleep(0.05)
        raise AssertionError("DataService worker did not produce bundle")
    finally:
        service.disconnect()

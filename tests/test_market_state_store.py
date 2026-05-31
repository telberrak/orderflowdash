import threading
import time

from orderflowdash.data.market_state import MarketSnapshot
from orderflowdash.data.market_state_store import MarketStateStore
from orderflowdash.engines.pipeline import AnalysisPipeline
from orderflowdash.models.instrument_metadata import InstrumentRegistry


def test_store_put_and_get() -> None:
    store = MarketStateStore()
    snap = MarketSnapshot(symbol="ES", timeframe="5m", current_price=5200.0)
    store.put("ES", "5m", snap, None)
    entry = store.get("ES", "5m")
    assert entry is not None
    assert entry.snapshot.current_price == 5200.0
    assert entry.version > 0


def test_store_thread_safe_writes() -> None:
    store = MarketStateStore()
    registry = InstrumentRegistry.from_yaml()
    pipeline = AnalysisPipeline()

    def writer(symbol: str) -> None:
        for i in range(20):
            snap = MarketSnapshot(symbol=symbol, timeframe="5m", current_price=5200.0 + i)
            meta = registry.get(symbol)
            bundle = pipeline.run(snap, meta)
            store.put(symbol, "5m", snap, bundle)
            time.sleep(0.001)

    threads = [
        threading.Thread(target=writer, args=("ES",)),
        threading.Thread(target=writer, args=("NQ",)),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert store.get("ES", "5m") is not None
    assert store.get("NQ", "5m") is not None
    assert store.version >= 40


def test_store_health_tracking() -> None:
    store = MarketStateStore()
    store.update_health(running=True, poll_count=3)
    health = store.health()
    assert health.running is True
    assert health.poll_count == 3

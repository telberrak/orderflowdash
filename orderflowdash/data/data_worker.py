"""Background polling worker — fetches snapshots and runs analysis off the UI thread."""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from orderflowdash.alerts.alert_service import AlertService
from orderflowdash.data.market_state_store import MarketStateStore
from orderflowdash.data.snapshot_fetcher import SnapshotFetcher
from orderflowdash.engines.pipeline import AnalysisBundle, AnalysisPipeline
from orderflowdash.models.data_mode import DataMode
from orderflowdash.models.instrument_metadata import InstrumentRegistry
from orderflowdash.settings import AppSettings, load_settings

logger = logging.getLogger(__name__)


@dataclass
class WorkerSubscription:
    symbol: str
    timeframe: str = "5m"


class DataWorker:
    """Polls market data and writes analysis results to MarketStateStore."""

    def __init__(
        self,
        store: MarketStateStore,
        fetcher: SnapshotFetcher,
        settings: AppSettings | None = None,
        registry: InstrumentRegistry | None = None,
    ) -> None:
        self.store = store
        self.fetcher = fetcher
        self.settings = settings or load_settings()
        self.registry = registry or InstrumentRegistry.from_yaml()
        self.pipeline = AnalysisPipeline()
        self.alerts = AlertService(self.settings.alerts)
        self._subscriptions: list[WorkerSubscription] = []
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._sim_playing = False
        self._alerts_enabled = True
        self._last_decisions: dict[str, str] = {}
        self._poll_count = 0
        self._lock = threading.Lock()

    def set_subscriptions(self, subscriptions: list[WorkerSubscription]) -> None:
        with self._lock:
            self._subscriptions = list(subscriptions)
        self._wake.set()

    def set_simulation_playing(self, playing: bool) -> None:
        self._sim_playing = playing
        self.fetcher.set_simulation_playing(playing)
        if playing:
            self._wake.set()

    def set_alerts_enabled(self, enabled: bool) -> None:
        self._alerts_enabled = enabled

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, name="orderflowdash-worker", daemon=True)
        self._thread.start()
        self.store.update_health(running=True)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5.0)
        self.store.update_health(running=False)

    def refresh_now(self) -> None:
        self._wake.set()

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _poll_interval_sec(self) -> float:
        worker = self.settings.worker
        mode = self.fetcher.mode
        if mode == DataMode.SIMULATION:
            return worker.simulation_poll_interval_sec
        if self.fetcher.use_ibkr:
            return worker.poll_interval_sec
        return worker.mock_poll_interval_sec

    def _run_loop(self) -> None:
        logger.info("DataWorker started")
        try:
            while not self._stop.is_set():
                self._poll_once()
                interval = self._poll_interval_sec()
                self._wake.wait(timeout=interval)
                self._wake.clear()
        finally:
            self.store.update_health(running=False)
            logger.info("DataWorker stopped")

    def _poll_once(self) -> None:
        with self._lock:
            subs = list(self._subscriptions)

        if not subs:
            return

        if self.fetcher.mode == DataMode.SIMULATION:
            self.fetcher.set_simulation_playing(self._sim_playing)
            # Playback is driven by the dashboard fragment (tick_simulation).
            if self._sim_playing:
                return

        poll_at = datetime.now(timezone.utc)
        last_error: str | None = None

        for i, sub in enumerate(subs):
            if self.fetcher.use_ibkr and i > 0:
                time.sleep(0.2)
            key = f"{sub.symbol}:{sub.timeframe}"
            try:
                meta = self.registry.get(sub.symbol)
                snapshot = self.fetcher.fetch(sub.symbol, sub.timeframe)
                bundle = self.pipeline.run(snapshot, meta)
                self.store.put(sub.symbol, sub.timeframe, snapshot, bundle)
                self._maybe_alert(sub.symbol, bundle)
            except Exception as exc:
                last_error = str(exc)
                logger.exception("Worker poll failed for %s", key)
                try:
                    snapshot = self.fetcher.fetch(sub.symbol, sub.timeframe)
                    self.store.put(sub.symbol, sub.timeframe, snapshot, None, error=last_error)
                except Exception:
                    pass

        self._poll_count += 1
        self.store.update_health(
            last_poll_at=poll_at,
            last_error=last_error,
            poll_count=self._poll_count,
        )

    def _maybe_alert(self, symbol: str, bundle: AnalysisBundle) -> None:
        if not self._alerts_enabled or not self.settings.alerts.enabled:
            return
        decision = bundle.decision.decision.value
        prev = self._last_decisions.get(symbol)
        if prev is not None and prev == decision:
            return
        self._last_decisions[symbol] = decision
        self.alerts.process(bundle.decision.alerts, bundle.decision, symbol)

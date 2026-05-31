"""Run the background data worker headless (mock mode by default)."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

from orderflowdash.data.data_provider import DataService
from orderflowdash.models.data_mode import DataMode
from orderflowdash.settings import load_settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("orderflowdash.worker")


def main() -> int:
    parser = argparse.ArgumentParser(description="OrderFlowDash background data worker")
    parser.add_argument("--symbol", default="ES", help="Primary symbol to poll")
    parser.add_argument("--timeframe", default="5m", help="Chart timeframe")
    parser.add_argument("--ibkr", action="store_true", help="Use IBKR instead of mock")
    parser.add_argument(
        "--simulation",
        action="store_true",
        help="Replay ticks from PostgreSQL simulation mode",
    )
    args = parser.parse_args()

    settings = load_settings()
    mode = DataMode.SIMULATION if args.simulation else DataMode.LIVE
    service = DataService(mode=mode, use_ibkr=args.ibkr, settings=settings)

    if not service.initialize():
        logger.error("Failed to connect data source")
        return 1

    symbols = settings.worker.symbols or [args.symbol]
    service.update_subscription(args.symbol, args.timeframe)
    if mode == DataMode.SIMULATION:
        service.reset_simulation(args.symbol)
        service.set_simulation_playing(True)

    stop = False

    def _shutdown(_signum, _frame) -> None:
        nonlocal stop
        stop = True

    signal.signal(signal.SIGINT, _shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _shutdown)

    logger.info(
        "Worker running — symbols=%s timeframe=%s mode=%s ibkr=%s",
        symbols,
        args.timeframe,
        mode.value,
        args.ibkr,
    )

    try:
        while not stop:
            health = service.worker_health
            entry = service.get_entry(args.symbol, args.timeframe)
            if entry and entry.bundle:
                d = entry.bundle.decision
                logger.info(
                    "%s %s conf=%.0f polls=%d",
                    args.symbol,
                    d.decision.value,
                    d.confidence,
                    health.poll_count,
                )
            time.sleep(5)
    finally:
        service.disconnect()
        logger.info("Worker stopped")

    return 0


if __name__ == "__main__":
    sys.exit(main())

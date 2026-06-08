"""OrderFlowDash web server — Starlette dashboard."""

from __future__ import annotations

import argparse
import logging

import uvicorn

from orderflowdash.web.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="OrderFlowDash dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
        help="Application log level (IBKR data logs use INFO)",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    print(f"OrderFlowDash: http://{args.host}:{args.port}")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

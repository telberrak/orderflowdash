"""OrderFlowDash web server — Starlette dashboard."""

from __future__ import annotations

import argparse

import uvicorn

from orderflowdash.web.app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="OrderFlowDash dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    print(f"OrderFlowDash: http://{args.host}:{args.port}")
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()

"""Serve a blank terminal-black page — no UI framework, no widgets."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer

BG = "#0a0e14"
BLANK_HTML = (
    "<!DOCTYPE html>"
    '<html lang="en"><head>'
    '<meta charset="utf-8">'
    '<meta name="viewport" content="width=device-width, initial-scale=1">'
    "<title>OrderFlowDash</title>"
    f"<style>html,body{{margin:0;padding:0;width:100%;height:100%;"
    f"background:{BG};overflow:hidden;}}</style>"
    "</head><body></body></html>"
).encode("utf-8")


class _BlankHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(BLANK_HTML)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(BLANK_HTML)

    def log_message(self, format: str, *args: object) -> None:
        del format, args


def main() -> None:
    parser = argparse.ArgumentParser(description="OrderFlowDash blank page")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8501)
    args = parser.parse_args()
    server = HTTPServer((args.host, args.port), _BlankHandler)
    print(f"OrderFlowDash: http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()

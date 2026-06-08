#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

PORT="${PORT:-8501}"

if command -v lsof >/dev/null 2>&1; then
  PIDS="$(lsof -ti:"$PORT" 2>/dev/null || true)"
  if [ -n "$PIDS" ]; then
    kill -9 $PIDS 2>/dev/null || true
    sleep 1
  fi
elif command -v fuser >/dev/null 2>&1; then
  fuser -k "${PORT}/tcp" 2>/dev/null || true
  sleep 1
elif command -v powershell.exe >/dev/null 2>&1; then
  powershell.exe -NoProfile -Command '
    Get-NetTCPConnection -LocalPort '"$PORT"' -ErrorAction SilentlyContinue |
      ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }
  ' >/dev/null 2>&1 || true
  sleep 1
fi

echo "Installing OrderFlowDash..."
python -m pip install -e ".[dev,notifications]" -q

echo "OrderFlowDash: http://127.0.0.1:${PORT}"
exec python -m orderflowdash.serve --port "$PORT"

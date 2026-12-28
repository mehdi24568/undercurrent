#!/usr/bin/env bash
# Starts Undercurrent (API + web interface). Usage: ./run.sh [port]
set -euo pipefail
cd "$(dirname "$0")"
PORT="${1:-8000}"
[ -x .venv/bin/python ] || { echo "Not installed yet. Run ./install.sh first." >&2; exit 1; }
if [ ! -f artifacts/panel.pkl ]; then
  echo "==> No dataset found: generating it (about two minutes)"
  .venv/bin/python -W ignore -m undercurrent bootstrap > /dev/null
fi
echo "==> Undercurrent on http://127.0.0.1:${PORT}  (Ctrl+C to stop)"
exec .venv/bin/python -m undercurrent serve --port "$PORT"

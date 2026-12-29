#!/usr/bin/env bash
# Installs Undercurrent from source: the Python environment and the built interface.
# Usage: ./install.sh [--dev] [--skip-frontend]
set -euo pipefail
cd "$(dirname "$0")"

DEV=0; SKIP_FE=0
for a in "$@"; do
  case "$a" in
    --dev) DEV=1 ;; --skip-frontend) SKIP_FE=1 ;;
    *) echo "unknown option: $a" >&2; exit 2 ;;
  esac
done
step() { printf '\033[36m==> %s\033[0m\n' "$1"; }
warn() { printf '\033[33m!!  %s\033[0m\n' "$1"; }

step "Looking for Python 3.11+"
PY=""
for c in python3.13 python3.12 python3.11 python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
[ -n "$PY" ] || { echo "Python 3.11 or newer is required." >&2; exit 1; }
echo "    using: $PY"

if [ ! -x .venv/bin/python ]; then step "Creating virtual environment (.venv)"; "$PY" -m venv .venv; fi
VPY=.venv/bin/python
step "Installing backend dependencies"
"$VPY" -m pip install --upgrade pip --quiet
PACKAGE=backend; if [ "$DEV" = 1 ]; then PACKAGE="backend[dev]"; fi
"$VPY" -m pip install --quiet -e "$PACKAGE"

if [ "$SKIP_FE" = 0 ]; then
  if command -v npm >/dev/null 2>&1; then
    step "Building the web interface"
    (cd frontend && { [ -f package-lock.json ] && npm ci --no-audit --no-fund || npm install --no-audit --no-fund; } && npm run build)
  else
    warn "Node.js 20+ (npm) not found: the web interface was not built. Install Node.js and re-run, or use Docker."
  fi
fi

step "Done. Start Undercurrent with:  ./run.sh"

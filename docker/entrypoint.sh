#!/bin/sh
# First start: generate the synthetic dataset, ingest it and train models. Then serve.
set -e
if [ ! -f /app/artifacts/panel.pkl ] || ! python -m undercurrent info >/dev/null 2>&1; then
  echo "Bootstrapping the synthetic dataset (about a minute)..."
  python -W ignore -m undercurrent bootstrap >/dev/null
fi
exec python -m undercurrent serve --host 0.0.0.0 --port "${UC_PORT:-8000}"

#!/usr/bin/env bash
# Build the Undercurrent desktop app on macOS (dmg) or Linux (AppImage).
# Requires the Python environment from install.sh (.venv) and Node.js 20+.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
[ -x "$PY" ] || { echo "Run ./install.sh first"; exit 1; }
(cd frontend && npm ci --no-audit --no-fund && npm run build)
"$PY" scripts/build_seed.py
"$PY" -m pip install --quiet pyinstaller
"$PY" -m PyInstaller desktop/backend/undercurrent-backend.spec --noconfirm --clean --distpath desktop/dist-backend --workpath desktop/build-backend
cd desktop
npm ci --no-audit --no-fund
[ -e node_modules/electron/dist ] || node node_modules/electron/install.js
node scripts/icons.mjs
case "$(uname -s)" in
  Darwin) npx electron-builder --mac dmg --publish never ;;
  *) npx electron-builder --linux AppImage --x64 --publish never ;;
esac
ls -lh release

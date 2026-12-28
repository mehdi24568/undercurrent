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
# An unset CI secret arrives as an empty string, which electron-builder would take for the path of a certificate.
for v in CSC_LINK CSC_KEY_PASSWORD APPLE_ID APPLE_APP_SPECIFIC_PASSWORD APPLE_TEAM_ID; do
  [ -n "${!v:-}" ] || unset "$v"
done
case "$(uname -s)" in
  Darwin)
    if [ -n "${CSC_LINK:-}" ]; then npx electron-builder --mac dmg --publish never
    else npx electron-builder --mac dmg --publish never --config.mac.identity=-   # ad-hoc signature, no certificate
    fi ;;
  *) npx electron-builder --linux AppImage --x64 --publish never ;;
esac
ls -lh release

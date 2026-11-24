# Building and releasing

## Desktop installer (Windows)

**Prerequisites (build machine only):** Python 3.11+ with the project environment (`.\install.ps1` creates `.venv`), and Node.js 20+ on `PATH`. End users need neither.

```powershell
.\scripts\build_desktop.ps1
```

The script:

1. builds the web interface (`frontend/dist`);
2. builds the first-run demo dataset (`scripts/build_seed.py` → `desktop/resources/seed.zip`): a clean, seeded, deterministic bootstrap with SQLite checkpointed and only the current model artifact;
3. bundles the Python backend with PyInstaller (`desktop/backend/undercurrent-backend.spec` → `desktop/dist-backend/undercurrent-backend/`, a one-folder bundle);
4. installs the desktop dependencies and renders the icons from `brand/mark.svg` (`desktop/scripts/icons.mjs`);
5. runs electron-builder (`desktop/electron-builder.yml`) → **`desktop/release/Undercurrent-Setup-<version>-x64.exe`**.

`-SkipSeed` and `-SkipBackend` reuse earlier outputs.

**Build from a short path.** The backend bundle nests files deeply. Under a long folder, Windows' 260-character path limit makes the bundled backend fail with *"DLL load failed … filename or extension is too long"*. Build from a short folder such as `C:\src\undercurrent`, or map the repository to a drive letter (`subst U: <repo>` and run `U:\scripts\build_desktop.ps1`; remove the mapping afterwards with `subst U: /D`). The script warns when the path is long. The default install folder (`%LOCALAPPDATA%\Programs\Undercurrent`) is short enough; a very long custom install folder could hit the same limit.

### What the installer does
* Per-user installation (no administrator rights), with a choice of folder. Default: `%LOCALAPPDATA%\Programs\Undercurrent`.
* Start-menu and desktop shortcuts. The app launches at the end of setup.
* User data is stored in `%APPDATA%\Undercurrent` (database, artifacts, backups, logs, `config.json`). It is **not** removed on uninstall, and it is kept across upgrades: installing a newer version over an older one keeps the data, and additive schema migrations run at start-up.
* To reset intentionally: *Settings → Reset demo workflow* or *Rebuild dataset* in the app, or delete `%APPDATA%\Undercurrent` after uninstalling.

### First launch
The splash screen starts the bundled backend on a free loopback port. On the first run, the backend unpacks the bundled demo dataset (seconds). If the seed is missing, it builds the dataset itself, which takes one to two minutes. Logs: `%APPDATA%\Undercurrent\logs` (`desktop.log`, `backend.log`, `backend-console.log`).

### Verification of the 0.2.0 Windows installer
Built and tested on 24 November 2026 on Windows 11 Pro (build 26200), x64, with Electron 45.4.1, electron-builder 26.18.0 and PyInstaller 6.22.3 (Python 3.13.3).

| | Result |
|---|---|
| Artifact | `Undercurrent-Setup-0.2.0-x64.exe`, 203,409,084 bytes (194 MB), unsigned. Installed size about 552 MB. |
| Silent per-user install (`/S`) | Exit 0 in 44 s. Files in `%LOCALAPPDATA%\Programs\Undercurrent`; desktop and Start-menu shortcuts; uninstall entry under HKCU only (no machine-wide entry, no elevation). |
| First launch (no prior data) | Backend healthy in 8–17 s, including unpacking the demo dataset (38.5 MB database). Sign-in screen rendered. |
| Local service | Listens on `127.0.0.1` only, on a random free port. A request without the session token is refused (HTTP 403). |
| Quit | Closing the window stops the backend: no `undercurrent-backend.exe` left running. The shell ends the backend process tree; SQLite transactions protect committed data. |
| Restart | Healthy in 5 s; database not recreated; a marker record written between runs was still present. |
| Upgrade (0.2.0 → 0.2.1 test build, app running) | Exit 0. The installer closed the running app and its backend, replaced the files and kept the data (marker record present). The upgraded app started in 5 s. |
| Uninstall (`/S`) | Exit 0. Program folder, shortcuts and uninstall entry removed. `%APPDATA%\Undercurrent` (database, config, logs) kept. |

Not covered by this run: interactive (non-silent) setup screens, a custom install folder, SmartScreen behaviour for a downloaded file, other Windows versions, and macOS or Linux builds. The 0.2.1 build was made only to test the upgrade path and was not kept.

### Code signing
Builds are **unsigned** unless a certificate is provided. To sign on Windows, set `CSC_LINK` (path or base64 of a `.pfx`) and `CSC_KEY_PASSWORD` before running electron-builder. Without signing, SmartScreen shows "Windows protected your PC"; users choose *More info → Run anyway*.

## macOS and Linux

```bash
./scripts/build_desktop.sh
```

This produces a `.dmg` on macOS or an `AppImage` on Linux. The backend bundle is platform-specific, so build on the target OS (CI does this with an OS matrix). macOS distribution needs an Apple Developer ID certificate and notarisation: set `CSC_LINK`, `CSC_KEY_PASSWORD`, `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD` and `APPLE_TEAM_ID`. Unsigned macOS builds are blocked by Gatekeeper unless the user explicitly allows them. Neither platform was built or tested in this release's development environment.

## Continuous integration and releases

* `.github/workflows/ci.yml`, on every push and pull request: backend lint (ruff) and tests (pytest) on Ubuntu and Windows, dependency audit (advisory), frontend lint, type check, tests and build, desktop shell syntax check, and a Docker image build.
* `.github/workflows/release.yml`, on tags `v*`: builds the desktop app on Windows, macOS and Linux runners, uploads the installers as workflow artifacts, and creates a **draft** GitHub Release with them attached. A maintainer reviews and publishes the draft. Nothing is published automatically.

### Cutting a release
1. Update the version in `desktop/package.json`, `backend/undercurrent/__init__.py` and `frontend/package.json`, and add a `CHANGELOG.md` entry.
2. Run the full checks locally (`pytest`; `npm run lint`, `npm run typecheck`, `npm test` and `npm run build` in `frontend/`).
3. Commit, tag (`git tag -a v0.2.0 -m "Undercurrent 0.2.0"`) and push the tag. The release workflow builds the installers and drafts the release.
4. Download and smoke-test the installers (install, launch, sign in, open the guided demo, quit, relaunch, uninstall), then publish the draft.

## Reproducibility
* The synthetic data, models and evaluation are deterministic for a given seed (`UC_SEED`); the model card states the data hash.
* Python dependencies are pinned in `backend/requirements.lock`; npm dependencies by `package-lock.json` in `frontend/` and `desktop/`.
* The seed archive records the seed, model version and analytics summary (`SEED.json`).

# Building and releasing

## 1. Build the desktop app

The build machine needs Python 3.11+ with the project environment (`.\install.ps1 -Dev` creates it) and Node.js 20+. Users need neither.

```powershell
.\scripts\build_desktop.ps1
```

On macOS or Linux: `./scripts/build_desktop.sh`. The service bundle is specific to each system, so build on the system you want to support.

| Step | Output |
|---|---|
| Build the web interface | `frontend/dist` |
| Build the sample data | `desktop/resources/seed.zip` |
| Bundle the Python service with PyInstaller | `desktop/dist-backend/` |
| Draw the icons from `brand/mark.svg` | `desktop/build/` |
| Package with electron-builder | `desktop/release/` |

`-SkipSeed` and `-SkipBackend` reuse earlier outputs on Windows.

**Build from a short folder.** Under a long path, Windows' 260-character limit makes the bundled service fail with *"DLL load failed … filename or extension is too long"*. Use a folder such as `C:\src\undercurrent`. The script warns if the path is long.

## 2. Test the package

```powershell
node scripts\smoke_desktop.mjs
```

**Meant for throwaway build machines:** it installs the app and writes to its normal data folder. It fails unless:

1. the service answers and the interface has loaded in the window;
2. a request without the session token is refused with 403;
3. closing the app also stops the service.

It does not click through the product, and it does not see what a person sees after downloading, such as the SmartScreen or Gatekeeper warning.

## 3. Continuous integration

| Workflow | Runs on | Does |
|---|---|---|
| `ci.yml` | pushes to `main` and `feat/` branches, pull requests | Lint, document check and tests on Ubuntu and Windows, dependency audit (advisory), frontend checks and build, desktop syntax check, Docker image build |
| `release.yml` | tags `v*` | Builds each platform's package, runs the start-up test, writes `SHA256SUMS.txt` and creates a **draft** release |

A person reviews and publishes the draft. A platform whose build or start-up test fails is left out, and without Windows there is no draft. A tag with `-rc` builds and tests everything without creating a draft.

## 4. Cut a release

1. Set the version in `backend/undercurrent/__init__.py`, `backend/pyproject.toml`, `frontend/package.json` and `desktop/package.json` with their lock files, and add the `CHANGELOG.md` entry.
2. If data, models or alerts changed: `python -m undercurrent bootstrap`, then `python scripts/report_results.py`. Update the figures quoted in other documents.
3. Run all checks ([CONTRIBUTING.md](../CONTRIBUTING.md#checks-run-before-opening-a-pull-request)).
4. Optional: push a tag such as `v0.3.0-rc.1` as a rehearsal.
5. Push the tag `v0.3.0`. Never move a published tag.
6. When the draft appears, compare its files with the workflow results and publish it.

## 5. Signing

Packages are not signed with a certificate. macOS builds get an ad-hoc signature, because Apple silicon does not start unsigned code. That does not satisfy Gatekeeper.

To sign, add these repository secrets: `CSC_LINK` and `CSC_KEY_PASSWORD` for a certificate, and `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD` and `APPLE_TEAM_ID` for notarisation. An empty value counts as "not set".

## 6. What the installer does (Windows)

* Installs for the current user without administrator rights. Default folder: `%LOCALAPPDATA%\Programs\Undercurrent`.
* Creates Start-menu and desktop shortcuts.
* Keeps data in `%APPDATA%\Undercurrent` (database, models, backups, logs, `config.json`). Upgrades and uninstalling do not remove it.
* On first start, unpacks the sample data. If that is missing, the app builds it, which takes about two minutes.

## 7. Verification record

**v0.3.0 packages, GitHub Actions.** The rehearsals `v0.3.0-rc.1` (27 December 2026) and `v0.3.0-rc.2` (28 December 2026) built and passed the start-up test on Windows, macOS (Apple silicon) and Ubuntu. In the second one, the macOS package started without an OpenMP library on the machine, so it brings its own. The results for the final tag are on the [workflow page](https://github.com/mehdi24568/undercurrent/actions/workflows/release.yml).

**v0.2.0 installer lifecycle, by hand**, on 24 November 2026, Windows 11 Pro x64. This was not repeated for v0.3.0. The installer configuration has not changed since.

| | Result |
|---|---|
| Silent install for one user | Exit 0 in 44 s, no administrator rights |
| First start | Service ready in 8–17 s, including unpacking the data |
| Local service | Listens on `127.0.0.1` only. 403 without the session token |
| Closing | Service stopped, no process left |
| Restart | Ready in 5 s, data still there |
| Upgrade over a running app | Exit 0. App closed, files replaced, data kept |
| Uninstall | Exit 0. Program removed, user data kept |

Not covered: the interactive setup pages, a custom folder, other Windows versions.

## 8. Reproducibility

* Data, models and evaluation are fixed by the seed (`UC_SEED`). `tests/test_reproducibility.py` trains the matcher in two processes with different hash seeds and compares, and a scenario test repeats a stored run.
* Python dependencies are pinned in `backend/requirements.lock`, npm dependencies in the two `package-lock.json` files.
* `SEED.json` inside the sample archive records seed and model version.
* Installers are not bit-for-bit reproducible, because the packaging tools add timestamps.

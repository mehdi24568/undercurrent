# Building and releasing

## 1. Build the desktop app

The build machine needs Python 3.11+ with the project environment (`.\install.ps1 -Dev` creates it) and Node.js 20+. Users need neither.

```powershell
.\scripts\build_desktop.ps1
```

On macOS or Linux: `./scripts/build_desktop.sh`. Build on the system you want to support.

| Step | Output |
|---|---|
| Build the web interface | `frontend/dist` |
| Bundle the Python service with PyInstaller | `desktop/dist-backend/` |
| Draw the icons from `brand/mark.svg` | `desktop/build/` |
| Package with electron-builder | `desktop/release/` |

**Build from a short folder** such as `C:\src\undercurrent`. Under a long path, Windows' limit of 260 characters makes the bundled service fail with *"DLL load failed … filename or extension is too long"*. The script warns.

## 2. Test the package

```powershell
node scripts\smoke_desktop.mjs
```

**Meant for throwaway build machines:** it installs the app and writes to its normal data folder. It fails unless the service answers and the interface has loaded in the window, a request without the session token gets `403`, and closing the app also stops the service.

It does not click through the product, and it does not see the warning a person gets after downloading.

## 3. Workflows

| Workflow | Runs on | Does |
|---|---|---|
| `ci.yml` | pushes to `main` and `feat/` branches, pull requests | Lint, document check and tests on Ubuntu and Windows, dependency audit (advisory), interface checks and build, desktop syntax check, Docker image build |
| `release.yml` | tags `v*`, or by hand on any branch | Builds each platform's package, runs the start-up test, writes `SHA256SUMS.txt` and creates a **draft** release |

A person reviews and publishes the draft. A platform whose build or start-up test fails is left out; without Windows there is no draft. A tag with `-rc` builds and tests everything without a draft.

## 4. Cut a release

1. Set the version in `backend/undercurrent/__init__.py`, `backend/pyproject.toml`, `frontend/package.json` and `desktop/package.json` with their lock files, and add the `CHANGELOG.md` entry. `scripts/check_docs.py` compares them.
2. If a newer month should ship: `python scripts/build_library.py`, then `python scripts/record_ui_answers.py`. Update the figures in [DATA.md](DATA.md) and the [README](../README.md).
3. Run all checks ([CONTRIBUTING.md](../CONTRIBUTING.md#checks-before-a-pull-request)) and `scripts/walkthrough.py`.
4. Push the branch. When CI passes, start *Actions → Release → Run workflow* on it. That builds, installs and starts the packages on all three systems without a tag or a draft. Then merge.
5. Push the tag, for example `v1.0.1`. Never move a published tag.
6. When the draft appears, compare its files with the workflow results and publish it.

## 5. Signing

Packages are not signed with a certificate. macOS builds get an ad-hoc signature, because Apple silicon does not start unsigned code. That does not satisfy Gatekeeper.

To sign, add these repository secrets: `CSC_LINK` and `CSC_KEY_PASSWORD` for a certificate, and `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD` and `APPLE_TEAM_ID` for notarisation. An empty value counts as not set.

## 6. What the installer does (Windows)

* Installs for the current user, by default in `%LOCALAPPDATA%\Programs\Undercurrent`, without administrator rights.
* Creates shortcuts in the Start menu and on the desktop.
* Keeps data in `%APPDATA%\Undercurrent`. Updates and uninstalling do not remove it.

## 7. Reproducibility

* The library of lenders is built by `scripts/build_library.py` from published SEC archives; it records each archive's name and address, and the date.
* Dependencies are pinned in `backend/requirements.lock` and the two `package-lock.json` files.
* Installers are not identical bit for bit, because the packaging tools add timestamps.

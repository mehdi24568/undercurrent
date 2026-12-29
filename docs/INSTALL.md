# Install, configure and troubleshoot

## 1. Desktop app

Download the file for your system from the [latest release](https://github.com/mehdi24568/undercurrent/releases/latest). Nothing else is needed.

| System | Steps |
|---|---|
| **Windows 10/11, 64-bit** | Run `Undercurrent-Setup-<version>-x64.exe`. Windows shows *"Windows protected your PC"* because the file is not signed: choose *More info → Run anyway*. The installer needs no administrator rights |
| **macOS, Apple silicon** | Open `Undercurrent-<version>-mac-arm64.dmg` and drag the app to Applications. The app is not notarised, so the first start is blocked: open *System Settings → Privacy & Security* and choose *Open Anyway*. Intel Macs are not supported |
| **Linux, 64-bit** | `chmod +x Undercurrent-<version>-linux-x86_64.AppImage`, then run it. If your system has no FUSE 2, add `--appimage-extract-and-run` |

**Check the download.** Compare its SHA-256 with `SHA256SUMS.txt` in the release:

```powershell
Get-FileHash .\Undercurrent-Setup-0.3.0-x64.exe
```

**Your data** is stored outside the program folder, so upgrades keep it: `%APPDATA%\Undercurrent` on Windows, `~/Library/Application Support/Undercurrent` on macOS, `~/.config/Undercurrent` on Linux. To remove everything, uninstall the app and delete that folder.

## 2. From source

Needs Python 3.11 or newer and Node.js 20 or newer.

Windows:

```powershell
.\install.ps1
```
```powershell
.\run.ps1
```

macOS or Linux:

```bash
./install.sh && ./run.sh
```

Open http://127.0.0.1:8000. The real-data workspace opens without signing in. On first use it unpacks the SEC records that ship with the application, which takes a few seconds. The switch at the top of the sidebar leads to the synthetic sandbox. The install script creates `.venv`, writes `.env` with a random signing key, builds the interface, generates the sample data and trains the models. The data and model step took about two minutes on the development laptop.

Add `-Dev` (Windows) for the test tools. On macOS, LightGBM needs OpenMP: `brew install libomp`.

**Personas of the sandbox in demo mode**

| Name | Username | Role |
|---|---|---|
| Rowan Ellery | `analyst` | Analyst |
| Jun Okafor | `officer` | Credit officer, approves |
| Platform Admin | `admin` | Settings, backups, reset |
| Audit Viewer | `viewer` | Read only |

## 3. Docker with PostgreSQL

```powershell
docker compose up --build
```

CI builds the image on every change to the main branch. The complete Compose stack has not been run for this release. Treat it as a starting point.

## 4. Settings

Every setting is optional. `.env.example` lists them all.

| Variable | Default | Meaning |
|---|---|---|
| `UC_HOST`, `UC_PORT` | `127.0.0.1`, `8000` | Address. Keep loopback in demo mode, which has no passwords |
| `UC_SECRET_KEY` | random at start | Signs sessions. Without a fixed value, everyone is signed out on restart |
| `UC_AUTH_MODE` | `demo` | `password` requires passwords: `python -m undercurrent set-password <user> <password>` |
| `DATABASE_URL` | SQLite file | PostgreSQL: `postgresql+psycopg://…` |
| `UC_DATA_DIR`, `UC_ARTIFACT_DIR` | `./data`, `./artifacts` | Where data and models are stored |
| `UC_SEED`, `UC_N_GROUPS` | `20261122`, `600` | Sample data. 150 to 3,000 groups |
| `AI_PROVIDER` | `none` | `ollama` for a local model. See [AI_GOVERNANCE.md](AI_GOVERNANCE.md) |
| `SEC_USER_AGENT` | empty | Your contact line for the SEC, for example `Your organisation contact@example.org`. Needed to look for new data sets and to check filings against their originals. Without it nothing is requested. See [REAL_DATA.md](REAL_DATA.md#10-refresh-and-reproduce) |
| `UC_CHAIN_LIVE` | `true` | `false` turns off reading public contracts |
| `UC_CHAIN_RPC_URL` | public node | Your own Ethereum node |
| `UC_MAX_UPLOAD_MB` | `10` | Upload limit |

Commands: `python -m undercurrent bootstrap | analytics | serve | info | verify-audit | set-password | real`. The last one takes `status`, `refresh` or `check <filing>`.

## 5. Upgrade, back up, reset

* **Upgrade:** install the new version over the old one, or pull and run the install script again. Missing tables and columns are added at start-up. If *Settings* says that a refresh is pending, an administrator presses *Re-run analytics*.
* **v0.2 to v0.3:** a v0.2 database opens and keeps your records. Press *Re-run analytics* once. The new sources (bonds, guarantees, collateral, derivatives, digital assets) are only there after *Settings → Rebuild dataset*. That replaces the sample data and all workflow records. Make a backup first if you want to keep them.
* **v0.3 to v0.4:** nothing to convert. Stress runs from v0.3 stay readable and are marked *data or method changed*, because the stress method was corrected. Run the scenario again, or press *Re-run analytics*.
* **v0.4 to v0.5:** nothing to convert. The sandbox keeps its data. The real workspace creates its own database beside it. Old addresses still open the sandbox pages they named.
* **Back up and restore:** *Settings → Backups*. A restore is applied at the next start.
* **Reset:** *Settings → Reset demo workflow* clears cases, investigations and reviews, and keeps data and models.

## 6. Reproduce the sample environment and screenshots

The same seed gives the same data, models and results.

```powershell
.\.venv\Scripts\python -m undercurrent bootstrap
```
```powershell
.\.venv\Scripts\python -m undercurrent serve
```

In a second window, walk through the real workspace (15 checked steps, read-only) and the complete sandbox workflow (19 checked steps). Then capture the screenshots of the documentation, which needs Node.js 22 and Edge or Chrome.

```powershell
.\.venv\Scripts\python scripts\real_workflow.py
```
```powershell
.\.venv\Scripts\python scripts\demo_workflow.py --leave-open
```
```powershell
node scripts\capture_screenshots.mjs
```

[RESULTS.md](RESULTS.md) is generated, too. This checks it against your own run:

```powershell
.\.venv\Scripts\python scripts\report_results.py --check
```

## 7. Troubleshooting

| What you see | Cause and fix |
|---|---|
| *running scripts is disabled on this system* | PowerShell policy. Run `powershell -ExecutionPolicy Bypass -File .\install.ps1` |
| *Python 3.11 or newer is required* | Install it from [python.org](https://www.python.org/downloads/) and open a new terminal |
| The page is empty, but `/docs` works | The interface was not built. Install Node.js 20+ and run the install script again |
| *address already in use* | Another program uses port 8000: `.\run.ps1 -Port 8010` |
| *DLL load failed … filename or extension is too long* | Windows path limit. Move the project to a short folder such as `C:\src\undercurrent` |
| `libomp.dylib` not found (macOS) | `brew install libomp` |
| Signed out after every restart | Set `UC_SECRET_KEY` in `.env` |
| *The SEC asks automated clients to identify themselves* | Set `SEC_USER_AGENT` in `.env` to your own contact line and restart. The stored records keep working without it |
| *The SEC refused this request* | The contact line is missing or not accepted. Check `SEC_USER_AGENT` |
| *Read the current state* fails with 502 | No network, or the public node is busy. The last stored values stay on screen. Try again later or use your own node |
| *Try again in … seconds* | The public node is shared, so live reads are at least 15 seconds apart |
| Ollama is shown as unavailable | Start Ollama, pull a model, then use *Settings → Local AI → Test connection*. Everything else keeps working |
| "Loss figures" take a few seconds after a change | They are simulated again, because the stored ones describe the earlier book |
| The desktop app stays on the start screen | Choose *Open logs*. On Windows they are in `%APPDATA%\Undercurrent\logs` |
| The project folder is in OneDrive, Dropbox or iCloud | Sync tools can lock or duplicate database and Git files. Use a folder that is not synchronised |

Still stuck? Open an issue with the version (*Settings → System*), what you did and the log lines. Remove personal paths first.

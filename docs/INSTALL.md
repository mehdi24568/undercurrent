# Install, configure and troubleshoot

## 1. Desktop app

Download the file for your system from the [latest release](https://github.com/mehdi24568/undercurrent/releases/latest). Nothing else is needed.

| System | Steps |
|---|---|
| **Windows 10/11, 64-bit** | Run `Undercurrent-Setup-<version>-x64.exe`. Windows shows *"Windows protected your PC"* because the file is not signed: choose *More info → Run anyway*. No administrator rights are needed |
| **macOS, Apple silicon** | Open `Undercurrent-<version>-mac-arm64.dmg` and drag the app to Applications. The first start is blocked, because the app is not notarised: open *System Settings → Privacy & Security* and choose *Open Anyway*. Intel Macs are not supported |
| **Linux, 64-bit** | `chmod +x Undercurrent-<version>-linux-x86_64.AppImage`, then run it. If your system has no FUSE 2, add `--appimage-extract-and-run` |

**Check the download.** Compare its SHA-256 with `SHA256SUMS.txt` in the release:

```powershell
Get-FileHash .\Undercurrent-Setup-1.0.1-x64.exe
```

**Your data** is stored outside the program folder: `%APPDATA%\Undercurrent` on Windows, `~/Library/Application Support/Undercurrent` on macOS, `~/.config/Undercurrent` on Linux. An update keeps it. To remove everything, uninstall the app and delete that folder.

## 2. From source

Needs Python 3.11 or newer and Node.js 20 or newer.

```powershell
.\install.ps1
```
```powershell
.\run.ps1
```

On macOS or Linux: `./install.sh && ./run.sh`. Then open http://127.0.0.1:8000.

The first start unpacks the records of WhiteHorse Finance and reads the markets in the background. It took over a minute on a computer whose antivirus program examined the new app; later starts took six seconds. If no window comes up, the app starts itself once more.

## 3. Docker

```powershell
docker compose up --build
```

Then open http://localhost:8000. CI builds the image on every change of the main branch; it does not start it. If other computers can reach the port, set `UC_ACCESS_KEY` first and put HTTPS in front ([SECURITY.md](../SECURITY.md#who-may-talk-to-the-service)).

## 4. Settings

Everything is optional. In the application, *Settings* holds the SEC contact, the automatic reading of markets, the theme and your portfolios. The rest is set by variables or a `.env` file; `.env.example` lists them.

| Variable | Default | Meaning |
|---|---|---|
| `UC_HOST`, `UC_PORT` | `127.0.0.1`, `8000` | Address |
| `UC_DATA_DIR` | `./data` | Where everything is stored |
| `UC_MAX_UPLOAD_MB` | `200` | Largest file |
| `UC_ONLINE` | `true` | `false`: nothing is asked from the internet |
| `UC_ACCESS_KEY` | empty | A key that a browser has to present once: `/?key=…` |
| `SEC_USER_AGENT` | empty | Your contact for the SEC, such as `Your organisation contact@example.org`. Can also be entered in *Settings* |
| `UC_CHAIN_RPC_URL` | a public node | Your own Ethereum node |
| `UC_LOG_LEVEL` | `INFO` | How much is logged |

**Command line**

```powershell
.\.venv\Scripts\python -m undercurrent portfolios list
```
```powershell
.\.venv\Scripts\python -m undercurrent import "C:\Data\loans.xlsx" --date 2026-09-30 --currency USD
```
```powershell
.\.venv\Scripts\python -m undercurrent markets refresh
```

`portfolios` also takes `open`, `refresh`, `history` and `check` with a lender's CIK.

## 5. Check a running copy

Walk through it in 15 steps. The script recomputes the totals itself, imports a small list of loans and removes it again:

```powershell
.\.venv\Scripts\python scripts\walkthrough.py
```

Take the pictures of this documentation, which needs Node.js 22 and Edge or Chrome:

```powershell
node scripts\capture_screenshots.mjs
```

## 6. Update, back up, remove

* **Update:** install the new version over the old one, or pull and run the install script again.
* **From 0.x:** version 1.0 starts with a new workspace. It does not open the old database, which held the synthetic bank. The files `undercurrent.db` and `real.db` and the folders beside them stay in the data folder. Delete them if you do not need them.
* **Back up:** close the application and copy the data folder.
* **Remove one portfolio or table:** *Settings → Portfolios*, or *Remove* on the page of a table.

## 7. Troubleshooting

| What you see | Cause and fix |
|---|---|
| *running scripts is disabled on this system* | PowerShell policy. Run `powershell -ExecutionPolicy Bypass -File .\install.ps1` |
| *Python 3.11 or newer is required* | Install it from [python.org](https://www.python.org/downloads/) and open a new terminal |
| The page is empty, but `/docs` works | The interface was not built. Install Node.js 20+ and run the install script again |
| *address already in use* | Another program uses port 8000: `.\run.ps1 -Port 8010` |
| *This server answers only on this computer* | You opened it by another name than `localhost` or `127.0.0.1` |
| Markets stay empty | No network, or a proxy blocks the sources. The page names each source that failed |
| *Look for new data* cannot be pressed | The SEC needs a contact: *Settings → Contact for the SEC* |
| *The SEC refused this request* | The contact is not accepted. Use a name and a working e-mail address |
| A file is refused | The message says why. [IMPORT.md](IMPORT.md) lists what can be read |
| An import has the wrong amounts | Look at unit, decimal mark and currency in step 2 of the import, then import again |
| The desktop app stays on the start screen | Choose *Open logs*. On Windows they are in `%APPDATA%\Undercurrent\logs` |
| The data folder is in OneDrive, Dropbox or iCloud | Sync tools can lock database files. Use a folder that is not synchronised |

Still stuck? Open an issue with the version (*Settings*), what you did and the log lines. Remove personal paths first.

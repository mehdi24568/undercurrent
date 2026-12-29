# Security policy and security model

## Reporting a vulnerability

Please report suspected vulnerabilities privately, using GitHub's **private vulnerability reporting** on this repository (Security tab → *Report a vulnerability*). Do not open a public issue for security problems. Include steps to reproduce, the version (Settings → System, or `GET /api/health`) and the impact you expect. We aim to acknowledge reports within five working days. This is a demonstration project without a bug bounty.

**Supported versions:** the latest release only.

## Responsible-use boundaries

* **Decision support only.** Undercurrent recommends; people decide. No endpoint changes a credit limit, rating or facility, and nothing acts on a model output automatically.
* **Four-eyes.** A decision case can be approved only by a `credit_officer` or `admin` who did not draft, edit or submit its memo. An investigation can be approved only by one who did not work on it. Both store a fingerprint of the content that was reviewed. This is enforced on the server and tested.
* **Verification gate.** Memo claims whose figures are unsupported or mis-cited block submission, unless the analyst records a justification of at least 20 characters. The justification is audited.
* **No financial action.** The product cannot trade, pay, hold assets, sign transactions or handle private keys, and the assistant has no tool that changes data.
* **Typed uncertainty.** Claims are observed, calculated, model, inference, hypothesis, recommendation or missing. Hypotheses come with benign alternatives, and the memo never asserts fraud.
* **Not an AML or financial-crime system.** Investigations are analytical workspaces. Regulated financial-crime processes need dedicated controls, validation and regulatory assessment.
* **Synthetic data** is labelled on every page and in every export of the sandbox. The real workspace holds public SEC records in a separate database, and a missing record is reported, never replaced.

## Authentication and authorisation

| Mode | Behaviour |
|---|---|
| `UC_AUTH_MODE=demo` (default) | Persona sign-in without a password, for local demonstration only. The server binds to `127.0.0.1`. |
| `UC_AUTH_MODE=password` | Passwords hashed with scrypt (n = 2¹⁴, r = 8, p = 1, 16-byte salt); set them with `python -m undercurrent set-password`. |

* **Real workspace in demo mode:** readable without signing in, because the records are public. Looking for new data and checking a filing need a header that other websites cannot send unasked. In password mode, reading needs a sign-in and both actions need the analyst role.
* Session tokens are HMAC-SHA256-signed with `UC_SECRET_KEY`, carry user, role, expiry and a random ID, and are compared in constant time. The desktop app generates a persistent secret on first run (`config.json` in the user-data folder, file mode 0600 where supported).
* **Roles:** `viewer` (read-only), `analyst` (triage, investigations, cases, uploads, imports, entity decisions and merges, scenarios, public-ledger readings), `credit_officer` (also approve and return), `admin` (also AI settings, value baselines, backups, restore, demo reset, analytics re-run). Every mutating endpoint declares its permission, and tests cover refusals. The list is in [docs/API.md](docs/API.md).

## Desktop application boundary

* The backend binds to **127.0.0.1 only**, on a port chosen at start-up.
* **Per-session token:** every HTTP request must present the token, as an httpOnly `SameSite=Strict` cookie set by the shell or as a header. Browsers and other local processes are refused (`403`), and a test covers this.
* **Renderer hardening:** context isolation on, Node integration off, sandbox on; navigation is restricted to the backend origin; new windows are denied (https links open in the system browser); `<webview>` is blocked; all permission requests (camera, microphone, geolocation, notifications) are denied.
* **IPC** exposes four operations (app info, open logs, open data folder, restart service). Handlers verify the sender's origin, and no file paths are accepted from the page.
* **Content Security Policy** on every response: `default-src 'self'`, no inline scripts, `frame-ancestors 'none'`. The splash screen has its own strict CSP.
* No secrets are embedded in the frontend or the installer. Developer tools are disabled in release builds.
* **Unsigned builds.** Release artifacts are not code-signed unless a certificate is supplied at build time (see [docs/RELEASE.md](docs/RELEASE.md)). Windows SmartScreen will warn on unsigned installers.

## Data handling

* **User data** lives in the OS application-data folder, never in the installation directory; uninstalling does not delete it. *Settings → Reset demo* clears workflow data; *Rebuild dataset* regenerates everything.
* **Uploads and imports:** CSV (UTF-8) or XLSX, a size limit (`UC_MAX_UPLOAD_MB`, default 10) and a row limit; parsed in memory and never executed. Every row is validated, and rejected rows are kept with their reasons. Values, mappings and SHA-256 hashes are stored with a source document.
* **Backups** use SQLite's online backup API. Restore archives are validated (expected members, no absolute or `..` paths) and applied at the next start.
* **Input validation:** Pydantic models with length and range limits on every request body; identifiers are pattern-checked (for example graph node IDs).
* **Output encoding:** HTML exports escape all content (tested); the frontend never renders server HTML. CSV exports neutralise cells that a spreadsheet would run as a formula.
* **Paths:** file locations on the server are shown to administrators only.
* **Headers:** CSP, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Cache-Control: no-store` on the API.
* **Artifacts:** analytics panels are integrity-checked (SHA-256 recorded in the database) before they are loaded, and are produced locally, never downloaded.
* **Logs** hold technical events (requests, timings, errors), not financial records; they rotate at 2 MB × 3.

## Outbound connections

The product makes no connection on its own. There are three that a person can start:

| Connection | Sent | Controls |
|---|---|---|
| SEC (`www.sec.gov`, `data.sec.gov`), on *Look for new data* or a check of a filing | The contact line you set as `SEC_USER_AGENT`, and which public files to read. The SEC also sees your network address | Off until the contact line is set. These two addresses only, HTTPS with certificate checks, at least 0.25 s between requests, four attempts, archive checksums, one refresh at a time |
| Public Ethereum node, on *Read the current state* | Which public contracts to read. The operator also sees your network address | HTTPS with certificate checks, four read methods allowed in code, reply limit 512 KB, one reading at a time and at most every 15 seconds, audit entry. Off with `UC_CHAIN_LIVE=false` |
| Language model, if an administrator configured one | The question and the selected evidence | Loopback only, unless remote addresses are explicitly allowed |

Files from the SEC are parsed as text or as XML without entities, and are never executed. Replies from a node are untrusted input: lengths and types are checked, token names are treated as text, and nothing from the ledger is ever executed.

## AI-specific controls

* **Optional.** With no model, deterministic composition keeps every workflow working. Each output states what produced it: deterministic, or a local model with its name.
* **Local by default.** Ollama addresses must be loopback unless `UC_ALLOW_REMOTE_AI=true`. Cloud providers (Anthropic, OpenAI-compatible) are configured only through environment variables on server deployments. They are not exposed in the desktop app and have not been tested against live services.
* **Read-only.** Models get evidence or read-only tool outputs, never write tools. Calls to tools that were not offered are refused and recorded.
* **Untrusted content.** Text from documents and records is stripped of control characters, scanned for instruction-like patterns (neutralised and reported), and fenced in a `<data>` block that the system prompt tells the model never to obey.
* **Verification.** Every figure in AI output is checked against the evidence it cites. Value, sign, unit, date and name must match. What fails is flagged and blocks memo submission. An answer that consulted no data is marked unsupported.
* **Adversarial tests** (`backend/tests/test_ai_safety.py`) cover fabricated figures, injected instructions, conflicting sources, stale evidence, write-tool attempts, remote-address rejection and unavailable models.

## Audit

`audit_log` is append-only and hash-chained: each entry stores the SHA-256 of its content plus the previous hash. `GET /api/audit` and `python -m undercurrent verify-audit` re-verify the chain, and a test tampers with a row and asserts detection. Logged actions include sign-in, triage, investigations (open, findings, tasks, status, export, escalation, AI assistance), cases, memos, approvals, exports, copilot questions, uploads, imports, entity decisions, scenario runs, settings changes, value baselines, backups, restores, demo resets and analytics runs.

## Secrets and dependencies

* No secrets are in the repository. `.env` is git-ignored, and `.env.example` documents every variable.
* Python dependencies are pinned in `backend/requirements.lock`; npm dependencies are locked by `package-lock.json` in `frontend/` and `desktop/`. CI runs `pip-audit` and `npm audit` (advisory).

## Not production-ready

The controls above reduce risk in a local demonstration. They do not make this a production system. **Do not load real customer or personal data into this build.**

An institution would still need:

| Area | Missing today |
|---|---|
| Identity | Single sign-on, multi-factor sign-in, account lockout, sign-in rate limits. Demo sign-in has no passwords |
| Access | Row-level permissions, separation between clients, periodic access reviews |
| Data | Encryption at rest, managed keys, retention and deletion rules, a privacy assessment |
| Audit | Write-once storage. The chain sits in the database it protects, so someone with full database access could rebuild it. Central log collection |
| Operations | TLS termination, monitoring, tested recovery, a job queue, a service-level commitment |
| Supply chain | Signed packages, a software bill of materials, dependency audits that block a release (they are advisory now) |
| Assurance | A penetration test, independent model validation, legal and regulatory review |

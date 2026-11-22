# Security, governance and responsible use

## Responsible-use boundaries

* **Decision support only.** Undercurrent recommends; credit officers decide. No endpoint changes a credit limit, rating or facility.
* **Four-eyes.** A case can be approved only by a `credit_officer` or `admin` who did not draft, edit or submit its memo; this is enforced server-side and covered by tests.
* **Verification gate.** Memo claims whose figures do not match cited evidence block submission unless the analyst records a justification of at least 20 characters, which is audited.
* **Labelled uncertainty.** Claims are typed (observed, calculated, model, inference, hypothesis, recommendation, missing). Hypotheses always come with benign alternatives; the memo never asserts fraud.
* **Synthetic-data notice** on every page and every export.

## Authentication and authorisation

| Mode | Behaviour |
|---|---|
| `UC_AUTH_MODE=demo` (default) | Persona sign-in without a password, for local demonstration only. The server binds to `127.0.0.1` by default. |
| `UC_AUTH_MODE=password` | Passwords hashed with **scrypt** (n=2¹⁴, r=8, p=1, 16-byte salt); set them with `python -m undercurrent set-password <user> <password>`. |

* Session tokens are HMAC-SHA256-signed (`UC_SECRET_KEY`), carry user, role, expiry and a random ID, and are checked in constant time. Without a configured key an ephemeral key is generated, so tokens expire on restart. The install scripts write a random key to `.env`.
* **Roles:** `viewer` (read-only), `analyst` (cases, uploads, entity review, scenarios), `credit_officer` (+ approve and return), `admin` (+ analytics re-run). Every mutating endpoint declares its permission.
* SSO (OIDC) and row-level data isolation per business unit are roadmap items.

## Data handling

* **Uploads:** `.csv` (UTF-8) or `.xlsx` only, with a magic-byte check for xlsx, a size limit (`UC_MAX_UPLOAD_MB`, default 10), at most 200 rows, and numeric validation. Files are parsed in memory and never executed or stored as files; values, mapping and SHA-256 are stored. Committing requires explicit confirmation when high-severity issues exist.
* **Input validation:** Pydantic models with length and range limits on every request body; scenario parameters bounded; evidence IDs pattern-checked.
* **Output encoding:** the HTML memo export escapes all content (tested: no `<script>`); the frontend never renders server HTML (the copilot's light markdown is parsed into React elements).
* **Headers:** CSP (`default-src 'self'`, no inline scripts), `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, and `Cache-Control: no-store` on the API.
* **CORS** is limited to the Vite dev origins.
* **Model artifacts:** the panel artifact is integrity-checked (SHA-256 recorded in the database) before it is unpickled; artifacts are produced locally by the bootstrap, never downloaded.

## AI-specific controls

* Providers are **optional and replaceable** (Anthropic Claude via the official SDK, or any OpenAI-compatible endpoint, including self-hosted models). With none configured, the deterministic composer and intent router keep every workflow working, and the UI shows which mode produced each output.
* The LLM sees only the evidence pack or read-only tool outputs; it has **no write tools** and cannot change data, cases or approvals.
* Every number in an AI output is checked against its sources; unverifiable figures are flagged in the UI and block submission.
* Refusals and truncation are detected (`stop_reason`) and fall back to the deterministic composer with a visible warning; server-side refusal fallbacks are enabled for Claude.
* Data sent to an external provider is the evidence pack for one obligor. For confidential data, use a self-hosted OpenAI-compatible model (`AI_PROVIDER=openai`, `OPENAI_BASE_URL=http://localhost:…`).

## Audit

`audit_log` is append-only and hash-chained: each entry stores the SHA-256 of its content plus the previous hash. `GET /api/audit` and `python -m undercurrent verify-audit` re-verify the chain; a test tampers with a row and asserts detection. Logged actions: sign-in, case create, draft, edit, submit, approve, return, export, copilot questions, uploads, entity decisions, scenario runs, analytics runs, bootstrap.

## Secrets and dependencies

* No secrets in the repository; `.env` is git-ignored and `.env.example` documents every variable.
* Python dependencies are pinned in `backend/requirements.lock`; npm dependencies in `frontend/package-lock.json`. CI runs `pip-audit` and `npm audit --omit=dev` (advisory).

## Known gaps (not production-ready)

Demo mode has no passwords; there is no rate limiting or account lockout, and no SSO, encryption at rest or multi-tenancy. The audit chain lives in the same database it protects, the in-process background jobs have no queue, and there is no penetration test. These are explicit v0.2 / v1.0 items in ROADMAP.md.

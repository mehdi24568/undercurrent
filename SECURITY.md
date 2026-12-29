# Security

## Reporting a vulnerability

Please report privately, using GitHub's **private vulnerability reporting** on this repository (Security tab → *Report a vulnerability*). Do not open a public issue. Include steps to reproduce, the version (*Settings*, or `GET /api/health`) and the impact you expect. We aim to acknowledge reports within five working days. There is no bug bounty.

**Supported versions:** the latest release only.

## What it is made for

One person, on their own computer. There are no user accounts: whoever can use the computer account can read the data. Undercurrent cannot trade, pay, hold assets, sign transactions or handle private keys. It is not an AML or regulatory reporting system.

## Who may talk to the service

| Situation | Protection |
|---|---|
| Source installation (default) | Listens on `127.0.0.1` only, and refuses requests that call it by another name, so a website cannot reach it through its own domain |
| Desktop app | The same, and every request must carry a token that exists for one session. Browsers and other programs get `403` |
| A server that others can reach | Set `UC_ACCESS_KEY` and put HTTPS in front. The key is one secret for everybody, not a user account |

Requests that change something or ask a source need a header that other websites cannot send. Tests cover each of these refusals.

## Desktop app

* Context isolation on, Node integration off, sandbox on. Navigation is limited to the local service; other links open in the system browser. Camera, microphone, location and notifications are refused. `<webview>` is blocked.
* The page can call a few shell functions, such as opening the data folder. Each checks who is asking, and none accepts a file path.
* A strict Content Security Policy on every answer: no inline scripts, no foreign sources, no frames.
* Packages are **not signed** with a certificate ([RELEASE.md](docs/RELEASE.md#5-signing)). Compare the checksum of your download.

## Connections to the internet

| To | When | What is sent |
|---|---|---|
| State Street, New York Fed, U.S. Treasury, European Central Bank | On start, and when *Markets* is opened more than three hours later. Can be switched off in *Settings* | Which public files to read |
| Kraken | While the page *Live prices* is open | Which public prices to read |
| SEC (`www.sec.gov`, `data.sec.gov`) | When you look for reports or compare one with its original | Your contact line, and which public files to read. Nothing without a contact |
| A public Ethereum node | When you press *Read now* on the page *On-chain funds* | Which public contracts to read |
| An address you enter | When you fetch it | The address |

Each of them sees your network address, as every website does. **Nothing about your portfolios or files is sent to anyone.** Certificates are always checked. `UC_ONLINE=false` switches all of it off.

The client for Ethereum allows four read methods and nothing else. Its answers are limited to 512 KB and treated as untrusted text.

## Files you import

A file can come from anywhere, so it is treated as hostile:

* Limits: 200 MB, two million lines, 2,000 columns, 1.5 GB once unpacked, so that a small archive cannot fill the memory.
* Read, never executed. Macros and formulas are ignored. XML with entity definitions is refused. SQLite files are opened read-only.
* An address must lead to the public internet. Private networks, this computer and redirects into them are refused.
* Column names never become part of a database command; filters are passed as parameters.
* The interface shows every text as text.

Files are stored unencrypted in the data folder, with the rights of your user account. Removing a portfolio or table deletes its database, and the stored copy of the file with the last one that uses it. A file you looked at and did not import is deleted at the next start.

## Secrets

The repository contains none. `.env` is ignored by Git, and `.env.example` lists every variable. The access key is compared in constant time and kept in the browser as a hash in an `HttpOnly` cookie. The log records requests, timings and errors, not the content of your files.

Dependencies are pinned in `backend/requirements.lock` and the two `package-lock.json` files. CI runs `pip-audit` and `npm audit`; their results are advisory.

## What an institution would still need

| Area | Missing |
|---|---|
| Identity and access | Accounts, single sign-on, roles, separation between teams |
| Data | Encryption at rest, retention rules, a privacy assessment |
| Traceability | A tamper-proof log of who did what. The activity list is a convenience |
| Operations | Monitoring, tested recovery, more than one user at a time, a service-level commitment |
| Supply chain | Signed packages, a software bill of materials, audits that block a release |
| Assurance | A penetration test, legal and regulatory review |

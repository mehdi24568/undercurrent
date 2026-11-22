# Contributing

Thank you for considering a contribution. Undercurrent is decision-support software for finance, so correctness, traceability and honesty about limitations matter more than feature count.

## Ground rules

* **No real customer, personal or confidential data** in the repository, issues or tests. The bundled data is synthetic and must stay that way.
* **Numbers must be traceable.** A new metric needs a definition in `analytics/definitions.py`, a test that recomputes it, and a place in the data dictionary.
* **No look-ahead.** Anything used for a decision at date *t* must have been available (recorded) by *t*. Use the knowledge frame, not the effective panel, for models and signals.
* **Don't overstate.** Label results as measured, calculated, estimated or not measured, and keep synthetic results separate from public-data benchmarks.
* **AI stays optional and read-only.** New AI features need a deterministic fallback, evidence citations, verification, and adversarial tests in `tests/test_ai_safety.py`.

## Development setup

```powershell
.\install.ps1
```
```powershell
.\.venv\Scripts\python -m undercurrent serve --reload
```
```powershell
cd frontend; npm run dev
```

The desktop shell runs against the repository's environment with `cd desktop; npm install; node node_modules\electron\install.js; npm start`.

## Checks (run before opening a pull request)

```powershell
cd backend; ..\.venv\Scripts\python -m ruff check .; ..\.venv\Scripts\python -m pytest
```
```powershell
cd frontend; npm run lint; npm run typecheck; npm test; npm run build
```

CI runs the same checks on Ubuntu and Windows.

## Pull requests

* Keep changes focused, and explain the user, problem and evidence of value for new capabilities.
* Update `CHANGELOG.md`, and update the model card or data dictionary when metrics or definitions change.
* For schema changes, add only nullable columns or new tables (applied by `db.migrate()`), or propose an explicit migration.
* Security issues: see [SECURITY.md](SECURITY.md). Do not open public issues for vulnerabilities.

By contributing you agree that your contributions are licensed under the Apache License 2.0 (see [LICENSE](LICENSE)).

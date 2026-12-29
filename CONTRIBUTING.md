# Contributing

Thank you for considering a contribution. People may act on what Undercurrent shows, so correctness, traceability and honesty about limits matter more than the number of features.

## Ground rules

* **Real records only.** No generated companies, positions or prices in the product. Tests use genuine source lines, recorded answers, and small tables written by hand whose result can be checked by hand.
* **No private data** in the repository, issues or tests. A file you attach to an issue is public.
* **Every figure carries its evidence:** kind, method, inputs and source. A figure without them does not leave the service.
* **Do not fill gaps.** A missing value stays missing, a failed source is named, and a total that does not agree is shown with its difference. Never adjust data or tolerances to make a check pass.
* **Similar is not equal.** Two names become one company only if a record says so.
* **Call things what they are.** A fund is not the index it follows, and a tokenised share is not the share.
* **Free and public sources**, read slowly, within their terms and without an account.

## Development

```powershell
.\install.ps1 -Dev
```
```powershell
.\.venv\Scripts\python -m undercurrent serve
```
```powershell
cd frontend; npm run dev
```

The desktop shell runs against this environment with `cd desktop; npm install; node node_modules\electron\install.js; npm start`.

## Checks before a pull request

```powershell
cd backend; ..\.venv\Scripts\python -m ruff check . ../scripts; ..\.venv\Scripts\python -m pytest
```
```powershell
cd frontend; npm run lint; npm run typecheck; npm test; npm run build
```
```powershell
.\.venv\Scripts\python scripts\check_docs.py
```

The last one checks that links work, that every route, table, fund and publisher is documented, and that the version is the same everywhere. CI runs all of them on Ubuntu and Windows.

If an answer of the service changes, record the ones the interface tests use again:

```powershell
.\.venv\Scripts\python scripts\record_ui_answers.py
```

## Common additions

| To add | Change | Test with |
|---|---|---|
| A file format | A reader in `files/read.py` that returns sheets of raw cells | A small file, a damaged one, and one that is too large |
| A market series | An entry in `markets/catalogue.py`; a reader in `feeds.py` if the layout is new | A recorded answer of the source |
| A rule for reading schedules | `credit/generic.py` | `scripts/build_library.py`: more lenders must agree with their totals, and none that agreed may stop doing so |

Update `CHANGELOG.md` and the document concerned. Security problems: see [SECURITY.md](SECURITY.md).

By contributing you agree that your contributions are licensed under the Apache License 2.0 (see [LICENSE](LICENSE)).

# Data

## 1. What ships, and what it is not

Undercurrent ships with a **synthetic, machine-generated universe**. Every organisation, person, figure, filing and document in it is fictional. Names are built from invented morphemes; resemblance to a real company is coincidental. The as-of date is **30 September 2026 (2026Q3)**. The demo lender is **Halvane Bank N.A.** (fictional), with synthetic Tier 1 capital of USD 3.0bn. The UI shows a *Synthetic data* marker on every page.

Regenerate with `python -m undercurrent bootstrap` (seed `UC_SEED`, default `20261122`; size `UC_N_GROUPS`, default 600).

## 2. The data-generating process (summary)

* **600 obligor groups** in 11 sectors and 6 countries; 390 (65%) sponsor-backed across 23 sponsors. Legal entities include holdcos, opcos, subsidiaries (some < 100% owned) and receivables SPVs.
* **Latent credit health** per group follows an AR(1) with persistent quality, a synthetic macro factor shaped after 2018–2026 (pandemic shock, rate-hiking cycle, easing), sector stress episodes and idiosyncratic noise.
* **Financials** (25 line items per quarter) follow from health: revenue growth and margin load on it, interest follows facility terms (floating legs reprice), cash flows through working capital, capex, amortisation and revolver draws, with PIK toggles, covenant tests (step-downs, waivers with resets), sponsor equity support, and **sponsor fatigue** after portfolio defaults.
* **Default** occurs on liquidity exhaustion, deep distress with sub-1× cover, covenant acceleration, or a small unpredictable jump-to-default. In the shipped universe, 136 of 600 groups default over 2018–2026; annual rates are 2.0% (2019), 5.5% (2020), 4.1% (2021), 1.7% (2022), 4.7% (2023), 4.5% (2024), 2.7% (2025) and 3.1% annualised (2026 to Q3), deliberately higher than a bank's typical corporate book so the models have enough events to learn from.
* **Contagion:** customer defaults and deep distress shock suppliers' health and revenue, in proportion to estimated dependence.
* **Hidden leverage:** 17 groups (including the showcase) fund themselves off balance sheet through receivables SPVs and factoring, inflate adjusted EBITDA and receivables, and omit those claims from their debt schedules. About two thirds leave a trace in data the bank can see.
* **Showcase obligor:** *Varrow Motion Systems* (auto components, sponsor Ashgrove Partners). Its off-balance-sheet financing starts in 2024Q4 and its health declines from 2025. It is scripted to still be performing at the as-of date, so the workflow shows an *emerging* case.
* **Lending structures:** private-credit unitranches held by clubs of funds, bank club deals with co-lenders and notes, covenant-lite TLBs with springing revolver covenants; nine funds, of which the bank finances six through back-leverage facilities (advance 50–65%, bank share 20–35%).

## 3. Raw sources (as the bank would receive them)

| File | Content | Deliberate imperfections |
|---|---|---|
| `registry/corporate_registry.csv` | Legal entities, registration numbers, parent and ownership % | Master data, clean |
| `loan_system/facility_extract.csv` | Our facilities by quarter: commitment, drawn, margin, covenants, syndicate, grade, status | Booked names vary; registration number missing on 25% |
| `fund_reports/lookthrough_<fund>.csv` | Financed funds' holdings: par, fair value, PIK, non-accrual, fund-reported EBITDA, leverage, cover | Each fund's own naming and industry taxonomy; amounts in USD |
| `collateral_registry/filings.csv` | UCC-style filings: debtor, secured party, collateral, date | Names abbreviated or misspelt; agents rather than lenders |
| `borrower_reporting/packages.csv` | Quarterly statements as reported | Three label styles; 15% report in USD thousands; ~0.8% contain a ×1000 slip; some items missing |
| `borrower_reporting/debt_schedules.csv` | Instrument-level debt per borrower | Off-balance-sheet items omitted (by design of the DGP) |
| `trade/dependencies.csv` | Supplier → customer revenue-share estimates | Vendor data: noisiest names, estimated shares, confidence labels |
| `events/credit_events.csv` | Breaches, waivers, PIK toggles, late reporting, management changes, defaults | Public default notices for non-borrowers |
| `macro/macro_quarterly.csv` | Base rate, GDP growth, HY spread | **Stylised synthetic path, not real observations** |

`raw/MANIFEST.json` records the SHA-256, row count and size of every file, plus generator version and seed. Ground truth (`data/truth/`: true entity links, hidden-leverage cases, true dependencies, injected data-quality errors) is **used only for evaluation** and never read by the product.

## 4. Ingestion and data quality

1. **Register** each file as a `source_document` (path, SHA-256, rows). Every stored row references its source document.
2. **Resolve entities** once per distinct (source, raw name). Each decision is persisted as an alias with confidence, method, the top three candidates and per-feature reasons. Mid-confidence matches wait in the **analyst review queue**; confirming one re-links every holding, filing, trade link, facility and event that used the name.
3. **Spread** packages: labels map to the 25-item canonical chart of accounts by exact synonym, normalised synonym, or fuzzy match (≥ 86), with method and confidence recorded; units are scaled to USD m.
4. **Validate:** accounting identities (gross profit, EBIT, adjusted EBITDA, balance sheet), sign checks, required items, and isolated ×1000 slips relative to adjacent quarters. Slips are auto-corrected and flagged pending confirmation (39 in the demo build); other issues stay open.
5. **Upload path:** analysts can upload a reporting package (CSV/XLSX). The same spreading and validation run, the mapping is previewed, comparison with the prior quarter flags suspected unit errors, and an analyst commits it (restatements keep the prior values).

## 5. External data (optional)

* **Public benchmark:** `scripts/benchmark_public.py` downloads the UCI Polish companies bankruptcy dataset (DOI 10.24432/C5F600) into `data/external/` on demand; it is not redistributed. See MODEL_EVALUATION.md §4.
* **Not included:** paid data feeds, market data, consensus PDs and lien-search APIs. The ingestion design (per-source loaders, aliases, provenance) is where real adapters plug in; see ROADMAP v0.2.
* **SEC EDGAR:** the XBRL company-facts API (no key; requires a declared User-Agent, ≤ 10 requests/s) is a natural source for public-company financials. A connector is on the roadmap. `SEC_USER_AGENT` is reserved in `.env.example`, and the product never sends a contact address on the user's behalf.

## 6. Units and conventions

USD millions unless stated (FX not modelled). Periods are calendar quarters (`2026Q3`). EAD = drawn + 50% of undrawn revolver commitments. Look-through EAD = our back-leverage EAD × the borrower's share of the fund's loan pool. Large exposure = connected-group exposure ≥ 10% of Tier 1; limit 25%.

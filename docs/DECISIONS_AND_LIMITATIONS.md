# Decisions and limitations

The significant decisions behind Undercurrent, what they cost, and everything that is unresolved, unverified or simulated. Read this before presenting or extending the product.

## A. Product decisions

| # | Decision | Reason | Cost |
|---|---|---|---|
| P1 | Category: cross-market financial intelligence. Connected exposure stays the signature workflow | One model covers loans, bonds, guarantees, derivatives, funds and tokens | A broad name. Depth is in credit and portfolio work |
| P2 | Tokenised instruments go into the same ledger as everything else, not into a module of their own | The problems are ordinary ones: double counting, hidden borrowers, dependence | Less to show than a token dashboard |
| P3 | Real public contracts are observed, never mixed into the bank's figures | The bank is fictional, the contracts are real | Two clearly separated areas on one page |
| P4 | Investigations are analytical, not AML | Financial-crime work needs its own controls | Stated in the product and in SECURITY.md |
| P5 | Every value figure has a kind, and losses avoided are never claimed | Exposure found is not a loss prevented | Smaller headline numbers |
| P6 | Market and event data is a list of connectors, not a feed | No licensed data is available, and a fake feed would mislead | Connectors are shown as *not configured* |
| P7 | The relationship graph starts at one party and opens one branch at a time | A picture of the whole network looks impressive and answers nothing | Structure of the whole book is on a separate page |
| P8 | A difference between outside records and a debt schedule is an open question | The records cannot tell undisclosed debt from another name, timing or another lender | No verdict where a user may expect one |
| P9 | An empty investigation list offers questions, chosen by rule, instead of sample cases | A sample case would claim work that nobody did | The first screen is less full |
| P10 | The interface makes no claim that relationships improve the default model | The measured effect is not distinguishable from zero | Their use for exposure and hidden debt has to be shown instead |
| P11 | The application opens on real filings. The synthetic bank is a sandbox beside it | A product about evidence should start with evidence | Alerts, investigations and default models exist only in the sandbox |
| P12 | No default probability, rating or expected loss on real companies | The filings give no accounts and no outcomes. A model could not be tested | A thinner analysis than a user may expect |
| P13 | Five areas instead of seven, the same in both workspaces. Evidence opens from a figure instead of standing beside it | The earlier screens showed everything at once | Two clicks to some details that used to be visible |
| P14 | One lender, checked, before many | 201 are available, but each tags its schedule differently | No comparison between lenders yet |
| P15 | Exposure through the joint venture is WhiteHorse's invested amount, spread over the venture's loans | It adds up to the reported investments, so nothing counts twice | The accounting loss could be larger, because the venture borrows. That amount is shown separately |

## B. Architecture decisions

See [ARCHITECTURE.md](ARCHITECTURE.md#7-decisions). The most consequential: exposure as a per-record ledger, recorded time on every source, uncertain names linking nothing, merges as a reversible overlay, a public-ledger client that can only read, and a verifier that does not care who wrote the text.

## C. Quantitative decisions

| # | Decision | Reason |
|---|---|---|
| Q1 | Evaluate with only what had arrived by each decision date | Treating reports as known at quarter end would lift test AUC from 0.803 to 0.825 and PR-AUC from 0.178 to 0.233 |
| Q2 | Keep the model chosen beforehand, although logistic regression did better on the test | Choosing on test results would invalidate the test. Both wait for a fresh period |
| Q3 | Call the output an *estimated* PD, not a calibrated one | It was calibrated on 2023, but on the test period it is 1.65 times too high on average |
| Q4 | Split fund facilities over all positions in proportion to par, including non-accrual | Our claim is on the whole pool. The more conservative Basel-style figure is shown separately and never added up |
| Q5 | Fund equity counts non-accrual loans at fair value | At par, the cushion looked thicker than it was |
| Q6 | DebtRank companies keep receiving stress after they have passed theirs on | That is the published rule. The earlier version froze them and understated stress |
| Q7 | Stress never lowers a PD, and the number of affected companies is shown | The model has no monotonic constraints |
| Q8 | Missing PDs use the median, disclosed with count and amount | One rule everywhere |
| Q9 | Expected loss covers performing companies only | A one-year PD means nothing for a loan already in default |
| Q10 | Unknown protection is reported as unknown, not as zero and not as full cover | 13.5bn of the sample's exposure has no current valuation |
| Q11 | Alerts are judged on past quarters, and weak rules are shown with their results | 5% precision for "any alert" is a fact users need |
| Q12 | A scenario without shocks must change nothing | Version 0.3 filled a missing growth rate with zero and rebuilt cash cover with another definition of interest, which moved the PD of 3 companies without any shock. The figures of the severe scenario changed by less than 0.2% |
| Q13 | *When did the model see it?* is answered only by a model that never saw the period | Today's model has learned from those quarters and would look better than it was |

## D. Known limitations

**Real data** (more in [REAL_DATA.md](REAL_DATA.md#11-what-it-cannot-tell))
* The positions come from the SEC's data sets. No filing has been compared line by line with its original document yet, because the SEC serves the archive only to clients that declare a contact.
* One cost total is $3,384,000 higher than the positions behind it. The likely loan is known, the reason is not proved.
* Which schedule a line belongs to follows from the tags it carries. The rule was established for this filer and confirmed by its totals. It would not hold for another one.
* The filings do not say which loans are on non-accrual, why a loan disappeared, or who owns a borrower.
* A refresh against the SEC with a declared contact was not run in this version. The bundled records were read with the same reader and a neutral client name. Discovery, errors and retries are covered by tests with simulated answers.

**Data and models**
* All bank data is synthetic. Results show recovery of a known process, not real performance.
* 29 companies default in the test window. The AUC interval is 0.70–0.89.
* A simpler model beats the one in use on the test period (open by design).
* PDs are too high on average, most of all for companies known only through fund reports.
* The trade-dependency snapshot of 2026 is applied to all of history.
* LGD, correlation, contagion strength, conversion factors and the derivative add-on are assumptions.
* Positions on names nobody has linked are not simulated company by company.
* Exposure methods are simplified. The derivative measure is not SA-CCR, and the large-exposure view is not a regulatory report.
* The priority weights and alert thresholds are our choice, not estimates.

* Connected companies rest on one vendor's estimate of revenue shares. Legal control was not checked, so the step is marked as inferred.
* Events and filings carry the day they happened. Where a source gives no day of receipt, the timeline says so.
* The credit timeline can answer when a model first reacted only from 2024 on, and calculated alerts go back eight quarters.
* What shocks add when they act together cannot be assigned to one of them. It is shown as its own row.

**Entity resolution**
* Generated names are easier than real ones. Renames, trade names, transliteration and acquisitions are not covered.
* The matcher is not retrained on analysts' decisions.

**Cross-market**
* One network, five contracts, no holder or transaction analysis. Prices are read for two of the four fund tokens.
* Statements about issuers rely on their own pages, read on 27 December 2026.
* The default public node is a free shared service without a guarantee.

**AI**
* With a real local model, v0.3 was tried on two copilot questions only. Memos and investigation summaries were last run with one in v0.2.
* In that trial, `qwen3:1.7b` wrote that missing debt "is secured by unexplained registry filings". Both facts are in the records, the link between them is not. It passed the checks, so a person has to read every answer.
* Providers in the cloud were never tested against live services.
* The verifier checks figures, dates, names and citations, not meaning.

**Platform**
* Demo sign-in has no passwords. No SSO, MFA, multi-tenancy, encryption at rest or rate limiting.
* Background jobs run inside the server. A full rebuild blocks the data for about two minutes.
* CI builds the Docker image. The Compose stack with PostgreSQL has not been run for this release.
* Installers are not signed with a certificate. Windows and macOS warn. The macOS build is for Apple silicon only.
* The start-up test on each platform installs the app, waits for the interface, checks that other programs are refused, and checks that closing the app stops the service. It does not click through the product.
* When the desktop app closes, it ends the service. Saved data is safe, but a request in progress is lost.
* Elapsed times on the Value page are not effort.
* The interface was checked in Chromium-based browsers only, at 1440, 1280, 1024 and 390 pixels. Firefox, Safari and assistive technology were not tested.

## E. Before use with real institutional data

1. Redevelop and validate the models on real outcomes, with independent review and a fresh period.
2. Replace the synthetic sources with governed connectors: contracts, freshness checks, licences.
3. Add single sign-on, multi-factor sign-in, row-level permissions, encryption at rest, write-once audit storage and central logging.
4. Commission a penetration test and a privacy assessment, and define retention.
5. Agree exposure rules with the institution's own risk and finance teams.
6. Measure value against a documented baseline ([VALUE_REALISATION.md](VALUE_REALISATION.md#5-measuring-value-in-a-pilot)).
7. Sign the installers and set up an update channel.

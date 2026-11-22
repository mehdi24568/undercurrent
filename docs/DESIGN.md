# Design

## 1. What we studied

| Product | What it does well | What it gets wrong (for this user) | What we took |
|---|---|---|---|
| **Bloomberg Terminal / Launchpad** | Extreme density; keyboard-first; "function over form"; complexity concealed rather than removed (Bloomberg UX team) | Learning curve; colour as decoration; dated chrome | Keyboard model (`g`-chords, `Ctrl K`, `j`/`k`), density in tables, a mono face for figures |
| **Palantir Foundry: Vertex / Object Explorer** | Graph "search around"; selection opens a side panel; charts act as filters (histogram selections filter the graph) | Generic chrome; heavy for a single workflow | Selection-to-detail panel on the network chart; ego view that expands relation by relation |
| **FactSet Workstation** | Breadth; web parity with the desktop app | Reviewers cite navigation difficulty across many tools | One workflow, seven sections, no nested menus |
| **NICE Actimize / Nasdaq Verafin** | Case-from-alert, network views inside investigations, audit trail | Fraud-specific; dashboard-heavy | Alert → case → evidence → decision pattern; audit visible in the case |
| **MSCI risk analytics** | Risk decomposed by source; concentration and vintage cohorts | Investor lens, not lender | Concentration as a first-class view; "where the risk sits" matrix |

Sources: see COMPETITIVE_RESEARCH.md. Bloomberg's UX articles refused automated access during research, so its principles are taken from its public writing as summarised in search results.

## 2. Direction: a cartographic ledger

Financial risk software tends toward two clichés: black terminals with neon, or white SaaS dashboards of rounded cards. Undercurrent borrows instead from **nautical charts and printed research**:

* **Paper and ink.** Warm off-white paper (`#f4f1ea`), near-black ink, hairline rules, square corners (3px). Sections are separated by rules, not boxed cards.
* **One signal colour.** Vermilion marks the brand, selection and risk emphasis. Everything else is ink, greys and two validated series hues.
* **Depth as metaphor.** The mark is three contour lines over a buoy. The obligor network is drawn as a **depth chart**, with an obligor at the centre of 1st- and 2nd-degree contour rings, like isobaths around a sounding. Contagion animates as ripples.
* **Type with jobs.** *Instrument Sans* for interface text; *Newsreader* (serif) only for entity names, page titles and memo prose, giving the feel of a research note; *IBM Plex Mono* for figures in tables, labels, IDs and section numbers. Hero figures stay in the sans (no serif numerals).
* **Night chart.** Dark mode is a separately stepped palette (`#0e1013` paper), not an inversion, and is validated separately.

## 3. Data-visualisation rules applied

* **Colour by job.** PD is *ordinal magnitude*, so it uses a one-hue vermilion ramp of six steps. Both light and dark ramps pass the palette validator (monotone lightness, step gaps, end contrast ≥ 2:1). Exposure magnitude uses a one-hue blue ramp. Two-series charts (direct vs look-through, adjusted vs reported) use validated categorical slots 1–2 (CVD ΔE 24.7 light / 26.8 dark). Sectors are **never colour-coded**: eleven categories exceed the eight-hue ceiling, so they are carried by position and labels.
* **Status is never colour alone.** Critical, high and watch each pair a distinct shape (triangle, diamond, dot) with a text label.
* **No dual axes.** EAD and PD over time are two charts; stress compares baseline and stressed on one loss axis.
* **Thin marks, hairline grid,** selective direct labels (series end-points), crosshair tooltips on line charts, hover on bars, hit areas larger than marks.
* **Every chart has a table view** (toggle), and the network chart has a table alternative.

## 4. Interaction model

| Pattern | Where |
|---|---|
| `Ctrl/⌘ K` command palette: obligors, legal entities, pages, actions | Everywhere |
| `g` then `b`/`s`/`n`/`t`/`c`/`d`/`m` to jump between sections | Everywhere |
| `Ctrl/⌘ J` toggles the contextual copilot rail | Everywhere |
| `j`/`k` or arrows to move, `Enter` to open | Signal queue |
| Master–detail: the queue on the left, the selected obligor's signals on the right | Signals |
| Click a citation → the evidence row highlights and scrolls into view | Case memo |
| Filters in one row above what they scope | Signals, Cases, Data |

## 5. States

* **Loading:** shaped skeletons. Refetches hold the previous render at reduced opacity rather than flashing.
* **Empty:** each empty state explains *why* it is empty and *what would fill it* (no debt schedule, not scored, look-through only).
* **Errors:** inline, with the server's message and a retry; 503 explains how to initialise the dataset.
* **Stale analytics:** after entity-resolution or upload edits, exposure views update at once, and the UI states that models and signals refresh on the next run.

## 6. Accessibility

Semantic landmarks and a skip link; focus-visible outlines; keyboard reachability for navigation, the queue, depth-chart nodes and the palette; `aria-sort` on sortable headers; `role="img"` with labels on charts; table views; `prefers-reduced-motion` disables animation; contrast-checked tokens in both themes.

## 7. Responsive behaviour

Desktop-first (the user works at a desk), but usable on a phone. Below 720px the navigation moves to its own scrollable row, ledger strips become two columns, split views stack, and wide tables scroll inside their panel. Verified: no horizontal page scroll at 375px.

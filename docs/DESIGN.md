# Design system

## Direction

**A dark analytical canvas.** Undercurrent is used for hours, next to other systems, by people who have to defend a figure afterwards. So the surface is quiet and dark, the structure is made of hairlines instead of cards, and colour is kept for meaning. It copies no existing terminal.

**Principles**

* **Print facts, colour arithmetic, tint estimates.** Observed values are plain ink, calculated values teal, model estimates violet. This is the same on every page.
* **One question per view.** The title of each view is the question it answers.
* **Show the path.** Every amount leads to the records behind it, and every company keeps its context from page to page.
* **Never colour alone.** Kind, severity and status also have a shape, a dash or a word. Every chart has a table view, a legend or direct labels.
* **Say what is missing.** An empty state names the missing data. An unknown is never drawn as zero.
* Risk and status colours are never used for anything else.

## Brand

**Mark.** A rounded tile with a straight *surface* line and, beneath it, a *current* running from a node near the surface down to a brass node at depth: the connection you do not see from the surface. It is asymmetric by design (an earlier symmetric version read as a face at small sizes) and is legible at 16 px.

| Asset | File |
|---|---|
| Mark (for light backgrounds) | `brand/mark.svg` |
| Mark (for dark backgrounds) | `brand/mark-reverse.svg` |
| Wordmark (light / dark backgrounds) | `brand/wordmark.svg`, `brand/wordmark-reverse.svg` |
| Raster mark | `brand/mark-512.png` |
| Favicon | `frontend/public/favicon.svg`, `frontend/public/icon-192.png` |
| Desktop icons | `desktop/build/icon.ico` (16–256 px), `desktop/build/icon.png` (1024), `desktop/build/icons/*.png` |

Icons are rendered from the SVG source with resvg (`desktop/scripts/icons.mjs`), so every size comes from one drawing. The wordmark is set in Inter (semibold) with the system font as fallback.

**Name and line.** *Undercurrent.* See what connects. Understand what changes. Act with evidence.

The brand colours are Deep Fjord `#142B36`, Deep Petrol `#1E5960`, Mineral Teal `#3B8580`, Sea Glass `#A9C9BE`, Warm Ivory `#F3F1E9` and Muted Brass `#A99468`. They appear in the mark. The interface has its own palette.

## Palette

Dark is the default. Light is stepped separately, not inverted. Values: `frontend/src/styles/app.css`.

| Role | Dark | Light |
|---|---|---|
| Page, surface, raised | `#0B0F17`, `#101722`, `#162030` | `#F4F6F9`, `#FFFFFF`, `#EAEEF3` |
| Ink, secondary, muted | `#F1F5F9`, `#A3B1C4`, `#7E8CA1` | `#0F1A2A`, `#44546A`, `#5C6B80` |
| Accent | `#2DD4BF` | `#00897B` |

**Evidence.** Each kind has a colour, a shape and a word.

| Kind | Mark | Dark | Light |
|---|---|---|---|
| Observed | filled square | `#E2E8F0` | `#16243A` |
| Calculated | open circle | `#17A893` | `#00897B` |
| Model | diamond | `#A77BF3` | `#7C4FD8` |
| Assumption | dashed square | `#94A3B8` | `#6B7A8F` |

**Exposure.** One hue, because it is one amount at different distances: direct `#2DD4BF`, through funds `#12766C`, connected companies hatched `#17A893` (light: `#00897B`, `#6FBFB6`, `#00897B`).

**Losses.** Today's book `#2F9FD6`, under stress `#D9812B` (light: `#1677A8`, `#C2600F`).

**Status.** Watch `#F59E0B`, high `#F97316`, critical `#EF4444`, settled `#10B981`, each with its own ink for text.

The pairs that a reader has to tell apart (calculated and model, today and stress, two series) pass a palette check for lightness, chroma, colour-vision deficiency and contrast in both themes.

## Typography

Inter for text and JetBrains Mono for figures, dates and identifiers, with tabular numerals. Both are bundled, so nothing is loaded from the internet.

## Layout and navigation

* **Seven areas** in the sidebar: portfolio, intelligence, entities and relationships, financial analysis, scenarios and stress, investigations and decisions, data quality and evidence. Below 1180 px it collapses to icons, on phones it becomes a drawer.
* **Company bar.** Once a company is chosen, a bar under the top line keeps its exposure, group total and default probability in sight. It leads to the dossier, exposure, relationships, timeline, financials, tail loss and investigation of the same company.
* **Top line.** Search (Ctrl K), the date up to which data is known, the synthetic-data mark, assistant, theme and user. The synthetic-data mark is on every page.
* Drawers show a source record without leaving the view.
* Filters and choices are part of the address, so a view can be linked and reopened.

## Signature views

* **Connected exposure:** a waterfall drawn as a ledger. Each row is a step on one money scale and starts where the last one ended. The 10% threshold and the 25% limit cross all rows.
* **Relationship graph:** the chosen party in the middle, creditors and owners on the left, dependants and holdings on the right. Branches are named and opened one at a time. Position has a meaning, so the picture is the same each time.
* **Credit timeline:** a lane for each kind of evidence above the measures, on one time scale. A tail joins the day something happened to the day we could know it. The future is hatched and holds only estimates.
* **Loss shift:** both distributions on one scale. Arrows show how far expected loss, the 99% loss and the average of the worst 1% of years move.
* **Contagion map:** the whole book by degree of connection, with contagion from any company.
* **Exposure ledger:** one row per source record, with the bridge from source amount to exposure in a drawer.

## Verification of rendered screens

The documented screens are captured from the running application by `scripts/capture_screenshots.mjs` at 1440 × 900 in the dark theme.

Every page was opened at 1600 × 950 in the dark theme and inspected by eye. The four signature views, the overview, the ledger, the investigations and the models page were also inspected in the light theme, and the main views at 1366, 1180 and 390 px. A script checked each of them for sideways overflow and console errors. That pass fixed crowded scale marks, names running into bars, a figure cut in half, labels crossing a limit line, a missing loading state and two charts that ran past their frame on a phone.

On a phone the two widest charts scroll inside their frame and the relationship graph starts as a table. The product is made for a desktop screen. No screen-reader user has tested it.

# Design system

## Direction

**A precise instrument.** Undercurrent is used for hours, next to other systems, by people who have to defend a figure afterwards. So the surface is quiet, space separates things instead of boxes, and colour appears only where it says something. It copies no existing terminal.

**Principles**

* **One question per view.** The title says what the view answers, and one thing on it comes first.
* **Show detail when it is asked for.** A figure stands alone with a small mark. Its method, inputs, source line and filing open in a drawer.
* **Ink is reported, teal is calculated, violet is modelled.** The same on every page.
* **Never colour alone.** Kind, severity and status also have a shape, a dash or a word.
* **Say what is missing.** An empty state names the missing data. An unknown is never drawn as zero, and a possible match never looks like a fact.
* **Say which world it is.** The workspace, *real data* or *synthetic sandbox*, stands at the top of the sidebar in words. The sandbox adds a line on every page.

**What was removed in 0.5.** Card frames around every block, rows of equal key figures, badges that repeated a heading, controls on top of the graph, a permanent legend per chart, monospaced figures, two of the seven navigation areas, and most of the figures in the company bar. The full audit found the same cause behind most of the clutter: everything had the same weight.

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

| Role | Dark (graphite) | Light (paper) |
|---|---|---|
| Page, surface, raised | `#111315`, `#17191C`, `#1F2226` | `#F8F8F6`, `#FFFFFF`, `#F0F0ED` |
| Ink, secondary, muted | `#ECEEF0`, `#AEB4BB`, `#8B929A` | `#17191C`, `#4B5158`, `#666D75` |

**Kinds of figure.** Each has a mark, a colour and a word.

| Kind | Mark | Dark | Light |
|---|---|---|---|
| Reported, normalised | filled square | `#DFE3E7` | `#2B2F34` |
| Calculated | open circle | `#259C8A` | `#008370` |
| Inferred | dashed circle | `#259C8A` | `#008370` |
| Modelled | diamond | `#9A82E0` | `#6D52C4` |
| Not available | short dash | muted ink | muted ink |

**Exposure.** Direct is ink, because it is reported. Everything reached through a fund or the joint venture is teal, because it is calculated. Connected companies are hatched, because the connection is inferred.

**Scenarios.** Baseline blue `#4A93CF`, stressed orange `#D5803A` (light: `#2A6FB0`, `#BB5C14`). Used in scenario views only.

**Status.** Watch, high and critical, each with a word and its own ink. Red is kept for genuinely critical states.

Colours that share a chart (calculated and modelled, baseline and stressed) pass a palette check for lightness, chroma, colour-vision deficiency and contrast in both themes. Blue and violet are too close for some readers, so they never form two series of one chart.

**Links** are ink with a quiet underline. They carry no colour, so teal keeps its meaning.

## Typography

Inter for text and figures, with tabular numerals, so columns align. JetBrains Mono only for identifiers, source cells and checksums. Both are bundled, so nothing is loaded from the internet. Titles have one weight. No text is smaller than 11 px. Dates have one form everywhere: *30 Sep 2026*.

## Layout and navigation

* **Workspace switch** at the top of the sidebar: WhiteHorse Finance (real data) or Halvane Bank (synthetic sandbox).
* **Five areas,** the same in both: Portfolio, Exposure, Relationships, Monitoring, Analysis. The pages of an area appear only while it is open. Sources, data and settings sit quietly below.
* **Context.** In the real workspace, the top line holds the balance date and *As known on*. Both follow every link. In the sandbox, the chosen company has a bar with links to all its views.
* **Drawers** show a source record without leaving the view. Filters and choices are part of the address, so a view can be linked and reopened.
* Below 900 px the sidebar becomes a drawer. On phones, tables keep the columns that decide and the relationship graph starts as a list.

## Signature views

* **Exposure:** a waterfall drawn as a ledger. Each row is a step on one money scale and starts where the last one ended, with the records behind it beside or below.
* **Relationships:** the chosen party in the middle or at the left, with direction and distance from left to right. Solid lines are stated in a record, dashed ones are possible matches. The evidence stands beside the graph, never on top of it.
* **Timeline:** when something happened and when it became public are two marks joined by a line. Events that the filings cannot date say so.
* **Scenarios:** assumptions on the left, the reported and the changed amount on one scale, then who contributes how much.
* **Contagion map (sandbox):** the whole book by degree of connection, with contagion from any company.

## Verification of rendered screens

The documented screens are captured from the running application by `scripts/capture_screenshots.mjs` at 1440 × 900 in the dark theme.

For version 0.5, all 32 pages of both workspaces were captured at 1440 × 900, 1280 × 800, 1024 × 768 and 390 × 844, in both themes. Each was inspected by eye at 1440, and most of them at the other sizes. A script measured every capture for sideways overflow, text under 11 px, contrast below 4.45, cut-off text without a tooltip, and failed requests. Drawers, menus, search, empty lists, a missing company, a date before the first filing and *As known on* were opened and checked as well. That pass fixed, among others, a cut-off workspace menu, a phone menu under its own shade, a graph with its last row hidden, and squeezed page titles.

On a phone, wide tables scroll inside their frame. The product is made for a desktop screen. No screen-reader user has tested it.

# Design system

## Direction

**Institutional ledger.** Undercurrent should feel like serious software built by a thoughtful team: calm, precise and trustworthy, distinctive without being decorative. The look is deep water and paper: a dark fjord ink on warm ivory, petrol for interaction, sea glass and a little brass.

**Principles**

* Tables, timelines and graphs over cards; cards only where a boundary carries meaning (drawers, assist panels, inset forms).
* Every number says what it is: *observed*, *calculated*, *model* or *assumption* (claim-type badges, value-kind tags).
* Risk and status colours are semantic and never borrowed from the brand. Severity always has an icon shape and a label, never colour alone.
* Readability before style: contrast meets WCAG AA for text; every chart has a table view or a legend.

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

Icons are rendered from the SVG source with resvg (`desktop/scripts/icons.mjs`), so every size comes from one drawing. The wordmark is set in Newsreader (semibold) with Georgia as fallback.

**Name and line.** *Undercurrent.* See what connects. Understand what changes. Act with evidence.

## Palette

| Token | Hex | Use |
|---|---|---|
| Deep Fjord | `#142B36` | Primary ink; sidebar; brand tile |
| Deep Petrol | `#1E5960` | Interactive accent (links, primary actions, active marks) |
| Mineral Teal | `#3B8580` | Focus, secondary emphasis, nodes |
| Sea Glass | `#A9C9BE` | Supporting colour; active indicator; sequential ramp |
| Warm Ivory | `#F3F1E9` | Primary light surface (paper) |
| Soft Stone | `#E5E3D9` | Borders and secondary surfaces |
| Slate | `#53646A` | Secondary text |
| Muted Brass | `#A99468` | Restrained highlight (synthetic-data chip, estimate tags, tour progress) |

**Dark theme ("fjord night")** is stepped separately rather than inverted: paper `#0C1920`, surfaces `#11222A`–`#1C333E`, ink `#EDEEE7`, accent `#7FC0B4`.

**Data colours** (validated with the palette checker for lightness band, chroma, colour-vision-deficiency separation and contrast, in light and dark):

| Role | Light | Dark |
|---|---|---|
| Series 1 (direct) | `#0A7EA4` | `#2A9CC0` |
| Series 2 (look-through) | `#C3892B` | `#B9802A` |
| Sequential (exposure) | teal ramp `#E8F1EF` → `#142B36` | `#13252C` → `#B4DDD4` |
| PD bands (ordinal risk) | `#EBC0A6` → `#682C22` | `#73321F` → `#F1BFA9` |
| Status | watch `#D4A017`, high `#D5763E`, critical `#BE3A2C`, good `#4F8A2F` (each with its own ink colour for text) | lighter inks |

## Typography

Instrument Sans (UI), Newsreader (page titles, the wordmark, memos), IBM Plex Mono (numbers, labels, identifiers; tabular figures).

## Layout and navigation

* A grouped sidebar (Monitor · Exposure · Risk · Decide · Govern, plus Settings and the guided demo) in Deep Fjord. It collapses to icons below 1180 px and becomes a drawer on phones.
* The top bar holds search (Ctrl K), the knowledge-date chip ("As known 2026-11-20"), the synthetic-data chip, the AI-status chip, the assistant toggle, the theme and the user.
* Pages open with an eyebrow, a serif title with an italic clause, and a lede that states what the page is for and what its numbers mean.
* Figures sit in ledger strips between rules; panels have a numbered label and a hairline top rule; drawers carry traces and reconciliations.

## Signature views

* **Exposure ledger:** one row per source record, filters in the address, and a drawer with the bridge from source amount to exposure.
* **Network explorer:** search, filters by relationship type, paths and an evidence panel beside the map. Labels move aside instead of overlapping.
* **Evidence classes:** six labelled marks, so a legal fact never looks like a guess.
* **Depth chart:** the ego network of an obligor in rings of degree, with risk-coloured nodes and contagion overlays.
* **Daily brief:** ranked changes with why, next step and evidence dates, beside the book at a glance.
* **Peer bars:** a company's ratio against the sector's interquartile range and median.

## Verification of rendered screens

The ten documented screens are captured from the running application by `scripts/capture_screenshots.mjs` at 1440 × 900 in the light theme, and were inspected one by one. That pass fixed overlapping map labels, raw codes shown as names, and a comparison that did not say what it compared. All 15 pages were also opened at phone width (390 px) and in the dark theme, and checked by script for sideways overflow and broken text. A sample was inspected by eye.

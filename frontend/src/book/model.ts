// What the portfolio API returns, and how its values are written. Amounts are in the portfolio's own currency.

export type FigureKind = "reported" | "normalized" | "calculated" | "inferred" | "modelled" | "unavailable";
export interface FilingRef { accession: string; form: string; period: string; url: string; available: string | null }
export interface Figure {
  value: number | null; unit: string; kind: FigureKind; label: string; how: string; source: string; note: string;
  inputs: [string, number | null, string][]; filing: FilingRef | null;
}
export interface Filing extends FilingRef { fiscal: string; filed: string; accepted: string; available_basis: string; amends: string | null }
export interface BookContext {
  id: string; kind: "sec" | "file"; doc: string; currency: string; studied: boolean; names_from: "tags" | "text" | "column"; mapping?: Record<string, string>; earlier?: number;
  filer: { cik: string; name: string; short: string; tickers: string[]; state: string | null; lei: string | null; lei_basis: string | null; venture: string; venture_text: string };
  periods: { period: string; versions: Filing[] }[]; latest: Filing; known: string | null; origin: "snapshot" | "network" | "library" | "file";
  retrieved_at: string; datasets: { count: number; latest: string; covers: string }; next_due: string | null; stale: boolean;
  last_refresh: { at: string; status: string; message: string } | null; can_refresh?: boolean; refresh_note?: string | null;
}
export interface CompanyRow {
  key: string; name: string; industry: string | null; direct: number; through: number; total: number; mark: number | null; pct_net_assets: number | null;
  positions: number; venture_positions: number; kinds: string[];
}
export interface PositionRow {
  id: number; issuer: string | null; name: string; identifier: string; schedule: "own" | "venture"; instrument: string | null; kind: string; industry: string | null; affiliation: string | null;
  fair_value: number | null; cost: number | null; principal: number | null; shares: number | null; mark: number | null; pct_net_assets: number | null; rate: number | null; spread: number | null;
  floor: number | null; pik_rate: number | null; base_rate: string | null; maturity: string | null; acquired: string | null; through: number | null; problems: string[];
}
export interface ChangeRow {
  key: string; name: string; state: "new" | "gone" | "held"; before: number; after: number; change: number; mark_before: number | null; mark_after: number | null; mark_change: number | null;
  invested: number | null; revalued: number | null; direct: boolean; through: boolean; maybe: { key: string; name: string; basis: string }[];
}
export interface ChangeSummary { since: string; new: ChangeRow[]; gone: ChangeRow[]; down: ChangeRow[]; up: ChangeRow[]; fair_value: number; cost: number }
export interface Reconciled { ok: boolean; agree: number; of: number; open: string[]; original: string; stated: boolean; gap: number | null; gap_share: number | null; how: string | null }

// Set while a page is drawn: by a portfolio to its own currency, by every other page to U.S. dollars.
let currency = "USD";
export const setCurrency = (c: string) => { currency = c || "USD"; };
const symbols = new Map<string, string>();
/** "$", "€", "CA$", and "CHF " where a currency has no sign of its own. */
export function symbol(c = currency): string {
  let s = symbols.get(c);
  if (s === undefined) {
    try { s = new Intl.NumberFormat("en-US", { style: "currency", currency: c }).formatToParts(1).find((p) => p.type === "currency")?.value || c; } catch { s = c; }
    symbols.set(c, s = /[A-Za-z]$/.test(s) ? `${s} ` : s);
  }
  return s;
}

const present = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

/** 569073000 → "$569.1m". A value the source does not give is said to be missing, never shown as zero. */
export function money(v: number | null | undefined, { sign = false, digits = 1, currency: c }: { sign?: boolean; digits?: number; currency?: string } = {}): string {
  if (!present(v)) return "not stated";
  const a = Math.abs(v);
  const [n, u] = a >= 999.5e9 ? [a / 1e12, "tn"] : a >= 999.5e6 ? [a / 1e9, "bn"] : a >= 999_500 ? [a / 1e6, "m"] : a >= 1000 ? [a / 1e3, "k"] : [a, ""];
  const text = u === "tn" || u === "bn" ? n.toFixed(2) : u === "m" ? n.toFixed(digits) : Math.round(n).toLocaleString("en-US");
  return `${v < 0 ? "−" : sign && v > 0 ? "+" : ""}${symbol(c)}${text}${u}`;
}

/** Every digit, for the evidence panel. */
export function exact(v: number | null | undefined, unit: string, currency?: string): string {
  if (!present(v)) return "not stated";
  if (unit === "money") return `${v < 0 ? "−" : ""}${symbol(currency)}${Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: 0 })}`;
  return show(v, unit);
}

export function pct(v: number | null | undefined, digits = 1): string {
  return present(v) ? `${v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(digits)}%` : "not stated";
}

/** A change of a percentage, in percentage points. */
export function points(v: number | null | undefined): string {
  return present(v) ? `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v * 100).toFixed(1)} pts` : "";
}

export function show(v: number | null | undefined, unit: string): string {
  if (!present(v)) return "not stated";
  if (unit === "money") return money(v);
  if (unit === "ratio") return pct(v, Math.abs(v) < 0.1 ? 2 : 1);
  if (unit === "x") return `${v.toFixed(2)}×`;
  return Math.round(v).toLocaleString("en-US");
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-09-30" or a full timestamp → "30 Sep 2026". The year can be left out on narrow axes. */
export function day(d: string | null | undefined, year = true): string {
  if (!d) return "not stated";
  const [y, m, n] = d.slice(0, 10).split("-").map(Number);
  return `${n} ${MONTHS[m - 1]}${year ? ` ${y}` : ""}`;
}
export function when(iso: string | null | undefined): string {
  return iso ? `${day(iso)}, ${iso.slice(11, 16)} UTC` : "not stated";
}
export const quarter = (d: string) => `${MONTHS[Number(d.slice(5, 7)) - 1]} ${d.slice(2, 4)}`;
export const daysBetween = (a: string, b: string) => Math.round((Date.parse(b.slice(0, 10)) - Date.parse(a.slice(0, 10))) / 86_400_000);
export const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-US")} ${n === 1 ? one : many}`;

/** The company name without the filer's bracketed additions, for tight places. The full name stays in titles. */
export const shortName = (n: string) => n.replace(/\s*\((?:[^()]|\([^()]*\))*\)?/g, "").trim() || n;

const INSTRUMENT = /\b(?:(?:Priority|Super|Last Out|First Out)\s+)?(?:First|Second|Common|Preferred|Series|Class|Warrants?|Unsecured|Subordinated|Equity|Senior|Junior|Interests|Units|Shares|Limited Partners?|Membership|Convertible|Term|Revolving|Delayed)\b.*$/;
/** What the filer adds to a name in an identifier: "Acme, LLC First Lien Loan" → "First Lien Loan". */
export function instrumentOf(p: Pick<PositionRow, "identifier" | "name" | "instrument">): string {
  const hit = INSTRUMENT.exec(p.identifier.startsWith(p.name) ? p.identifier.slice(p.name.length) : p.identifier);
  return hit ? hit[0].trim() : p.instrument || p.identifier;
}

export const KIND_TEXT: Record<FigureKind, { label: string; text: string }> = {
  reported: { label: "Reported", text: "Stated by the company in its filing" },
  normalized: { label: "Normalised", text: "Stated in the filing, with labels put into one form" },
  calculated: { label: "Calculated", text: "Arithmetic on reported figures" },
  inferred: { label: "Inferred", text: "Suggested by the records, not confirmed by them" },
  modelled: { label: "Modelled", text: "Follows from assumptions you chose; not an observation" },
  unavailable: { label: "Not available", text: "The stored records do not give this figure" },
};

export const COMPANY_KINDS: Record<string, string> = {
  first_lien: "First lien", second_lien: "Second lien", junior: "Unsecured", equity: "Equity", venture: "Joint venture", other: "Not classified",
};

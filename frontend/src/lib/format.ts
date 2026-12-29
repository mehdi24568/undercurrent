// Formatting and encoding helpers. Amounts arrive in USD millions.

export const BUCKETS = [0.005, 0.02, 0.05, 0.1, 0.2];
export const BUCKET_LABELS = ["<0.5%", "0.5–2%", "2–5%", "5–10%", "10–20%", ">20%"];

export function isNum(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

export function money(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return "—";
  const a = Math.abs(v);
  if (a >= 1000) return `${(v / 1000).toFixed(a >= 10000 ? 1 : 2)}bn`;
  if (a >= 100) return `${v.toFixed(digits)}m`;
  if (a >= 1) return `${v.toFixed(digits)}m`;
  return `${v.toFixed(2)}m`;
}

/** Scale marks: the unit stays on the number, and round values carry no decimals. */
export function tick(v: number): string {
  const x = Number((Math.abs(v) >= 1000 ? v / 1000 : v).toPrecision(6));
  return x === 0 ? "0" : `${x}${Math.abs(v) >= 1000 ? "bn" : "m"}`;
}

export function pct(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return "—";
  return `${(v * 100).toFixed(digits)}%`;
}

export function pdPct(v: number | null | undefined): string {
  if (!isNum(v)) return "—";
  if (v < 0.01) return `${(v * 100).toFixed(2)}%`;
  return `${(v * 100).toFixed(1)}%`;
}

export function mult(v: number | null | undefined, digits = 2): string {
  if (!isNum(v)) return "—";
  return `${v.toFixed(digits)}x`;
}

export function num(v: number | null | undefined, digits = 1): string {
  if (!isNum(v)) return "—";
  return v.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function signed(v: number | null | undefined, digits = 1, suffix = ""): string {
  if (!isNum(v)) return "—";
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)}${suffix}`;
}

export function periodLabel(p: string | null | undefined): string {
  if (!p) return "—";
  const m = /^(\d{4})Q([1-4])$/.exec(p);
  return m ? `Q${m[2]} ${m[1]}` : p;
}

export function shiftPeriod(p: string, n: number): string {
  const k = Number(p.slice(0, 4)) * 4 + Number(p.slice(5)) - 1 + n;
  return `${Math.floor(k / 4)}Q${(k % 4) + 1}`;
}

export function periodEnd(p: string): string {
  const m = /^(\d{4})Q([1-4])$/.exec(p);
  if (!m) return p;
  const months = ["MAR", "JUN", "SEP", "DEC"];
  const days = ["31", "30", "30", "31"];
  const q = Number(m[2]) - 1;
  return `${days[q]} ${months[q]} ${m[1]}`;
}

export function bucketOf(pd: number | null | undefined): number {
  if (!isNum(pd)) return -1;
  let i = 0;
  while (i < BUCKETS.length && pd >= BUCKETS[i]) i++;
  return i;
}

export function riskColor(pd: number | null | undefined): string {
  const b = bucketOf(pd);
  return b < 0 ? "var(--rule-2)" : `var(--risk-${b})`;
}

export function initials(name: string): string {
  return name.split(/\s+/).map((w) => w[0]).slice(0, 2).join("").toUpperCase();
}

export function titleCase(code: string): string {
  return code.toLowerCase().replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-12-27T20:45:11Z" → "27 Dec 2026, 20:45 UTC". Backend timestamps without a zone are UTC. */
export function stamp(iso: string | null | undefined, withTime = true): string {
  if (!iso) return "—";
  const d = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) || iso.length <= 10 ? iso : `${iso}Z`);
  if (Number.isNaN(d.getTime())) return iso;
  const day = `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`;
  return withTime && iso.length > 10 ? `${day}, ${d.toISOString().slice(11, 16)} UTC` : day;
}

export const FAMILY_LABELS: Record<string, string> = {
  credit: "Credit", covenant: "Covenant", liquidity: "Liquidity", earnings_quality: "Earnings quality",
  hidden_leverage: "Hidden leverage", market: "Market", network: "Network", event: "Events", concentration: "Concentration",
};

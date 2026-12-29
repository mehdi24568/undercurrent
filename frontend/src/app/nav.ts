// Where everything is. First the portfolio in view, in the order an analyst asks: what do we hold, what are we really exposed
// to, how is it connected, what changed, what if. Then what belongs to no single portfolio: markets, lenders, your own data.
import { Activity, Database, FlaskConical, Landmark, LayoutDashboard, LineChart, Network, Scale, Settings, Upload, type LucideIcon } from "lucide-react";

export interface Page { to: string; label: string; key: string }
export interface Area { label: string; icon: LucideIcon; pages: Page[]; quiet?: boolean }

const BOOK: Area[] = [
  { label: "Portfolio", icon: LayoutDashboard, pages: [{ to: "overview", label: "Overview", key: "o" }, { to: "positions", label: "Positions", key: "p" }] },
  { label: "Exposure", icon: Scale, pages: [{ to: "exposure", label: "Exposure by company", key: "x" }] },
  { label: "Relationships", icon: Network, pages: [{ to: "relationships", label: "Relationships", key: "r" }] },
  { label: "Monitoring", icon: Activity, pages: [{ to: "changes", label: "Changes", key: "c" }, { to: "timeline", label: "Timeline", key: "l" }] },
  { label: "Analysis", icon: FlaskConical, pages: [{ to: "scenarios", label: "Scenarios", key: "s" }] },
];
const SOURCES: Record<"sec" | "file", Area> = {
  sec: { label: "Sources", icon: Database, pages: [{ to: "sources", label: "Filings and checks", key: "d" }, { to: "sources/datasets", label: "Data sets", key: "t" }] },
  file: { label: "Sources", icon: Database, pages: [{ to: "sources", label: "Files and checks", key: "d" }] },
};

export const bookAreas = (pid: string, kind: "sec" | "file"): Area[] => [...BOOK, SOURCES[kind]].map((a) => ({ ...a, pages: a.pages.map((p) => ({ ...p, to: `/p/${pid}/${p.to}` })) }));

export const WORLD_AREAS: Area[] = [
  { label: "Markets", icon: LineChart, pages: [{ to: "/markets", label: "Overview", key: "m" }, { to: "/markets/companies", label: "S&P 500 companies", key: "q" }, { to: "/markets/live", label: "Live prices", key: "v" }, { to: "/markets/onchain", label: "On-chain funds", key: "n" }] },
  { label: "Lenders", icon: Landmark, pages: [{ to: "/lenders", label: "All lenders", key: "b" }, { to: "/borrowers", label: "Borrowers", key: "w" }] },
  { label: "Your data", icon: Upload, pages: [{ to: "/import", label: "Import", key: "i" }, { to: "/tables", label: "Tables", key: "a" }] },
  { label: "Settings", icon: Settings, quiet: true, pages: [{ to: "/settings", label: "Settings", key: "," }] },
];

/** The page an address belongs to: the longest matching prefix wins, so /markets/live is not /markets. */
export function locate(areas: Area[], pathname: string): { area: Area; page: Page } | null {
  let best: { area: Area; page: Page; n: number } | null = null;
  for (const area of areas) for (const page of area.pages) {
    if ((pathname === page.to || pathname.startsWith(`${page.to}/`)) && page.to.length > (best?.n ?? 0)) best = { area, page, n: page.to.length };
  }
  return best && { area: best.area, page: best.page };
}

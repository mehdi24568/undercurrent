// Where everything is. Five areas in both workspaces, in the order an analyst asks: what do we hold, what are we really
// exposed to, how is it connected, what changed, what if. Pages of an area appear only while that area is open.
import { Activity, Database, FlaskConical, LayoutDashboard, Network, Scale, Settings, type LucideIcon } from "lucide-react";

export interface Page { to: string; label: string; key: string; also?: string[] }
export interface Area { label: string; icon: LucideIcon; pages: Page[]; quiet?: boolean }

export const REAL_AREAS: Area[] = [
  { label: "Portfolio", icon: LayoutDashboard, pages: [{ to: "/real", label: "Overview", key: "o" }, { to: "/real/positions", label: "Positions", key: "p" }] },
  { label: "Exposure", icon: Scale, pages: [{ to: "/real/exposure", label: "Exposure by company", key: "x" }] },
  { label: "Relationships", icon: Network, pages: [{ to: "/real/relationships", label: "Relationships", key: "r" }] },
  { label: "Monitoring", icon: Activity, pages: [{ to: "/real/changes", label: "Changes", key: "c" }, { to: "/real/timeline", label: "Timeline", key: "l" }] },
  { label: "Analysis", icon: FlaskConical, pages: [{ to: "/real/scenarios", label: "Scenarios", key: "s" }] },
  { label: "Sources", icon: Database, quiet: true, pages: [{ to: "/real/sources", label: "Filings and checks", key: "d" }, { to: "/real/sources/datasets", label: "Data sets", key: "t" }, { to: "/real/sources/library", label: "Other companies", key: "b" }] },
];

export const SANDBOX_AREAS: Area[] = [
  { label: "Portfolio", icon: LayoutDashboard, pages: [{ to: "/overview", label: "Overview", key: "o" }, { to: "/portfolio", label: "Composition", key: "p" }] },
  { label: "Exposure", icon: Scale, pages: [{ to: "/connected", label: "Connected exposure", key: "w", also: ["/obligor", "/fund"] }, { to: "/exposure", label: "Ledger", key: "x" }, { to: "/cross-market", label: "Cross-market", key: "t" }] },
  { label: "Relationships", icon: Network, pages: [{ to: "/relationships", label: "Graph", key: "r" }, { to: "/entities", label: "Registry", key: "e" }, { to: "/network", label: "Contagion map", key: "n" }] },
  { label: "Monitoring", icon: Activity, pages: [{ to: "/feed", label: "Alerts", key: "f" }, { to: "/timeline", label: "Credit timeline", key: "l" }] },
  { label: "Analysis", icon: FlaskConical, pages: [{ to: "/scenarios", label: "Scenario studio", key: "s" }, { to: "/analysis", label: "Financials", key: "a" }, { to: "/investigations", label: "Investigations", key: "i" }, { to: "/cases", label: "Decision cases", key: "c" }, { to: "/models", label: "Models", key: "m" }, { to: "/value", label: "Value", key: "v" }] },
  { label: "Data", icon: Database, quiet: true, pages: [{ to: "/data", label: "Data and audit", key: "d" }] },
  { label: "Settings", icon: Settings, quiet: true, pages: [{ to: "/settings", label: "Settings", key: "," }] },
];

/** The page an address belongs to: the longest matching prefix wins, so /real/sources/library is not /real. */
export function locate(areas: Area[], pathname: string): { area: Area; page: Page } | null {
  let best: { area: Area; page: Page; n: number } | null = null;
  for (const area of areas) for (const page of area.pages) for (const base of [page.to, ...(page.also || [])]) {
    const hit = pathname === base || (pathname.startsWith(`${base}/`) && base !== "/real");
    if (hit && base.length > (best?.n ?? 0)) best = { area, page, n: base.length };
  }
  return best && { area: best.area, page: best.page };
}

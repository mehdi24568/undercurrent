// One search for everything: companies in the portfolio in view, portfolios, lenders, borrowers, market series, tables, pages.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Book } from "../api";
import { money } from "../book/model";
import { useSettled } from "../lib/hooks";
import type { Area } from "./nav";

interface Item { group: string; label: string; sub?: string; run: () => void }
interface Hit { kind: "portfolio" | "lender" | "series" | "table" | "borrower"; id: string; name: string; detail: string }
export interface CompanyHit { key: string; name: string; total: number | null; held: boolean }
const GROUP: Record<Hit["kind"], string> = { portfolio: "Portfolios", lender: "Lenders", series: "Markets", table: "Your tables", borrower: "Borrowers of all lenders" };
const PLACE: Record<Hit["kind"], (id: string) => string> = {
  portfolio: (id) => `/p/${id}/overview`, lender: (id) => `/lenders?open=${id}`, series: (id) => `/markets?s=${id}`, table: (id) => `/tables/${id}`, borrower: (id) => `/borrowers/${encodeURIComponent(id)}`,
};

export function Commands({ book, areas, at, cycleTheme, onClose }: { book?: Book; areas: Area[]; at: (to: string) => string; cycleTheme: () => void; onClose: () => void }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const s = useSettled(q.trim()), long = s.length >= 2;
  const everywhere = useQuery({ queryKey: ["search", s], queryFn: () => api.get<{ results: Hit[] }>(`/api/search?q=${encodeURIComponent(s)}`), enabled: long });
  const inside = useQuery({ queryKey: ["book", book?.id, "search", s, null], queryFn: () => api.get<CompanyHit[]>(`/api/portfolios/${book!.id}/search?q=${encodeURIComponent(s)}`), enabled: long && !!book });
  const items = useMemo(() => {
    const out: Item[] = [], l = q.trim().toLowerCase();
    if (long && book) for (const r of (inside.data || []).slice(0, 7)) out.push({ group: `Companies in ${book.short}`, label: r.name, sub: r.held ? `${money(r.total, { currency: book.currency })} exposure` : "not held now", run: () => nav(at(`/p/${book.id}/${r.held ? `exposure/${encodeURIComponent(r.key)}` : `timeline?company=${encodeURIComponent(r.key)}`}`)) });
    if (long) for (const k of ["portfolio", "lender", "series", "table", "borrower"] as const) for (const h of everywhere.data?.results || []) if (h.kind === k) out.push({ group: GROUP[k], label: h.name, sub: h.detail, run: () => nav(PLACE[k](h.id)) });
    for (const p of areas.flatMap((a) => a.pages)) if (!l || p.label.toLowerCase().includes(l)) out.push({ group: "Go to", label: p.label, sub: `g ${p.key}`, run: () => nav(at(p.to)) });
    if (!l || "change theme".includes(l)) out.push({ group: "Actions", label: "Change theme", run: cycleTheme });
    return out;
  }, [q, long, book, inside.data, everywhere.data, areas, at, nav, cycleTheme]);
  useEffect(() => setI(0), [q]);
  const run = (k: number) => { const it = items[k]; if (it) { it.run(); onClose(); } };
  let last = "";
  return (
    <div className="overlay" onMouseDown={onClose} role="dialog" aria-modal="true" aria-label="Search">
      <div className="palette" onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus placeholder="A company, a lender, a market, a page…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search"
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            else if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(items.length - 1, x + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
            else if (e.key === "Enter") run(i);
          }} />
        <ul role="listbox">
          {items.map((it, k) => {
            const head = it.group !== last ? <div className="grp">{it.group}</div> : null;
            last = it.group;
            return (
              <div key={it.group + it.label + k}>
                {head}
                <li role="option" aria-selected={k === i} className={k === i ? "on" : ""} onMouseEnter={() => setI(k)} onClick={() => run(k)}><span>{it.label}</span>{it.sub && <span className="sub">{it.sub}</span>}</li>
              </div>
            );
          })}
          {!items.length && <li className="muted">{everywhere.isFetching ? "Searching…" : "Nothing of that name"}</li>}
        </ul>
      </div>
    </div>
  );
}

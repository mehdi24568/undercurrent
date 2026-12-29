// What stays the same while moving through one portfolio: the reporting period, the date up to which filings count as
// known, and the company last looked at. The first two live in the address, so a link shows someone else the same view.
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { readStore, writeStore } from "../lib/storage";
import type { Figure, BookContext } from "./model";

export interface Company { key: string; name: string }
interface Ctx {
  pid: string; info: BookContext;
  /** Imported from a file, not read from filings. */
  file: boolean;
  /** The portfolio's short name, and its joint venture's name or "" where there is none. */
  me: string; jv: string;
  period: string; known: string | null; company: Company | null;
  setPeriod: (p: string | null) => void; setKnown: (d: string | null) => void; setCompany: (c: Company | null) => void;
  /** An address inside this portfolio, carrying the chosen period and date. */
  to: (path: string, params?: Record<string, string | null | undefined>) => string;
  showFigure: (f: Figure) => void; showPosition: (id: number) => void;
}
const BookCtx = createContext<Ctx | null>(null);
const key = (pid: string) => `uc.company.${pid}`;

export function useBook(): Ctx {
  const v = useContext(BookCtx);
  if (!v) throw new Error("useBook outside a portfolio");
  return v;
}

export function useBookContext(): UseQueryResult<BookContext> {
  const known = new URLSearchParams(useLocation().search).get("known");
  const pid = useParams().pid || "";
  return useQuery({ queryKey: ["book", pid, "context", known], queryFn: () => api.get<BookContext>(`/api/portfolios/${pid}/context${known ? `?known=${known}` : ""}`), staleTime: 60_000 });
}

/** One view's data, for the period and date in the address. */
export function useBookData<T>(path: string, params: Record<string, string | number | null | undefined> = {}, enabled = true): UseQueryResult<T> {
  const { pid, known } = useBook();
  const period = new URLSearchParams(useLocation().search).get("period");
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries({ period, known, ...params })) if (v !== null && v !== undefined && v !== "") q.set(k, String(v));
  const s = q.toString();
  return useQuery({ queryKey: ["book", pid, path, s], queryFn: () => api.get<T>(`/api/portfolios/${pid}/${path}${s ? `?${s}` : ""}`), enabled, staleTime: 60_000 });
}

export function BookProvider({ pid, info, onFigure, onPosition, children }: { pid: string; info: BookContext; onFigure: (f: Figure) => void; onPosition: (id: number) => void; children: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const chosen = params.get("period"), known = params.get("known");
  const [company, keep] = useState<Company | null>(() => { try { return JSON.parse(readStore(key(pid), "session") || "null"); } catch { return null; } });
  const change = useCallback((k: string, v: string | null) => setParams((old) => { const n = new URLSearchParams(old); if (v) n.set(k, v); else n.delete(k); return n; }), [setParams]);
  const setPeriod = useCallback((p: string | null) => change("period", p), [change]);
  const setKnown = useCallback((d: string | null) => setParams((old) => {
    const n = new URLSearchParams(old);
    if (d) n.set("known", d); else n.delete("known");
    n.delete("period"); // the period in view may not have been published by then
    return n;
  }), [setParams]);
  const setCompany = useCallback((c: Company | null) => { keep(c); writeStore(key(pid), c ? JSON.stringify(c) : null, "session"); }, [pid]);
  const to = useCallback((path: string, extra: Record<string, string | null | undefined> = {}) => {
    const [at, q = ""] = path.split("?"), p = at.startsWith("/") ? at : `/p/${pid}/${at}`;
    const n = new URLSearchParams(q);
    for (const [k, v] of Object.entries({ period: chosen, known, ...extra })) if (v) n.set(k, v);
    const s = n.toString();
    return s ? `${p}?${s}` : p;
  }, [pid, chosen, known]);
  const value = useMemo<Ctx>(() => ({ pid, info, file: info.kind === "file", me: info.filer.short, jv: info.filer.venture, period: chosen || info.periods[0]?.period || info.latest.period, known, company, setPeriod, setKnown, setCompany, to, showFigure: onFigure, showPosition: onPosition }),
    [pid, info, chosen, known, company, setPeriod, setKnown, setCompany, to, onFigure, onPosition]);
  return <BookCtx.Provider value={value}>{children}</BookCtx.Provider>;
}

/** Remembers the company a page is about, so the other pages can start from it. */
export function useFocusCompany(c: Company | null | undefined) {
  const { setCompany } = useBook();
  const key = c?.key, name = c?.name;
  useEffect(() => { if (key && name) setCompany({ key, name }); }, [key, name, setCompany]);
}

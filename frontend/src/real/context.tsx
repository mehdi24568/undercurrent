// What stays the same while moving through the real workspace: the reporting period, the date up to which filings count as
// known, and the company last looked at. The first two live in the address, so a link shows someone else the same view.
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { readStore, writeStore } from "../lib/storage";
import type { Figure, RealContext } from "./model";

export interface Company { key: string; name: string }
interface Ctx {
  info: RealContext; period: string; known: string | null; company: Company | null;
  setPeriod: (p: string | null) => void; setKnown: (d: string | null) => void; setCompany: (c: Company | null) => void;
  /** An address inside the workspace, carrying the chosen period and date. */
  to: (path: string, params?: Record<string, string | null | undefined>) => string;
  showFigure: (f: Figure) => void; showPosition: (id: number) => void;
}
const RealCtx = createContext<Ctx | null>(null);
const KEY = "uc.real.company";

export function useReal(): Ctx {
  const v = useContext(RealCtx);
  if (!v) throw new Error("useReal outside the real workspace");
  return v;
}

export function useRealContext(): UseQueryResult<RealContext> {
  const known = new URLSearchParams(useLocation().search).get("known");
  const { user } = useAuth(); // where a sign-in is required, signing in or out asks again
  return useQuery({ queryKey: ["real", "context", known, user?.username ?? null], queryFn: () => api.get<RealContext>(`/api/real/context${known ? `?known=${known}` : ""}`), staleTime: 60_000 });
}

/** One view's data, for the period and date in the address. */
export function useRealData<T>(path: string, params: Record<string, string | number | null | undefined> = {}, enabled = true): UseQueryResult<T> {
  const { known } = useReal();
  const period = new URLSearchParams(useLocation().search).get("period");
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries({ period, known, ...params })) if (v !== null && v !== undefined && v !== "") q.set(k, String(v));
  const s = q.toString();
  return useQuery({ queryKey: ["real", path, s], queryFn: () => api.get<T>(`/api/real/${path}${s ? `?${s}` : ""}`), enabled, staleTime: 60_000 });
}

export function RealProvider({ info, onFigure, onPosition, children }: { info: RealContext; onFigure: (f: Figure) => void; onPosition: (id: number) => void; children: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const chosen = params.get("period"), known = params.get("known");
  const [company, keep] = useState<Company | null>(() => { try { return JSON.parse(readStore(KEY, "session") || "null"); } catch { return null; } });
  const change = useCallback((k: string, v: string | null) => setParams((old) => { const n = new URLSearchParams(old); if (v) n.set(k, v); else n.delete(k); return n; }), [setParams]);
  const setPeriod = useCallback((p: string | null) => change("period", p), [change]);
  const setKnown = useCallback((d: string | null) => setParams((old) => {
    const n = new URLSearchParams(old);
    if (d) n.set("known", d); else n.delete("known");
    n.delete("period"); // the period in view may not have been published by then
    return n;
  }), [setParams]);
  const setCompany = useCallback((c: Company | null) => { keep(c); writeStore(KEY, c ? JSON.stringify(c) : null, "session"); }, []);
  const to = useCallback((path: string, extra: Record<string, string | null | undefined> = {}) => {
    const [p, q = ""] = path.split("?");
    const n = new URLSearchParams(q);
    for (const [k, v] of Object.entries({ period: chosen, known, ...extra })) if (v) n.set(k, v);
    const s = n.toString();
    return s ? `${p}?${s}` : p;
  }, [chosen, known]);
  const value = useMemo<Ctx>(() => ({ info, period: chosen || info.periods[0]?.period || info.latest.period, known, company, setPeriod, setKnown, setCompany, to, showFigure: onFigure, showPosition: onPosition }),
    [info, chosen, known, company, setPeriod, setKnown, setCompany, to, onFigure, onPosition]);
  return <RealCtx.Provider value={value}>{children}</RealCtx.Provider>;
}

/** Remembers the company a page is about, so the other pages can start from it. */
export function useFocusCompany(c: Company | null | undefined) {
  const { setCompany } = useReal();
  const key = c?.key, name = c?.name;
  useEffect(() => { if (key && name) setCompany({ key, name }); }, [key, name, setCompany]);
}

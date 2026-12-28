// The company an analyst is working on. It follows them from page to page: opening a page for a company sets it, and
// pages opened without one start from it. Kept per browser tab.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { readStore, writeStore } from "./storage";

const KEY = "uc.entity";

/** The company named by an address, if it names one. */
export function groupInUrl(pathname: string, search: string): number | null {
  const p = /^\/(?:obligor|analysis|timeline|connected)\/(\d+)/.exec(pathname);
  if (p) return Number(p[1]);
  const q = new URLSearchParams(search);
  const node = /^G(\d+)$/.exec(q.get("node") || "");
  if (node && /^\/(?:relationships|entities|network)/.test(pathname)) return Number(node[1]);
  const id = pathname === "/exposure" ? q.get("group_id") : pathname === "/investigations" ? q.get("subject") : null;
  return id && /^\d+$/.test(id) ? Number(id) : null;
}

interface Ctx { gid: number | null; clear: () => void }
const EntityCtx = createContext<Ctx>({ gid: null, clear: () => undefined });

export function EntityProvider({ children }: { children: ReactNode }) {
  const loc = useLocation();
  const named = groupInUrl(loc.pathname, loc.search);
  const [kept, setKept] = useState<number | null>(() => { const v = Number(readStore(KEY, "session")); return v > 0 ? v : null; });
  useEffect(() => { if (named !== null) { setKept(named); writeStore(KEY, String(named), "session"); } }, [named]);
  const clear = useCallback(() => { setKept(null); writeStore(KEY, null, "session"); }, []);
  const gid = named ?? kept;
  const value = useMemo(() => ({ gid, clear }), [gid, clear]);
  return <EntityCtx.Provider value={value}>{children}</EntityCtx.Provider>;
}

export const useEntity = () => useContext(EntityCtx);

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, getToken, setToken, setUnauthorizedHandler, type User } from "./api";

interface AuthState {
  user: User | null;
  ready: boolean;
  login: (username: string, password?: string) => Promise<void>;
  logout: () => void;
  can: (perm: Permission) => boolean;
}
export type Permission = "write_case" | "approve_case" | "investigate" | "resolve_entities" | "upload" | "run_scenarios" | "observe_chain" | "admin";

const PERMS: Record<Permission, string[]> = {
  write_case: ["analyst", "credit_officer", "admin"],
  approve_case: ["credit_officer", "admin"],
  investigate: ["analyst", "credit_officer", "admin"],
  resolve_entities: ["analyst", "credit_officer", "admin"],
  upload: ["analyst", "credit_officer", "admin"],
  run_scenarios: ["analyst", "credit_officer", "admin"],
  observe_chain: ["analyst", "credit_officer", "admin"],
  admin: ["admin"],
};

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const logout = useCallback(() => {
    setToken(null);
    setUser(null);
  }, []);
  useEffect(() => {
    setUnauthorizedHandler(logout);
    if (!getToken()) {
      setReady(true);
      return;
    }
    api.get<User>("/api/auth/me").then(setUser).catch(() => setToken(null)).finally(() => setReady(true));
  }, [logout]);
  const login = useCallback(async (username: string, password?: string) => {
    const r = await api.post<{ token: string; user: User }>("/api/auth/login", { username, password });
    setToken(r.token);
    setUser(r.user);
  }, []);
  const value = useMemo<AuthState>(() => ({ user, ready, login, logout, can: (p) => !!user && PERMS[p].includes(user.role) }), [user, ready, login, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside provider");
  return v;
}

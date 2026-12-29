/// <reference types="vite/client" />
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { vi } from "vitest";
import { setToken } from "../api";
import { App } from "../App";
import { AuthProvider } from "../auth";

type Reply = { status?: number; body?: unknown };
type Handler = (url: URL, init?: RequestInit) => Reply | undefined;

// Loaded without types: checking 800 KB of recorded answers would slow every type check and find nothing.
const files = import.meta.glob("./*.json", { eager: true, import: "default" }) as Record<string, Record<string, any>>;
const filings = files["./real.json"];
const REPLIES = { ...files["./fixtures.json"], ...filings };
/** Paths of one workspace only: a test can show that neither asks for the other's data. */
export const REAL_PATHS = Object.keys(filings);
export const fixture = (path: string): any => structuredClone(REPLIES[path]);
export const calls: { method: string; url: URL; body?: any }[] = [];

/** Answers requests with recorded responses of the real API. `handler` can replace any of them. */
export function serve(role: string, handler: Handler = () => undefined): void {
  calls.length = 0;
  const users = (fixture("/api/auth/demo-users").users || fixture("/api/auth/demo-users")) as any[];
  const user = users.find((u) => u.role === role) || users[0];
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const url = new URL(path, "http://test");
    calls.push({ method: init?.method || "GET", url, body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    let r = handler(url, init);
    if (!r && url.pathname === "/api/auth/me") r = { body: user };
    if (!r && url.pathname === "/api/auth/login") r = { body: { token: "test", user } };
    if (!r && url.pathname === "/api/real/scenario") r = { body: fixture(`/api/real/scenario#${Object.keys(calls[calls.length - 1].body?.markdown || {}).length ? "loans" : "none"}`) };
    if (!r && /^\/api\/ledger\/.+/.test(url.pathname)) r = { body: fixture("/api/ledger/line") };
    if (!r && url.search && url.pathname + url.search in REPLIES) r = { body: fixture(url.pathname + url.search) };
    if (!r && url.pathname === "/api/views") r = { body: { views: [] } };
    if (!r && url.pathname === "/api/entities") r = { body: { results: [], kinds: {} } };
    if (!r && url.pathname in REPLIES) r = { body: fixture(url.pathname) };
    const { status = 200, body } = r || { status: 404, body: { detail: `No recorded response for ${url.pathname}` } };
    return new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers: { "content-type": typeof body === "string" ? "text/csv" : "application/json" } });
  });
}

export const where = { current: "" };
function Where() {
  const l = useLocation();
  where.current = l.pathname + l.search;
  return null;
}

/** The whole application at one address, signed in unless `token` is null. */
export function open(address: string, token: string | null = "test") {
  setToken(token);
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}><AuthProvider><MemoryRouter initialEntries={[address]}><Where /><App /></MemoryRouter></AuthProvider></QueryClientProvider>,
  );
}

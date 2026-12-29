/// <reference types="vite/client" />
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { vi } from "vitest";
import { App } from "../App";

type Reply = { status?: number; body?: unknown };
type Handler = (url: URL, init?: RequestInit) => Reply | undefined;

// Loaded without types: checking a megabyte of recorded answers would slow every type check and find nothing.
const files = import.meta.glob("./*.json", { eager: true, import: "default" }) as Record<string, Record<string, any>>;
const REPLIES = { ...files["./book.json"], ...files["./world.json"] };
export const BOOK = "/api/portfolios/1552198";
export const PATHS = Object.keys(REPLIES);
export const fixture = (path: string): any => structuredClone(REPLIES[path]);
export const calls: { method: string; url: URL; body?: any; form?: FormData; headers: Headers }[] = [];

/** Which recorded answer belongs to a request that sends something. */
function posted(path: string, body: any, form?: FormData): string {
  if (path === `${BOOK}/scenario`) return `${path}#${Object.keys(body?.markdown || {}).length ? "loans" : "none"}`;
  if (path === "/api/files") return `${path}#${(form?.get("file") as File | null)?.name}`;
  if (path === "/api/files/look" || path === "/api/files/commit") return `${path}#${body.file === REPLIES["/api/files#prices.csv"].file ? "prices.csv" : "loans.csv"}`;
  return path;
}

/** Answers requests with recorded responses of the real API. `handler` can replace any of them. */
export function serve(handler: Handler = () => undefined): void {
  calls.length = 0;
  vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
    const url = new URL(path, "http://test"), form = init?.body instanceof FormData ? init.body : undefined, body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
    calls.push({ method: init?.method || "GET", url, body, form, headers: new Headers(init?.headers) });
    const query = new URLSearchParams(url.search);
    query.delete("since"); // a chart asks for a range that depends on the day; the recording holds one year
    const kept = query.toString() ? `?${decodeURIComponent(query.toString())}` : "";
    let r = handler(url, init);
    for (const key of [url.pathname + url.search, url.pathname + kept, posted(url.pathname, body, form), url.pathname]) if (!r && key in REPLIES) r = { body: fixture(key) };
    const { status = 200, body: answer } = r || { status: 404, body: { detail: `No recorded response for ${url.pathname}${url.search}` } };
    return new Response(status === 204 ? null : JSON.stringify(answer), { status, headers: { "content-type": "application/json" } });
  });
}

export const where = { current: "" };
function Where() {
  const l = useLocation();
  where.current = l.pathname + l.search;
  return null;
}

/** The whole application at one address. */
export function open(address: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[address]}><Where /><App /></MemoryRouter></QueryClientProvider>);
}

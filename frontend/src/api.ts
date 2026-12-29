// Thin typed client over the Undercurrent API.
import { readStore, writeStore } from "./lib/storage";

let token: string | null = readStore("uc.token", "session");
let onUnauthorized: (() => void) | null = null;

export function setToken(t: string | null): void {
  token = t;
  writeStore("uc.token", t, "session");
}
export function getToken(): string | null {
  return token;
}
export function setUnauthorizedHandler(fn: () => void): void {
  onUnauthorized = fn;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown, isForm = false): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-Undercurrent"] = "1"; // another website cannot send this without the browser asking first
  const res = await fetch(path, { method, headers, body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body) });
  if (res.status === 401 && onUnauthorized) onUnauthorized();
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: any) => d.msg).join("; ") : msg;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

export const api = {
  get: <T = any>(p: string) => request<T>("GET", p),
  post: <T = any>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T = any>(p: string, b: unknown) => request<T>("PUT", p, b),
  patch: <T = any>(p: string, b: unknown) => request<T>("PATCH", p, b),
  del: <T = any>(p: string) => request<T>("DELETE", p),
  form: <T = any>(p: string, f: FormData) => request<T>("POST", p, f, true),
};

export async function download(path: string, filename: string): Promise<void> {
  const res = await fetch(path, { headers: token ? { Authorization: `Bearer ${token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, `Export failed (${res.status} ${res.statusText})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

// ---------------------------------------------------------------- shared types
export interface User { username: string; display_name: string; role: string; title: string }
export interface Meta {
  version: string; as_of: string; knowledge_date: string; our_lender: string; synthetic: boolean; tier1_capital: number; model_version: string; showcase_group_id?: number | null;
  analytics_at: string; analytics_stale: boolean; ai: { mode: string; provider: string | null; model: string | null; configured: boolean; note: string | null; local?: boolean };
  auth_mode: string; sectors: Record<string, string>; counts: { groups: number; in_book: number; signals: number }; notice: string;
}
export interface Card {
  group_id: number; name: string; sector: string; sector_name: string; country: string; sponsor: string | null; status: string;
  default_period: string | null; pd_12m: number | null; direct_ead: number; lt_ead: number; total_ead: number; priority: number | null; rank: number | null;
  bank_direct: boolean; lookthrough: boolean;
}
export interface Signal { group_id: number; period: string; code: string; family: string; severity: "critical" | "high" | "watch"; title: string; detail: string; metrics: any; evidence: any[]; since?: string }
export interface Evidence { id: string; kind: string; category: string; label: string; value: number | string | null; unit: string; period: string | null; display: string; source: any }
export interface Claim { text: string; type: string; evidence: string[] }
export interface MemoContent { headline: string; recommendation: { action: string; text: string; evidence: string[] }; sections: { key: string; heading: string; claims: Claim[] }[]; missing_information: string[]; warnings?: string[] }

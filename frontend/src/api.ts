// Thin typed client over the Undercurrent API, and the answers more than one page uses.
import { useMutation, useQuery, useQueryClient, type UseQueryResult } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { Reconciled } from "./book/model";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}, form = body instanceof FormData;
  if (body !== undefined && !form) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-Undercurrent"] = "1"; // another website cannot send this without the browser asking first
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: body === undefined ? undefined : form ? (body as FormData) : JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "The application's own server does not answer. If it was closed, start it again.");
  }
  if (!res.ok) {
    let msg = res.statusText || `The server answered with status ${res.status}`;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join("; ") : msg;
    } catch {
      /* the error had no readable body */
    }
    throw new ApiError(res.status, msg);
  }
  return res.json() as Promise<T>;
}

export const api = {
  get: <T>(p: string) => request<T>("GET", p),
  post: <T>(p: string, b?: unknown) => request<T>("POST", p, b ?? {}),
  put: <T>(p: string, b: unknown) => request<T>("PUT", p, b),
  del: <T>(p: string) => request<T>("DELETE", p),
};

// ---------------------------------------------------------------- what every page may need
export interface Book {
  id: string; kind: "sec" | "file"; name: string; short: string; period: string; form: string; periods: number; first: string; investments: number | null; net_assets: number | null;
  positions: number; companies: number; currency: string; updated: string; reconciled: Reconciled;
}
export interface TableColumn { id: string; name: string; type: "number" | "date" | "text"; filled: number; empty: number; bad: number; note: string; distinct: number; percent?: boolean; timed?: boolean }
export interface TableInfo { id: string; name: string; kind: "series" | "table"; rows: number; columns: TableColumn[]; source: { name: string; url: string; sheet: string; read: string; header: number | null }; created: string }
export type TableEntry = Omit<TableInfo, "columns"> & { columns: number };
export interface Job { id: string; kind: string; title: string; status: "running" | "done" | "failed"; step: string; done: number; of: number; result: { message?: string }; error: string }
export interface AppState { version: string; portfolios: Book[]; tables: TableEntry[]; jobs: Job[]; online: boolean; library: { name: string; lenders: number } | null }

export function useAppState(): UseQueryResult<AppState> {
  return useQuery({ queryKey: ["state"], queryFn: () => api.get<AppState>("/api/state"), staleTime: 20_000 });
}

/** Work that runs on the server: started once, then followed until it ends. `after` runs when it ended, whichever way. */
export function useJob(start: () => Promise<Job>, after?: () => void) {
  const [id, setId] = useState<string | null>(null);
  const qc = useQueryClient(), told = useRef<string | null>(null), then = useRef(after);
  then.current = after;
  const run = useMutation({ mutationFn: start, onSuccess: (j) => { qc.setQueryData(["job", j.id], j); setId(j.id); } });
  const q = useQuery({ queryKey: ["job", id], queryFn: () => api.get<Job>(`/api/jobs/${id}`), enabled: !!id, refetchInterval: (x) => (x.state.data && x.state.data.status !== "running" ? false : 700), staleTime: 0 });
  const job = id ? q.data : undefined, ended = job && job.status !== "running";
  useEffect(() => {
    if (!ended || told.current === id) return;
    told.current = id;
    then.current?.();
  }, [ended, id]);
  return { start: () => run.mutate(), job, busy: run.isPending || (!!id && !ended && !q.isError), error: run.error || (q.isError ? q.error : null) || (job?.status === "failed" ? new Error(job.error) : null) };
}

// How the interface says what kind of statement a figure is. Shape first, colour second, words always.
import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../api";
import { stamp } from "../lib/format";
import type { LimitStatus } from "../types";
import { Drawer, ErrorBox, Loading } from "./ui";

export const KIND_LABEL: Record<string, string> = { observed: "Observed", calculated: "Calculated", model: "Model", assumption: "Assumption", inference: "Inferred" };

/** Marker used in charts: filled square for a record, ring for arithmetic, diamond for a model estimate. */
export function KindGlyph({ kind, x = 0, y = 0, r = 5, active = false }: { kind: string; x?: number; y?: number; r?: number; active?: boolean }) {
  const ring = active ? <circle cx={x} cy={y} r={r + 5} fill="none" stroke="var(--focus)" strokeWidth={1.5} /> : null;
  if (kind === "model") return <g>{ring}<path d={`M${x} ${y - r - 1}L${x + r + 1} ${y}L${x} ${y + r + 1}L${x - r - 1} ${y}Z`} fill="var(--k-model)" stroke="var(--surface)" strokeWidth={1.5} /></g>;
  if (kind === "calculated") return <g>{ring}<circle cx={x} cy={y} r={r - 0.5} fill="var(--surface)" stroke="var(--k-calculated)" strokeWidth={2} /></g>;
  return <g>{ring}<rect x={x - r + 0.5} y={y - r + 0.5} width={2 * r - 1} height={2 * r - 1} fill="var(--k-observed)" stroke="var(--surface)" strokeWidth={1.5} /></g>;
}

export function KindKey({ kinds = ["observed", "calculated", "model"], text }: { kinds?: string[]; text?: Record<string, string> }) {
  return (
    <div className="kindkey">
      {kinds.map((k) => <span key={k} title={text?.[k]}><svg width="14" height="14" aria-hidden="true"><KindGlyph kind={k} x={7} y={7} r={4.5} /></svg>{KIND_LABEL[k]}{text?.[k] && <em>{text[k]}</em>}</span>)}
    </div>
  );
}

const LIMIT: Record<LimitStatus, { label: string; cls: string }> = {
  within: { label: "Within limit", cls: "good" }, large_exposure: { label: "Large exposure", cls: "watch" }, breach: { label: "Over limit", cls: "critical" },
};
export function LimitTag({ s, title }: { s: LimitStatus | null | undefined; title?: string }) {
  if (!s) return null;
  return <span className={`sev ${LIMIT[s].cls}`} title={title}><i aria-hidden="true" />{LIMIT[s].label}</span>;
}

/** The file a record was read from. */
export function SourceDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const q = useQuery({ queryKey: ["source-document", id], queryFn: () => api.get(`/api/source-documents/${id}`) });
  const d = q.data;
  return (
    <Drawer label="Source file" eyebrow="Source file" title={d?.file || "…"} onClose={onClose}>
      {q.isError ? <ErrorBox error={q.error} /> : !d ? <Loading /> : (
        <dl className="kv">
          <dt>Contents</dt><dd>{d.description}</dd>
          <dt>Kind</dt><dd>{String(d.type).replace(/_/g, " ")}</dd>
          <dt>Rows</dt><dd className="num">{d.rows?.toLocaleString("en-US") ?? "—"}</dd>
          <dt>Loaded</dt><dd>{stamp(d.ingested_at)}</dd>
          <dt>Fingerprint</dt><dd className="mono small" style={{ overflowWrap: "anywhere" }}>{d.sha256}</dd>
          {d.synthetic && <><dt>Nature</dt><dd>Synthetic record. It describes no real organisation.</dd></>}
        </dl>
      )}
    </Drawer>
  );
}

/** What a view cannot show, and why. */
export function MissingList({ items, title = "Not in these figures" }: { items: { item: string; why: string }[]; title?: string }) {
  if (!items.length) return null;
  return (
    <div className="missing">
      <h3>{title}</h3>
      <dl>{items.map((m) => <div key={m.item}><dt>{m.item}</dt><dd>{m.why}</dd></div>)}</dl>
    </div>
  );
}

export function Provenance({ items }: { items: [string, ReactNode][] }) {
  return <dl className="provenance">{items.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>;
}

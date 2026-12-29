// One quiet mark beside a figure, and one panel behind it that answers: what is this, where does it come from, how sure is it?
import { ExternalLink } from "lucide-react";
import { useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Drawer, ErrorBox, Loading } from "../components/ui";
import { useBook } from "./context";
import { day, exact, instrumentOf, KIND_TEXT, pct, show, money, when, type Figure, type FigureKind, type Filing, type FilingRef, type PositionRow } from "./model";

/** Square: reported. Ring: calculated. Diamond: modelled. Dashed ring: inferred. The shape says it without the colour. */
export function Glyph({ kind, size = 8 }: { kind: FigureKind; size?: number }) {
  return (
    <svg className={`glyph ${kind}`} width={size} height={size} viewBox="0 0 10 10" aria-hidden="true">
      {kind === "modelled" ? <path d="M5 0.6L9.4 5L5 9.4L0.6 5Z" />
        : kind === "calculated" || kind === "inferred" ? <circle cx="5" cy="5" r="3.9" />
          : kind === "unavailable" ? <path d="M1.5 5H8.5" /> : <rect x="1.2" y="1.2" width="7.6" height="7.6" />}
    </svg>
  );
}

/** A figure with its evidence one click away. */
export function Num({ f, text, className = "" }: { f: Figure; text?: ReactNode; className?: string }) {
  const { showFigure } = useBook();
  const shown = text ?? show(f.value, f.unit);
  return (
    <button type="button" className={`figure ${className}`} onClick={(e) => { e.stopPropagation(); showFigure(f); }} title={`${KIND_TEXT[f.kind].label}: open the evidence`}
      aria-label={`${f.label}: ${typeof shown === "string" ? shown : show(f.value, f.unit)}. ${KIND_TEXT[f.kind].label}. Open the evidence`}>
      <span className="num">{shown}</span><Glyph kind={f.kind} />
    </button>
  );
}

export function KindLegend({ kinds }: { kinds: FigureKind[] }) {
  return <p className="kinds">{kinds.map((k) => <span key={k}><Glyph kind={k} />{KIND_TEXT[k].label}</span>)}</p>;
}

export function Outside({ href, children }: { href: string; children: ReactNode }) {
  return <a className="outlink" href={href} target="_blank" rel="noreferrer noopener">{children}<ExternalLink size={12} aria-hidden="true" /></a>;
}

export function FromFiling({ f }: { f: FilingRef }) {
  const { file } = useBook();
  if (file) return <dl className="facts"><div><dt>Balance of</dt><dd>{day(f.period)}</dd></div><div><dt>Origin</dt><dd>A file you imported. It names no date on which it became public.</dd></div></dl>;
  return (
    <dl className="facts">
      <div><dt>Filing</dt><dd>Form {f.form} for {day(f.period)} <span className="mono muted">{f.accession}</span></dd></div>
      <div><dt>Public since</dt><dd>{when(f.available)}</dd></div>
      {f.url && <div><dt>Original</dt><dd><Outside href={f.url}>Open the filing on sec.gov</Outside></dd></div>}
    </dl>
  );
}

export function FigureDrawer({ f, onClose }: { f: Figure; onClose: () => void }) {
  const [all, setAll] = useState(false);
  const rows = all ? f.inputs : f.inputs.slice(0, 10);
  return (
    <Drawer label="Evidence" title={f.label} onClose={onClose}>
      <div className="ev-value"><b className="num">{exact(f.value, f.unit)}</b><span><Glyph kind={f.kind} size={9} />{KIND_TEXT[f.kind].label}. {KIND_TEXT[f.kind].text}.</span></div>
      {f.how && <section><h3>How it was obtained</h3><p>{f.how}{/[.!?]$/.test(f.how) ? "" : "."}</p></section>}
      {f.inputs.length > 0 && (
        <section>
          <h3>What went into it</h3>
          <table className="t plain"><tbody>{rows.map(([label, v, unit], i) => <tr key={i}><td>{label}</td><td className="r num">{exact(v, unit)}</td></tr>)}</tbody></table>
          {f.inputs.length > rows.length && <button className="linkbtn small mt8" onClick={() => setAll(true)}>Show all {f.inputs.length}</button>}
        </section>
      )}
      {f.note && <section><h3>Keep in mind</h3><p>{f.note}</p></section>}
      {f.filing && <section><h3>Source</h3>{f.source && <p className="muted">{f.source}</p>}<FromFiling f={f.filing} /></section>}
    </Drawer>
  );
}

interface Cell { column: string; original: string; line: number; field: string | null; value: number | string | null; state: FigureKind }
interface PositionRecord {
  position: PositionRow; filing: Filing; fields: Cell[]; other: Cell[];
  history: { period: string; available: string; form: string; fair_value: number | null; cost: number | null; principal: number | null }[];
  sources: { id: number; dataset: string; file: string; url: string; last_modified: string; checksum: string; retrieved_at: string; origin: string; lines: { line: number; sha256: string }[] }[];
}

const FIELD: Record<string, string> = {
  fair_value: "Fair value", cost: "Cost", principal: "Principal", shares: "Shares", pct_net_assets: "Share of net assets", rate: "Interest rate", spread: "Spread", floor: "Floor", cash_rate: "Paid in cash",
  pik_rate: "Paid in kind", base_rate: "Reference rate", maturity: "Maturity", acquired: "Acquired", issuer: "Issuer", instrument: "Instrument", industry: "Industry", region: "Region", affiliation: "Affiliation",
};
const written = (c: Cell) => (c.value === null || c.value === undefined ? "—" : typeof c.value === "string" ? (/^\d{4}-\d\d-\d\d$/.test(c.value) ? day(c.value) : c.value)
  : ["fair_value", "cost", "principal"].includes(c.field || "") ? exact(c.value, "money") : c.field === "shares" ? c.value.toLocaleString("en-US") : pct(c.value, 2));
const tagText = (v: string) => v.replace(/^.*#/, "");

/** One position: what it is, what the source says word for word, and where that line stands. */
export function PositionDrawer({ id, onClose }: { id: number; onClose: () => void }) {
  const { pid, known, file, me } = useBook();
  const q = useQuery({ queryKey: ["book", pid, "position", id, known], queryFn: () => api.get<PositionRecord>(`/api/portfolios/${pid}/positions/${id}${known ? `?known=${known}` : ""}`) });
  const d = q.data;
  if (!d) return <Drawer label="Position" title="Position" onClose={onClose}>{q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : <Loading lines={6} />}</Drawer>;
  const p = d.position;
  const seen = new Set<string>();
  const fields = d.fields.filter((c) => !seen.has(c.column) && seen.add(c.column));
  const notes = p.problems.filter((x) => !/^no (fair value|cost) tagged$/.test(x));
  return (
    <Drawer label="Position" title={p.name} eyebrow={instrumentOf(p)} onClose={onClose}>
      <div className="ev-pair">
        <div><span>Fair value</span><b className="num">{money(p.fair_value)}</b></div>
        <div><span>Cost</span><b className="num">{money(p.cost)}</b></div>
        <div><span>Fair value over cost</span><b className="num">{p.mark === null ? "—" : pct(p.mark)}</b></div>
      </div>
      <p className="muted">{file ? "In the file you imported, for the balance of" : p.schedule === "own" ? `In ${me}'s own schedule of investments at` : "In the joint venture's schedule, printed in the same filing, at"} {day(d.filing.period)}.
        {p.fair_value === null && (file ? " The file states no value here." : " The filing states no fair value here; that is common for undrawn commitments.")}</p>
      {notes.length > 0 && <div className="noteline"><b>Worth knowing.</b> {notes.map((n) => n[0].toUpperCase() + n.slice(1)).join(". ")}.</div>}
      <section>
        <h3>What the source says</h3>
        <table className="t plain"><thead><tr><th>Field</th><th>In the source</th><th className="r">Read as</th></tr></thead>
          <tbody>{fields.map((c) => <tr key={c.column} title={`${c.column}, line ${c.line}`}><td>{FIELD[c.field || ""] || c.column}</td><td className="mono small wrap">{tagText(c.original)}</td><td className="r num"><span className="read">{written(c)}<Glyph kind={c.state} /></span></td></tr>)}</tbody></table>
        {d.other.length > 0 && <details className="more"><summary>{d.other.length} more cells of these lines</summary><table className="t plain"><tbody>{d.other.map((c, i) => <tr key={i}><td className="small">{c.column}</td><td className="mono small wrap r">{tagText(c.original)}</td></tr>)}</tbody></table></details>}
      </section>
      {d.history.length > 1 && (
        <section>
          <h3>The same line in other {file ? "files" : "filings"}</h3>
          <table className="t plain"><thead><tr><th>Balance date</th>{!file && <th>Public since</th>}<th className="r">Fair value</th><th className="r">Cost</th></tr></thead>
            <tbody>{[...d.history].reverse().map((h, i) => <tr key={i} className={h.period === d.filing.period && h.form === d.filing.form ? "sel" : ""}><td>{day(h.period)}{h.form.endsWith("/A") && <span className="muted"> amended</span>}</td>{!file && <td>{day(h.available)}</td>}<td className="r num">{money(h.fair_value)}</td><td className="r num">{money(h.cost)}</td></tr>)}</tbody></table>
        </section>
      )}
      <section>
        <h3>Where it stands</h3>
        <FromFiling f={d.filing} />
        {d.sources.map((s) => (
          <dl className="facts" key={s.id}>
            <div><dt>{file ? "File" : "Data set"}</dt><dd>{s.dataset} · {s.file}, {s.lines.length > 1 ? "lines" : "line"} {s.lines.map((l) => l.line.toLocaleString("en-US")).join(", ")} {s.url && <Outside href={s.url}>{file ? "Its web address" : "Download the set"}</Outside>}</dd></div>
            <div><dt>{file ? "Imported" : "Retrieved"}</dt><dd>{when(s.retrieved_at)}</dd></div>
            <div><dt>Checksums</dt><dd className="mono small wrap">file {s.checksum}{s.lines.map((l) => <span key={l.line} style={{ display: "block" }}>line {l.line} {l.sha256.slice(0, 32)}…</span>)}</dd></div>
          </dl>
        ))}
      </section>
    </Drawer>
  );
}

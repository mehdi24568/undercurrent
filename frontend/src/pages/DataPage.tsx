import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, download } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Fig, Loading, PanelHead, Sev } from "../components/ui";
import { num, pct, stamp } from "../lib/format";
import { Resolution } from "./Resolution";

const TABS = [["sources", "Files & checksums"], ["registry", "Sources & connectors"], ["quality", "Data quality"], ["resolution", "Identity resolution"],
  ["uploads", "Upload package"], ["imports", "Import CSV"], ["audit", "Audit log"]] as const;

function Registry() {
  const q = useQuery({ queryKey: ["registry"], queryFn: () => api.get("/api/data/registry") });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <Loading />;
  const d = q.data;
  return (
    <div className="grid">
      <section className="panel c8">
        <PanelHead label="01" title="Sources in use" tools={<span className="muted" style={{ fontSize: 12 }}>data received to {stamp(d.knowledge_date, false)}</span>} />
        <div className="tablewrap"><table className="t compact">
          <thead><tr><th>Source</th><th>Kind</th><th className="r">Rows</th><th>Latest record</th><th>Cadence</th><th>Terms</th><th>SHA-256</th></tr></thead>
          <tbody>{d.sources.map((s: any) => (
            <tr key={s.id}><td><span className="name">{s.label}</span><span className="sub">{s.path}</span></td><td>{s.kind}{s.synthetic ? " · synthetic" : ""}</td>
              <td className="r num">{num(s.rows, 0)}</td><td className="num">{s.latest_record ? stamp(s.latest_record, false) : "—"}</td><td className="muted">{s.cadence}</td><td className="muted" style={{ maxWidth: 220 }}>{s.licence}</td><td className="num muted">{s.sha256.slice(0, 10)}</td></tr>
          ))}</tbody>
        </table></div>
        <p className="panel-note">{d.note}</p>
      </section>
      <section className="panel c4">
        <PanelHead label="02" title="Connectors" />
        <ul className="mini">{d.connectors.map((c: any) => (
          <li key={c.key} style={{ display: "block" }}><b>{c.label}</b> <span className="pill">{c.status}</span><span className="sub">{c.needs}</span><span className="sub">Terms: {c.licence}</span></li>
        ))}</ul>
        <p className="panel-note">Nothing here fetches data on its own. The public-contract connector reads only when a person asks for it on the Cross-market page. The others show what they would need.</p>
      </section>
    </div>
  );
}

function Imports() {
  const qc = useQueryClient();
  const { can } = useAuth();
  const kinds = useQuery({ queryKey: ["import-kinds"], queryFn: () => api.get("/api/data/imports/kinds") });
  const [kind, setKind] = useState("trade_dependencies");
  const [file, setFile] = useState<File | null>(null);
  const preview = useMutation({ mutationFn: () => { const f = new FormData(); f.append("file", file as File); return api.form(`/api/data/imports/${kind}`, f); } });
  const commit = useMutation({ mutationFn: (id: number) => api.post(`/api/data/imports/${id}/commit`, { include_warnings: true }), onSuccess: () => qc.invalidateQueries() });
  const k = kinds.data?.kinds?.[kind];
  const p = preview.data;
  return (
    <div className="grid">
      <section className="panel c4">
        <PanelHead label="01" title="Import a CSV file" />
        {!can("upload") ? <p className="panel-note">Your role is read-only.</p> : (
          <div className="formrow">
            <label className="field">What are you importing?<select className="select" value={kind} onChange={(e) => { setKind(e.target.value); preview.reset(); commit.reset(); }}>
              {Object.entries(kinds.data?.kinds || {}).map(([key, v]: any) => <option key={key} value={key}>{v.label}</option>)}</select></label>
            {k && <div className="formula">Required: {k.required.join(", ")}<br />Optional: {k.optional.join(", ") || "—"}<br /><br />{k.example}</div>}
            <input type="file" accept=".csv,text/csv" onChange={(e) => { setFile(e.target.files?.[0] || null); preview.reset(); commit.reset(); }} aria-label="CSV file" />
            <button className="btn primary" disabled={!file || preview.isPending} onClick={() => preview.mutate()}>Validate and preview</button>
            {preview.isError && <ErrorBox error={preview.error} />}
            <p className="panel-note">Every row is validated and reported. Rejected rows are kept in the import record with their reasons; nothing is silently dropped. Names are matched to obligor groups and shown for checking.</p>
          </div>
        )}
      </section>
      <section className="panel c8">
        <PanelHead label="02" title="Preview" tools={p && <span className="row" style={{ gap: 6 }}><span className="pill">{p.counts.ok} ok</span><span className="pill warn">{p.counts.warning} warnings</span><span className="pill" style={{ borderColor: "var(--st-critical)" }}>{p.counts.error} rejected</span></span>} />
        {!p ? <Empty title="No file yet">Choose a file and validate it to see every row's outcome.</Empty> : (
          <>
            <div className="tablewrap"><table className="t compact">
              <thead><tr><th>Row</th><th>Status</th><th>Values</th><th>Matched to</th><th>Messages</th></tr></thead>
              <tbody>{p.rows.map((r: any) => (
                <tr key={r.row}><td className="num">{r.row}</td><td><Sev s={r.status === "ok" ? "good" : r.status === "warning" ? "watch" : "critical"} label={r.status} /></td>
                  <td style={{ maxWidth: 260 }}>{Object.values(r.values).join(" · ")}</td>
                  <td>{Object.values(r.resolved || {}).map((x: any, i) => <span key={i} className="sub">{x.matched ?? "—"} ({x.score})</span>)}</td>
                  <td className="muted">{r.messages.join("; ")}</td></tr>
              ))}</tbody>
            </table></div>
            <div className="row" style={{ marginTop: 10 }}>
              <button className="btn primary" disabled={commit.isPending || commit.isSuccess || p.counts.ok + p.counts.warning === 0} onClick={() => commit.mutate(p.id)}>Import {p.counts.ok + p.counts.warning} rows</button>
              {commit.data && <span>{commit.data.committed} imported, {commit.data.rejected} rejected (kept in import #{p.id}); source document #{commit.data.source_document_id}.</span>}
              {commit.isError && <ErrorBox error={commit.error} />}
            </div>
          </>
        )}
      </section>
    </div>
  );
}

export function DataPage() {
  const [sp, setSp] = useSearchParams();
  const tab = TABS.find(([k]) => k === sp.get("tab"))?.[0] ?? "sources";
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">Where every number <em>comes from</em></h1>
          <p className="lede">Loan, treasury, trade-finance, derivative, collateral, guarantee, fund, registry, borrower and digital-asset files are checked, mapped to one data model and linked to companies before any analysis runs. Every stored row keeps its source file and checksum.</p>
        </div>
      </div>
      <div className="tabs" role="tablist">{TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setSp({ tab: k }, { replace: true })}>{l}</button>)}</div>
      {tab === "sources" && <Sources />}
      {tab === "registry" && <Registry />}
      {tab === "imports" && <Imports />}
      {tab === "quality" && <Quality />}
      {tab === "resolution" && <Resolution />}
      {tab === "uploads" && <Uploads />}
      {tab === "audit" && <Audit />}
    </div>
  );
}

function Sources() {
  const q = useQuery({ queryKey: ["sources"], queryFn: () => api.get("/api/data/sources") });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <Loading />;
  return (
    <div className="tablewrap"><table className="t">
      <thead><tr><th>#</th><th>Source</th><th>Type</th><th>Path</th><th className="r">Rows</th><th>SHA-256</th><th>Ingested</th></tr></thead>
      <tbody>{q.data.sources.map((s: any) => (
        <tr key={s.id}><td className="num muted">{s.id}</td><td><span className="name">{s.description}</span>{s.synthetic && <span className="sub">synthetic</span>}</td><td className="mono tiny">{s.type}</td><td className="mono tiny">{s.path}</td><td className="r num">{s.rows.toLocaleString()}</td><td className="mono tiny" title={s.sha256}>{s.sha256.slice(0, 16)}…</td><td className="mono tiny">{s.ingested_at.slice(0, 16).replace("T", " ")}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

function Quality() {
  const q = useQuery({ queryKey: ["quality"], queryFn: () => api.get("/api/data/quality") });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <Loading />;
  const d = q.data;
  const er = d.entity_resolution_eval?.overall;
  return (
    <div className="grid">
      <div className="c12">
        <div className="strip">
          <Fig label="Statements ok" value={(d.statements.ok || 0).toLocaleString()} sub={`${d.statements.review || 0} need review · ${d.statements.flagged || 0} flagged`} />
          <Fig label="Auto-corrected" value={d.by_type.unit_error_autocorrected || 0} sub="thousand-fold unit slips" />
          <Fig label="Open issues" value={d.by_status.open || 0} />
          <Fig label="Names auto-linked" value={(d.aliases.auto || 0).toLocaleString()} sub={`${d.aliases.pending || 0} awaiting review`} />
          {er && <Fig label="ER precision (vs truth)" value={pct(er.auto_precision, 1)} sub={`recall ${pct(er.auto_recall, 1)} · synthetic ground truth`} />}
        </div>
      </div>
      <section className="panel c8">
        <PanelHead title="Issues" tools={<span className="muted tiny">latest 300</span>} />
        <div className="tablewrap" style={{ maxHeight: 560, overflowY: "auto" }}>
          <table className="t compact"><thead><tr><th>Obligor</th><th>Period</th><th>Issue</th><th>Status</th></tr></thead>
            <tbody>{d.issues.map((i: any) => <tr key={i.id}><td className="small">{i.group_name || "—"}</td><td className="mono tiny">{i.period}</td><td className="small"><Sev s={i.severity === "high" ? "high" : "watch"} label={i.type.replace(/_/g, " ")} /><span className="sub">{i.detail}</span></td><td className="tiny">{i.status.replace("_", " ")}</td></tr>)}</tbody></table>
        </div>
      </section>
      <section className="panel c4">
        <PanelHead title="Name resolution by source" />
        <div className="tablewrap"><table className="t compact"><thead><tr><th>Source</th><th>Status</th><th className="r">Names</th></tr></thead>
          <tbody>{d.aliases_by_source.map((r: any, i: number) => <tr key={i}><td className="mono tiny">{r.source}</td><td className="small">{r.status}</td><td className="r num">{r.n}</td></tr>)}</tbody></table></div>
        <p className="panel-note">Accuracy is measured against the generator's ground truth and is shown for transparency; real data will be noisier.</p>
      </section>
    </div>
  );
}

function Uploads() {
  const qc = useQueryClient();
  const { can } = useAuth();
  const [group, setGroup] = useState<{ id: number; name: string } | null>(null);
  const [term, setTerm] = useState("");
  const [period, setPeriod] = useState("2026Q4");
  const [unit, setUnit] = useState("USD m");
  const [file, setFile] = useState<File | null>(null);
  const search = useQuery({ queryKey: ["search", term], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(term)}`), enabled: term.length >= 2 && !group });
  const list = useQuery({ queryKey: ["uploads"], queryFn: () => api.get("/api/data/uploads") });
  const preview = useMutation({
    mutationFn: () => { const f = new FormData(); f.append("group_id", String(group!.id)); f.append("period", period); f.append("unit", unit); f.append("file", file!); return api.form("/api/data/uploads", f); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["uploads"] }),
  });
  const commit = useMutation({ mutationFn: (o: { id: number; override: boolean }) => api.post(`/api/data/uploads/${o.id}/commit`, { override: o.override }), onSuccess: () => qc.invalidateQueries({ queryKey: ["uploads"] }) });
  const p = preview.data;
  const high = p?.issues?.some((i: any) => i.severity === "high");
  return (
    <div className="grid">
      <section className="panel c5">
        <PanelHead title="Upload a reporting package" tools={<button className="btn sm ghost" onClick={() => download("/api/data/uploads/template", "reporting-package-template.csv")}>Template (CSV)</button>} />
        {!can("upload") ? <div className="callout info">Your role is read-only.</div> : (
          <div className="stack">
            <label className="field">Obligor group
              {group ? <span className="row"><b style={{ textTransform: "none", letterSpacing: 0, fontFamily: "var(--font-sans)", fontSize: 13, color: "var(--ink)" }}>{group.name}</b><button className="btn sm ghost" onClick={() => { setGroup(null); setTerm(""); }}>change</button></span>
                : <input className="input" value={term} onChange={(e) => setTerm(e.target.value)} placeholder="Search by name" />}
            </label>
            {!group && search.data?.results?.length > 0 && (
              <ul className="siglist">{search.data.results.slice(0, 6).map((r: any) => <li key={r.group_id} style={{ gridTemplateColumns: "1fr", cursor: "pointer", paddingLeft: 6 }} onClick={() => setGroup({ id: r.group_id, name: r.name })}><span><b>{r.name}</b> <span className="muted tiny">{r.sector_name}</span></span></li>)}</ul>
            )}
            <div className="row">
              <label className="field">Period<input className="input" value={period} onChange={(e) => setPeriod(e.target.value)} style={{ width: 110 }} /></label>
              <label className="field">Units<select className="select" value={unit} onChange={(e) => setUnit(e.target.value)}><option>USD m</option><option>USD k</option><option>USD</option></select></label>
            </div>
            <label className="field">File (.csv or .xlsx, two columns: label, value)<input type="file" accept=".csv,.xlsx" onChange={(e) => setFile(e.target.files?.[0] || null)} /></label>
            <button className="btn primary" disabled={!group || !file || preview.isPending} onClick={() => preview.mutate()}>{preview.isPending ? "Spreading…" : "Preview mapping"}</button>
            {preview.isError && <ErrorBox error={preview.error} />}
          </div>
        )}
      </section>
      <section className="panel c7">
        <PanelHead title="Preview" tools={p && <span className="muted tiny">upload #{p.id} · {p.group_name} · {p.period}</span>} />
        {!p ? <Empty title="Nothing to preview">Labels are mapped to the canonical chart of accounts by synonym, normalised match or fuzzy match, scaled to USD m, and checked against accounting identities and the prior quarter.</Empty> : (
          <>
            {p.issues.length > 0 && <div className="stack" style={{ gap: 4, marginBottom: 10 }}>{p.issues.map((i: any, k: number) => <div key={k} className="small"><Sev s={i.severity === "high" ? "high" : "watch"} label={i.issue_type.replace(/_/g, " ")} /> {i.detail}</div>)}</div>}
            <div className="tablewrap"><table className="t compact"><thead><tr><th>Borrower label</th><th>Mapped to</th><th>Method</th><th className="r">Confidence</th><th className="r">Value (USD m)</th></tr></thead>
              <tbody>{p.mapping.map((m: any, i: number) => <tr key={i}><td>{m.label}</td><td>{m.item || <span className="sev high"><i />unmapped</span>}</td><td className="mono tiny">{m.method}</td><td className="r num">{pct(m.confidence, 0)}</td><td className="r num">{m.item ? num(p.values.values[m.item], 2) : "—"}</td></tr>)}</tbody></table></div>
            <div className="row mt16">
              <button className="btn primary" disabled={commit.isPending || commit.data?.id === p.id} onClick={() => commit.mutate({ id: p.id, override: !!high })}>{high ? "Commit despite high-severity issues" : "Commit statement"}</button>
              {commit.data?.id === p.id && <span className="sev good"><i />{commit.data.note}</span>}
            </div>
            {commit.isError && <ErrorBox error={commit.error} />}
          </>
        )}
      </section>
      <section className="panel c12">
        <PanelHead title="Recent uploads" />
        {!list.data?.uploads?.length ? <p className="small muted">None yet.</p> : (
          <div className="tablewrap"><table className="t compact"><thead><tr><th>#</th><th>File</th><th>Obligor</th><th>Period</th><th>Status</th><th className="r">Issues</th><th>By</th><th>SHA-256</th></tr></thead>
            <tbody>{list.data.uploads.map((u: any) => <tr key={u.id}><td className="num">{u.id}</td><td className="small">{u.filename}</td><td className="small">{u.group_name}</td><td className="mono tiny">{u.period}</td><td className="small">{u.status}</td><td className="r num">{u.issues}</td><td className="small">{u.created_by}</td><td className="mono tiny">{u.sha256}</td></tr>)}</tbody></table></div>
        )}
      </section>
    </div>
  );
}

function Audit() {
  const q = useQuery({ queryKey: ["audit"], queryFn: () => api.get("/api/audit?limit=300") });
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <Loading />;
  const ch = q.data.chain;
  return (
    <>
      <div className={ch.ok ? "callout info" : "errorbox"} style={{ marginBottom: 12 }}>
        {ch.ok ? <>Hash chain intact: {ch.entries} entries verified; head <span className="mono">{ch.head?.slice(0, 16)}…</span></> : ch.reason === "parallel" ? <>The chain forks at entry {ch.broken_at}: it links to an earlier entry than the one before it, and its own content is intact. Versions before 0.5 wrote this when two actions happened in the same instant. The entries after it are not verified.</> : <>Hash chain broken at entry {ch.broken_at}. An entry was changed or removed outside the application.</>}
      </div>
      <div className="tablewrap"><table className="t compact">
        <thead><tr><th>#</th><th>Time (UTC)</th><th>Actor</th><th>Action</th><th>Object</th><th>Details</th><th>Hash</th></tr></thead>
        <tbody>{q.data.entries.map((a: any) => <tr key={a.id}><td className="num muted">{a.id}</td><td className="mono tiny">{a.ts.slice(0, 19).replace("T", " ")}</td><td className="small">{a.actor}</td><td className="mono tiny">{a.action}</td><td className="mono tiny">{a.object_type} {a.object_id}</td><td className="tiny muted" style={{ maxWidth: 380 }}><span className="clamp2" style={{ overflowWrap: "anywhere" }} title={JSON.stringify(a.details)}>{detailText(a.details)}</span></td><td className="mono tiny">{a.hash}</td></tr>)}</tbody>
      </table></div>
    </>
  );
}

/** Audit details as "key: value" pairs. The exact JSON stays in the tooltip, because it is what the hash covers. */
function detailText(d: Record<string, unknown> | null): string {
  return Object.entries(d || {})
    .filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && v.length === 0))
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "object" ? JSON.stringify(v) : String(v)}`)
    .join(" · ");
}

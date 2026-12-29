import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorBox, Loading, PanelHead } from "../components/ui";
import { isNum, money, num, pct, stamp } from "../lib/format";

const SECTIONS: [string, string][] = [["reconciliation", "Exposure reconciled"], ["intelligence", "Found by the analysis"], ["signals", "Alert quality"], ["workflow", "Investigations and decisions"],
  ["evidence", "Evidence coverage"], ["data", "Data work"], ["adoption", "Use"], ["economics", "What it could be worth"]];

function show(m: any): string {
  const v = m.value;
  if (v === null || v === undefined) return m.kind === "not_measured" ? "not measured" : "no data yet";
  if (m.unit === "share") return pct(v, 0);
  if (m.unit === "USD m") return money(v);
  if (m.unit === "USD") return `$${num(v, 0)}`;
  if (m.unit === "hours" || m.unit === "analyst hours") return `${num(v, 1)} h`;
  return isNum(v) ? num(v, 0) : String(v);
}

function Comparison({ c, kinds }: { c: any; kinds: Record<string, string> }) {
  const f = (v: number | null) => (!isNum(v) ? "—" : c.unit === "share" ? pct(v, 0) : c.unit === "USD m" ? money(v) : num(v, 0));
  const hi = Math.max(1e-9, c.unit === "share" ? 1 : 0, c.baseline.value || 0, c.platform.value || 0);
  const row = (r: any, color: string) => (
    <>
      <span className={color === "var(--s1)" ? "" : "ink2"}>{r.label}</span>
      <span className="bar" aria-hidden="true"><i style={{ width: `${((r.value || 0) / hi) * 100}%`, background: color }} /></span>
      <span className="num"><b>{f(r.value)}</b>{r.errors != null && <span className="muted"> · {num(r.errors, 0)} {r.errors === 1 ? (c.error_label || "errors").replace(/s$/, "") : c.error_label || "errors"}</span>}</span>
    </>
  );
  return (
    <div className="cmp">
      <div><b>{c.task}</b><span className="sub" style={{ display: "block" }}>{c.measure}</span><span className="sub muted" style={{ display: "block" }}>{c.sample}</span></div>
      <div><div className="bars">{row(c.baseline, "var(--axis)")}{row(c.platform, "var(--s1)")}</div>
        <p className="panel-note"><span className={`vkind ${c.kind}`}>{kinds[c.kind] || c.kind}</span> {c.note}</p></div>
    </div>
  );
}

export function Value() {
  const { user } = useAuth();
  const q = useQuery({ queryKey: ["value"], queryFn: () => api.get("/api/value") });
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  const d = q.data;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">What the platform measurably did, <em>and what that may be worth</em></h1>
          <p className="lede">Every figure says what kind it is: observed in the records of work done here, calculated from source data, estimated on test data, predicted by a model, confirmed by a person, or hypothetical. Different kinds are never added together, and an alert or an exposure found is never counted as a loss avoided.</p>
        </div>
      </div>
      {!d ? <Loading /> : (
        <>
          {d.comparisons?.length > 0 && (
            <section className="panel" style={{ marginBottom: 22 }}>
              <PanelHead title="Against a simpler way of doing the same task" tools={<span className="muted tiny">same data, same question, measured on synthetic data</span>} />
              {d.comparisons.map((c: any) => <Comparison key={c.key} c={c} kinds={d.kinds} />)}
            </section>
          )}
          {SECTIONS.map(([key, label]) => {
            const ms = d.metrics.filter((m: any) => m.section === key);
            if (!ms.length) return null;
            return (
              <section className="panel" key={key} style={{ marginBottom: 22 }}>
                <PanelHead title={label} />
                <div className="vgrid">{ms.map((m: any) => (
                  <div className="vcell" key={m.key}>
                    <div className="k"><span className="lbl">{m.label}</span><span className={`vkind ${m.kind}`}>{d.kinds[m.kind] || m.kind}</span></div>
                    <div className="val">{show(m)}</div>
                    <div className="f">{m.formula}</div>
                    {m.inputs && Object.keys(m.inputs).length > 0 && <div className="f" style={{ color: "var(--muted)" }}>{Object.entries(m.inputs).slice(0, 6).map(([k, v]: any) => `${k}: ${typeof v === "object" ? `${v.count} × ${v.minutes_each} min = ${v.hours} h` : v}`).join(" · ")}</div>}
                    {m.note && <div className="n">{m.note}</div>}
                  </div>
                ))}</div>
              </section>
            );
          })}
          {d.workflows?.length > 0 && (
            <section className="panel" style={{ marginBottom: 22 }}>
              <PanelHead title="Who uses it, and for which decision" />
              <div className="tablewrap"><table className="t">
                <thead><tr><th>Role and question</th><th>Data and process</th><th>Output and evidence</th><th>Human decision</th><th>Expected benefit</th></tr></thead>
                <tbody>{d.workflows.map((w: any) => (
                  <tr key={w.persona}><td style={{ minWidth: 180 }}><Link className="name" to={w.page}>{w.persona}</Link><span className="sub">{w.problem}</span></td><td className="small ink2" style={{ minWidth: 200 }}>{w.data}.<span className="sub">{w.process}</span></td>
                    <td className="small ink2" style={{ minWidth: 180 }}>{w.output}.<span className="sub">{w.evidence}</span></td><td className="small">{w.decision}</td><td className="small ink2">{w.benefit}</td></tr>
                ))}</tbody>
              </table></div>
            </section>
          )}
          <Assumptions rows={d.assumptions} editable={user?.role === "admin"} />
          <ul className="steps" style={{ marginTop: 16 }}>{d.principles.map((p: string) => <li key={p}>{p}</li>)}</ul>
        </>
      )}
    </div>
  );
}

function Assumptions({ rows, editable }: { rows: any[]; editable: boolean }) {
  const qc = useQueryClient();
  const [edit, setEdit] = useState<Record<string, string>>({});
  const m = useMutation({ mutationFn: (b: { key: string; value: number }) => api.put(`/api/value/assumptions/${b.key}`, { value: b.value }), onSuccess: () => qc.invalidateQueries({ queryKey: ["value"] }) });
  return (
    <section className="panel">
      <PanelHead title="Declared baselines" tools={<span className="muted" style={{ fontSize: 12 }}>{editable ? "Administrators can replace illustrative defaults with measured baselines." : "Read-only for your role."}</span>} />
      <div className="tablewrap"><table className="t">
        <thead><tr><th>Assumption</th><th className="r">Value</th><th>Unit</th><th>Source</th><th>Updated</th>{editable && <th />}</tr></thead>
        <tbody>{rows.map((a) => (
          <tr key={a.key}><td><span className="name">{a.label}</span><span className="sub">{a.description}</span></td>
            <td className="r num">{editable ? <input className="input" style={{ width: 90, textAlign: "right" }} value={edit[a.key] ?? String(a.value)} onChange={(e) => setEdit((s) => ({ ...s, [a.key]: e.target.value }))} aria-label={a.label} /> : num(a.value, 0)}</td>
            <td>{a.unit}</td><td><span className={`pill${a.source === "illustrative default" ? " warn" : ""}`}>{a.source}</span></td><td className="num">{a.updated_by} · {a.updated_at ? stamp(a.updated_at, false) : ""}</td>
            {editable && <td><button className="btn sm" disabled={edit[a.key] === undefined || isNaN(Number(edit[a.key])) || m.isPending} onClick={() => m.mutate({ key: a.key, value: Number(edit[a.key]) })}>Save</button></td>}</tr>
        ))}</tbody>
      </table></div>
    </section>
  );
}

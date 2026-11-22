import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { ErrorBox, Loading, PanelHead } from "../components/ui";
import { isNum, money, num, pct } from "../lib/format";

const KIND_LABEL: Record<string, string> = { measured: "Measured", calculated: "Calculated", estimate: "Estimate", not_measured: "Not measured" };
const SECTIONS: [string, string][] = [["workflow", "Workflow"], ["signals", "Alert usefulness"], ["evidence", "Evidence coverage"], ["intelligence", "Intelligence surfaced"],
  ["data", "Data work automated"], ["adoption", "Adoption"], ["economics", "Economic estimates"]];

function show(m: any): string {
  const v = m.value;
  if (v === null || v === undefined) return m.kind === "not_measured" ? "not measured" : "no data yet";
  if (m.unit === "share") return pct(v, 0);
  if (m.unit === "USD m") return money(v);
  if (m.unit === "USD") return `$${num(v, 0)}`;
  if (m.unit === "hours" || m.unit === "analyst hours") return `${num(v, 1)} h`;
  return isNum(v) ? num(v, 0) : String(v);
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
          <div className="eyebrow"><span className="dot" />Value realisation</div>
          <h1 className="page-title">What the platform measurably did, <em>and what that may be worth</em></h1>
          <p className="lede">Measured results come from records of work done here. Calculated results are what the analytics surfaced. Estimates multiply a measured count by a declared baseline, with the formula shown. Outcomes we cannot attribute are listed as not measured. These four kinds are never added together.</p>
        </div>
      </div>
      {!d ? <Loading /> : (
        <>
          {SECTIONS.map(([key, label]) => {
            const ms = d.metrics.filter((m: any) => m.section === key);
            if (!ms.length) return null;
            return (
              <section className="panel" key={key} style={{ marginBottom: 22 }}>
                <PanelHead title={label} />
                <div className="vgrid">{ms.map((m: any) => (
                  <div className="vcell" key={m.key}>
                    <div className="k"><span className="lbl">{m.label}</span><span className={`vkind ${m.kind}`}>{KIND_LABEL[m.kind]}</span></div>
                    <div className="val">{show(m)}</div>
                    <div className="f">{m.formula}</div>
                    {m.inputs && Object.keys(m.inputs).length > 0 && <div className="f" style={{ color: "var(--muted)" }}>{Object.entries(m.inputs).slice(0, 6).map(([k, v]: any) => `${k}: ${typeof v === "object" ? `${v.count} × ${v.minutes_each} min = ${v.hours} h` : v}`).join(" · ")}</div>}
                    {m.note && <div className="n">{m.note}</div>}
                  </div>
                ))}</div>
              </section>
            );
          })}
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
            <td>{a.unit}</td><td><span className={`pill${a.source === "illustrative default" ? " warn" : ""}`}>{a.source}</span></td><td className="num">{a.updated_by} · {(a.updated_at || "").slice(0, 10)}</td>
            {editable && <td><button className="btn sm" disabled={edit[a.key] === undefined || isNaN(Number(edit[a.key])) || m.isPending} onClick={() => m.mutate({ key: a.key, value: Number(edit[a.key]) })}>Save</button></td>}</tr>
        ))}</tbody>
      </table></div>
    </section>
  );
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Fig, Loading, PanelHead } from "../components/ui";
import { money, num, pct, stamp } from "../lib/format";

const VIEWS: [string, string][] = [["names", "Names to review"], ["duplicates", "Possible duplicates"], ["history", "Decisions"]];

/** Identity work: which company a name belongs to, and whether two companies are the same one. */
export function Resolution() {
  const [sp, setSp] = useSearchParams();
  const view = sp.get("view") || "names";
  return (
    <>
      <div className="seg" role="tablist" aria-label="Identity work" style={{ marginBottom: 16 }}>
        {VIEWS.map(([k, l]) => <button key={k} role="tab" aria-selected={view === k} className={view === k ? "on" : ""} onClick={() => setSp({ tab: "resolution", view: k }, { replace: true })}>{l}</button>)}
      </div>
      {view === "duplicates" ? <Duplicates /> : view === "history" ? <History /> : <Names />}
    </>
  );
}

function useRefresh() {
  const qc = useQueryClient();
  // an identity decision can move exposure between companies, so every cached figure is stale
  return () => qc.invalidateQueries();
}

function Names() {
  const { can } = useAuth();
  const [sp] = useSearchParams();
  const wanted = sp.get("alias");
  const [status, setStatus] = useState("pending");
  const [note, setNote] = useState<Record<number, string>>({});
  const refresh = useRefresh();
  const q = useQuery({ queryKey: ["resolution", status], queryFn: () => api.get(`/api/data/resolution?status=${status}`) });
  const act = useMutation({
    mutationFn: (a: { id: number; action: string; entity_ref?: string }) => api.post(`/api/data/resolution/${a.id}`, { action: a.action, entity_ref: a.entity_ref, note: note[a.id] || "" }),
    onSuccess: refresh,
  });
  const undo = useMutation({ mutationFn: (id: number) => api.post(`/api/data/resolution/${id}/undo`, { note: note[id] || "" }), onSuccess: refresh });
  const mayAct = can("resolve_entities");
  const rows = [...(q.data?.rows || [])].sort((a: any, b: any) => Number(String(b.id) === wanted) - Number(String(a.id) === wanted));
  return (
    <>
      <div className="filters">
        {["pending", "unmatched", "confirmed", "rejected"].map((s) => <button key={s} className={`tag ${status === s ? "on" : ""}`} onClick={() => setStatus(s)}>{s}</button>)}
        {q.data && <span className="small muted">{num(q.data.total, 0)} names{q.data.ead_at_stake > 0 ? `, ${money(q.data.ead_at_stake)} of exposure waiting for a company` : ""}</span>}
      </div>
      <p className="panel-note" style={{ marginTop: 0 }}>A name is linked automatically when its match probability is at least 90% and no other company comes within 8 points. Between 20% and 90%, or with a close runner-up, it waits here. Confirming a match re-links every record that used the name, and you can undo it.</p>
      {(act.data || undo.data) && <div className="callout info mb8" role="status">{(undo.data || act.data).note}</div>}
      {(act.isError || undo.isError) && <ErrorBox error={act.error || undo.error} />}
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !q.data ? <Loading /> : !rows.length ? <Empty title="Nothing here">No {status} names.</Empty> : (
        <div className="tablewrap"><table className="t">
          <thead><tr><th>Name as reported</th><th>Candidates, probability and evidence</th><th className="r">Exposure</th><th>Used by</th>{mayAct && <th>Your note</th>}</tr></thead>
          <tbody>{rows.map((a: any) => (
            <tr key={a.id} className={String(a.id) === wanted ? "hit" : ""}>
              <td style={{ minWidth: 210 }}><span className="name mono">{a.raw_name}</span><span className="sub">{a.source}{a.country ? ` · ${a.country}` : ""}{a.reviewed_by ? ` · decided by ${a.reviewed_by}` : ""}</span>{status === "confirmed" && a.entity_name && <span className="sub">→ {a.entity_name}</span>}</td>
              <td>
                {a.candidates.slice(0, 3).map((c: any, i: number) => (
                  <div key={c.ref} className="cand">
                    <span className="num" style={{ color: i === 0 ? "var(--ink)" : "var(--muted)" }}>{c.p > 0 && c.p < 0.005 ? "<1%" : pct(c.p, 0)}</span>
                    <span><b>{c.name}</b> <span className="muted tiny mono">{c.country} · {c.kind} · {c.ref}</span>
                      <span className="sub">{(c.reasons || []).slice(0, 4).map((r: any) => <span key={r.feature} className={`why ${r.contribution < 0 ? "neg" : ""}`} title={`contribution ${r.contribution > 0 ? "+" : ""}${r.contribution.toFixed(1)} to the log-odds`}>{r.contribution < 0 ? "−" : "+"} {r.label} {r.value}</span>)}</span></span>
                    {mayAct && status !== "confirmed" ? <button className="btn sm" onClick={() => act.mutate({ id: a.id, action: "confirm", entity_ref: c.ref })} disabled={act.isPending}>{i === 0 ? "Confirm" : "Link this"}</button> : <span />}
                  </div>
                ))}
                {!a.candidates.length && <span className="muted">No company is close enough.</span>}
              </td>
              <td className="r num">{a.ead ? <Link to={`/exposure?q=${encodeURIComponent(a.raw_name)}`}>{money(a.ead)}</Link> : <span className="muted">none</span>}</td>
              <td className="small nowrap">{[[a.usage.holdings, "fund rows"], [a.usage.filings, "filings"], [a.usage.trade, "trade links"]].filter(([n]) => n).map(([n, l]) => <div key={l as string}>{n} {l}</div>)}</td>
              {mayAct && <td style={{ minWidth: 170 }}><input className="input w100" placeholder="Reason (optional)" value={note[a.id] || ""} maxLength={500} onChange={(e) => setNote((s) => ({ ...s, [a.id]: e.target.value }))} aria-label={`Note for ${a.raw_name}`} />
                <div className="row mt8">{status === "pending" && <button className="btn sm ghost" disabled={act.isPending} onClick={() => act.mutate({ id: a.id, action: "reject" })}>None of these</button>}
                  {a.reviewed_by && ["confirmed", "rejected"].includes(status) && <button className="btn sm ghost" disabled={undo.isPending} onClick={() => undo.mutate(a.id)}>Undo</button>}</div></td>}
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </>
  );
}

function Side({ x, g, total }: { x: any; g: string; total: number }) {
  return (
    <div>
      <b>{x.name}</b> {x.legal_form}<span className="sub mono">{x.ref}</span>
      <dl className="kv mt8"><dt>Group</dt><dd>{g}</dd><dt>Address</dt><dd>{x.address || "not recorded"}</dd><dt>LEI</dt><dd className="mono tiny">{x.lei || "none"}</dd><dt>Registry</dt><dd>{x.status}</dd><dt>Exposure</dt><dd className="num">{money(total)}</dd></dl>
    </div>
  );
}

function Duplicates() {
  const { can } = useAuth();
  const refresh = useRefresh();
  const q = useQuery({ queryKey: ["duplicates"], queryFn: () => api.get("/api/data/duplicates") });
  const [reason, setReason] = useState<Record<string, string>>({});
  const [open, setOpen] = useState<string | null>(null);
  const [undoing, setUndoing] = useState<number | null>(null);
  const [undoReason, setUndoReason] = useState("");
  const merge = useMutation({
    mutationFn: (c: any) => api.post("/api/data/merges", { survivor_group_id: c.survivor_group_id, merged_group_id: c.merged_group_id, reason: reason[key(c)], evidence: c.evidence }),
    onSuccess: () => { setOpen(null); refresh(); },
  });
  const reverse = useMutation({ mutationFn: (id: number) => api.post(`/api/data/merges/${id}/reverse`, { note: undoReason }), onSuccess: () => { setUndoing(null); setUndoReason(""); refresh(); } });
  const key = (c: any) => `${c.survivor_group_id}-${c.merged_group_id}`;
  if (q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  const d = q.data;
  if (!d) return <Loading />;
  const ev = d.evaluation;
  const done = merge.data;
  return (
    <>
      <div className="strip">
        <Fig label="Possible duplicates" value={d.candidates.length} sub="waiting for a decision" />
        <Fig label="Merged" value={d.merges.filter((m: any) => m.status === "active").length} sub="can be reversed" />
        {ev && <Fig label="Detector check" value={`${ev.found} of ${ev.planted}`} sub={`planted duplicates found · ${ev.false_candidates} false`} />}
      </div>
      <p className="panel-note" style={{ marginTop: 0 }}>{d.note} {ev?.note}</p>
      {done && <div className="callout info mb8" role="status">{done.note} Book total before {money(done.book_total_before)}, after {money(done.book_total_after)}.</div>}
      {(merge.isError || reverse.isError) && <ErrorBox error={merge.error || reverse.error} />}
      {!d.candidates.length ? <Empty title="No possible duplicates" /> : (
        <div className="tablewrap"><table className="t">
          <thead><tr><th>Keep</th><th>Merge into it</th><th>Evidence</th><th className="r">Combined exposure</th><th /></tr></thead>
          <tbody>{d.candidates.map((c: any) => {
            const k = key(c);
            const [s, m] = c.a.group_id === c.survivor_group_id ? [c.a, c.b] : [c.b, c.a];
            const isOpen = open === k;
            return (
              <tr key={k}>
                <td style={{ minWidth: 200 }}>{isOpen ? <Side x={s} g={c.survivor_name} total={c.preview.survivor.total_ead} /> : <><Link className="name" to={`/obligor/${c.survivor_group_id}`}>{s.name}</Link><span className="sub mono">{s.ref}</span></>}</td>
                <td style={{ minWidth: 200 }}>{isOpen ? <Side x={m} g={c.merged_name} total={c.preview.merged.total_ead} /> : <><span className="name">{m.name}</span><span className="sub mono">{m.ref} · {m.status}</span></>}</td>
                <td className="small">{c.evidence.map((e: any, i: number) => <div key={i}>{e.label}: <span className="muted">{e.value}</span></div>)}<span className="sub">{c.relation}</span></td>
                <td className="r num">{money(c.preview.combined_total_ead)}<span className="sub">{pct(c.preview.combined_pct_tier1)} of Tier 1</span></td>
                <td style={{ minWidth: isOpen ? 230 : 90 }}>
                  {!can("resolve_entities") ? null : !isOpen ? <button className="btn sm" onClick={() => setOpen(k)}>Review</button> : (
                    <div className="formrow">
                      <label className="field">Why are they the same company?<textarea className="input" rows={2} value={reason[k] || ""} maxLength={1000} onChange={(e) => setReason((r) => ({ ...r, [k]: e.target.value }))} placeholder="At least 10 characters" /></label>
                      <div className="row"><button className="btn sm primary" disabled={(reason[k] || "").trim().length < 10 || merge.isPending} onClick={() => merge.mutate(c)}>Merge</button><button className="btn sm ghost" onClick={() => setOpen(null)}>Cancel</button></div>
                      <p className="panel-note">{c.preview.note}</p>
                    </div>
                  )}
                </td>
              </tr>
            );
          })}</tbody>
        </table></div>
      )}
      {d.merges.length > 0 && (
        <section className="panel mt24">
          <PanelHead title="Merges" />
          <div className="tablewrap"><table className="t compact">
            <thead><tr><th>Kept</th><th>Merged</th><th>Reason</th><th>By</th><th>Status</th><th /></tr></thead>
            <tbody>{d.merges.map((m: any) => (
              <tr key={m.id}><td className="name">{m.survivor_name}</td><td>{m.merged_name}</td><td className="small ink2">{m.reason}</td><td className="small">{m.created_by}<span className="sub">{stamp(m.created_at)}</span></td>
                <td>{m.status === "active" ? <span className="pill new">active</span> : <><span className="pill">reversed by {m.reversed_by}</span><span className="sub">{m.reversal_reason}</span></>}</td>
                <td>{m.status === "active" && can("resolve_entities") && (undoing === m.id ? (
                  <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); reverse.mutate(m.id); }}><input className="input" autoFocus placeholder="Reason for reversing" value={undoReason} maxLength={500} onChange={(e) => setUndoReason(e.target.value)} aria-label="Reason for reversing" /><button className="btn sm" disabled={undoReason.trim().length < 5 || reverse.isPending}>Reverse</button></form>
                ) : <button className="btn sm ghost" onClick={() => setUndoing(m.id)}>Reverse</button>)}</td></tr>
            ))}</tbody>
          </table></div>
        </section>
      )}
    </>
  );
}

function History() {
  const q = useQuery({ queryKey: ["resolution-history"], queryFn: () => api.get("/api/data/resolution-history") });
  if (q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  if (!q.data) return <Loading />;
  if (!q.data.decisions.length) return <Empty title="No decisions yet">Confirmed, rejected and undone matches are listed here with the person who decided.</Empty>;
  return (
    <div className="tablewrap"><table className="t compact">
      <thead><tr><th>When</th><th>Name as reported</th><th>Decision</th><th>Before</th><th>After</th><th>By</th><th>Note</th></tr></thead>
      <tbody>{q.data.decisions.map((r: any) => (
        <tr key={r.id}><td className="num small">{stamp(r.decided_at)}</td><td className="mono small">{r.raw_name}</td><td><span className="pill">{r.action}</span>{r.undone && <span className="sub">later undone</span>}</td><td>{r.before_name || <span className="muted">not linked</span>}</td><td>{r.after_name || <span className="muted">not linked</span>}</td><td>{r.decided_by}</td><td className="small ink2">{r.note}</td></tr>
      ))}</tbody>
    </table></div>
  );
}

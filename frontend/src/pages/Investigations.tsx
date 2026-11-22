import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api, download } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Kind, Loading, PanelHead } from "../components/ui";

const PURPOSES: Record<string, string> = { monitoring: "Portfolio monitoring", due_diligence: "Due diligence", counterparty: "Counterparty assessment", portfolio_review: "Portfolio review" };

export function Investigations() {
  const { id } = useParams();
  return id ? <InvestigationDetail id={Number(id)} /> : <InvestigationList />;
}

function InvestigationList() {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { can } = useAuth();
  const [sp] = useSearchParams();
  const subject = sp.get("subject");
  const list = useQuery({ queryKey: ["investigations"], queryFn: () => api.get("/api/investigations") });
  const [q, setQ] = useState("");
  const [purpose, setPurpose] = useState("monitoring");
  const search = useQuery({ queryKey: ["search", q], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(q)}`), enabled: q.trim().length >= 2 });
  const create = useMutation({
    mutationFn: (gid: number) => api.post("/api/investigations", { subject_type: "group", subject_id: String(gid), purpose }),
    onSuccess: (r: any) => { qc.invalidateQueries({ queryKey: ["investigations"] }); qc.invalidateQueries({ queryKey: ["feed"] }); nav(`/investigations/${r.id}`); },
  });
  const existing = useMemo(() => (list.data?.investigations || []).find((i: any) => i.subject_type === "group" && i.subject_id === subject && i.status !== "closed"), [list.data, subject]);
  useEffect(() => { if (existing) nav(`/investigations/${existing.id}`, { replace: true }); }, [existing, nav]);
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Investigations and due diligence</div>
          <h1 className="page-title">From a signal <em>to a documented conclusion</em></h1>
          <p className="lede">An investigation assembles what is known about a company, its connections and its discrepancies: findings with their source records, open questions, follow-up tasks and an exportable report. It can be escalated to a decision case. This is analytical work, not a regulated AML or financial-crime process.</p>
        </div>
      </div>
      <div className="ws">
        <section className="panel">
          <PanelHead label="01" title="Investigations" />
          {list.isError ? <ErrorBox error={list.error} /> : !list.data ? <Loading /> : list.data.investigations.length === 0 ? (
            <Empty title="No investigations yet">Open one from the intelligence feed, from a dossier, or with the form on the right.</Empty>
          ) : (
            <div className="tablewrap"><table className="t">
              <thead><tr><th>Investigation</th><th>Purpose</th><th>Status</th><th className="r">Findings</th><th className="r">Open questions</th><th>Owner</th><th>Updated</th></tr></thead>
              <tbody>{list.data.investigations.map((i: any) => (
                <tr key={i.id} className="click" onClick={() => nav(`/investigations/${i.id}`)}>
                  <td><span className="name">#{i.id} {i.subject_label}</span><span className="sub">{i.title}</span></td><td>{PURPOSES[i.purpose] || i.purpose}</td>
                  <td><span className="pill">{i.status.replace("_", " ")}</span></td><td className="r num">{i.findings}</td><td className="r num">{i.open_questions}</td><td>{i.owner}</td><td className="num">{i.updated_at.slice(0, 10)}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </section>
        <aside className="siderail">
          <PanelHead label="New" title="Open an investigation" />
          {!can("write_case") ? <p className="panel-note">Your role is read-only.</p> : (
            <div className="formrow">
              <label className="field">Purpose<select className="select" value={purpose} onChange={(e) => setPurpose(e.target.value)}>{Object.entries(PURPOSES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
              <label className="field">Company<input className="input" placeholder="Search by name" value={q} onChange={(e) => setQ(e.target.value)} /></label>
              {subject && !existing && <button className="btn primary" onClick={() => create.mutate(Number(subject))} disabled={create.isPending}>Open for the selected company (#{subject})</button>}
              <ul className="mini">{(search.data?.results || []).slice(0, 8).map((r: any) => (
                <li key={r.group_id}><span>{r.name}<span className="sub">{r.sector_name}</span></span><button className="btn sm" onClick={() => create.mutate(r.group_id)} disabled={create.isPending}>Open</button></li>
              ))}</ul>
              {create.isError && <ErrorBox error={create.error} />}
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}

function InvestigationDetail({ id }: { id: number }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["investigation", id], queryFn: () => api.get(`/api/investigations/${id}`) });
  const d = q.data;
  const refresh = (r?: any) => { if (r && r.id) qc.setQueryData(["investigation", id], r); else qc.invalidateQueries({ queryKey: ["investigation", id] }); qc.invalidateQueries({ queryKey: ["investigations"] }); };
  const patchF = useMutation({ mutationFn: (b: { fid: number; status: string }) => api.patch(`/api/investigations/${id}/findings/${b.fid}`, { status: b.status }), onSuccess: refresh });
  const toggleT = useMutation({ mutationFn: (tid: number) => api.post(`/api/investigations/${id}/tasks/${tid}/toggle`), onSuccess: refresh });
  const status = useMutation({ mutationFn: (b: any) => api.patch(`/api/investigations/${id}`, b), onSuccess: refresh });
  const escalate = useMutation({ mutationFn: () => api.post(`/api/investigations/${id}/escalate`), onSuccess: (r: any) => { refresh(); nav(`/cases/${r.case_id}`); } });
  const [summary, setSummary] = useState<string | null>(null);
  const [conclusion, setConclusion] = useState<string | null>(null);
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  if (!d) return <div className="page"><Loading /></div>;
  const editable = d.status !== "closed" && can("write_case");
  const findings = d.findings.filter((f: any) => f.kind === "finding");
  const questions = d.findings.filter((f: any) => f.kind === "question");
  const notes = d.findings.filter((f: any) => f.kind === "note");
  const records = Array.from(new Map(findings.flatMap((f: any) => f.evidence).map((e: any) => [`${e.type}:${e.id}`, e])).values()) as any[];
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" /><Link to="/investigations">Investigations</Link> / #{d.id} · {d.purpose_label}</div>
          <h1 className="page-title">{d.subject_label} <em>· {d.status.replace("_", " ")}</em></h1>
          <p className="lede">Opened by {d.created_by} on {d.created_at.slice(0, 10)}. {findings.filter((f: any) => f.evidence.length).length} of {findings.length} findings cite source records.</p>
        </div>
        <div className="head-actions">
          {d.subject_type === "group" && <Link className="btn" to={`/obligor/${d.subject_id}`}>Dossier</Link>}
          <button className="btn" onClick={() => download(`/api/investigations/${id}/report?fmt=html`, `investigation-${id}.html`)}>Report (HTML)</button>
          <button className="btn" onClick={() => download(`/api/investigations/${id}/report?fmt=md`, `investigation-${id}.md`)}>Markdown</button>
          {d.case ? <Link className="btn primary" to={`/cases/${d.case.id}`}>Decision case #{d.case.id}</Link>
            : editable && d.subject_type === "group" && <button className="btn primary" disabled={escalate.isPending} onClick={() => escalate.mutate()}>Escalate to decision case</button>}
        </div>
      </div>
      {escalate.isError && <ErrorBox error={escalate.error} />}
      <div className="ws">
        <section className="panel">
          <PanelHead label="01" title={`Findings (${findings.length})`} />
          {findings.map((f: any, i: number) => (
            <div className="finding" key={f.id}>
              <div className="fid">F{i + 1}</div>
              <div><div className="ft">{f.title} <Kind k={f.claim_type} /></div>{f.body && <div className="fb">{f.body}</div>}
                <div className="ev">{f.evidence.map((e: any, k: number) => <span key={k} className="evref" title={e.label}>{e.type}{e.id != null ? ` ${String(e.id).slice(0, 18)}` : ""}{e.period ? ` · ${e.period}` : ""}</span>)}
                  {!f.evidence.length && <span className="muted" style={{ fontSize: 11 }}>no source record cited</span>}</div></div>
              <div className="row" style={{ gap: 4, alignItems: "flex-start" }}><span className="pill">{f.status}</span>
                {editable && f.status === "open" && <><button className="btn sm" onClick={() => patchF.mutate({ fid: f.id, status: "supported" })}>Supported</button><button className="btn sm ghost" onClick={() => patchF.mutate({ fid: f.id, status: "refuted" })}>Refuted</button></>}</div>
            </div>
          ))}
          {editable && <AddFinding id={id} records={records} onDone={refresh} />}
          <PanelHead label="02" title={`Open questions (${questions.filter((x: any) => x.status === "open").length} of ${questions.length})`} />
          {questions.map((f: any) => (
            <div className="finding" key={f.id}><div className="fid">Q</div><div><div className="ft">{f.title}</div>{f.body && <div className="fb">{f.body}</div>}</div>
              <div className="row" style={{ gap: 4 }}><span className="pill">{f.status}</span>{editable && f.status === "open" && <><button className="btn sm" onClick={() => patchF.mutate({ fid: f.id, status: "answered" })}>Answered</button><button className="btn sm ghost" onClick={() => patchF.mutate({ fid: f.id, status: "closed" })}>Close</button></>}</div></div>
          ))}
          {notes.length > 0 && <><PanelHead label="03" title="Notes" />{notes.map((f: any) => <div className="finding" key={f.id}><div className="fid">N</div><div><div className="ft">{f.title}</div><div className="fb">{f.body}</div></div><span /></div>)}</>}
        </section>
        <aside className="siderail">
          <PanelHead label="Summary" title="Synthesis and conclusion" />
          <label className="field">Summary<textarea className="input" rows={4} disabled={!editable} value={summary ?? d.summary} onChange={(e) => setSummary(e.target.value)} /></label>
          <label className="field" style={{ marginTop: 8 }}>Conclusion<textarea className="input" rows={3} disabled={!editable} value={conclusion ?? d.conclusion} onChange={(e) => setConclusion(e.target.value)} placeholder="Required to close; say why any open question remains unresolved." /></label>
          {editable && <div className="row" style={{ marginTop: 8 }}>
            <button className="btn sm" onClick={() => status.mutate({ summary: summary ?? d.summary, conclusion: conclusion ?? d.conclusion })}>Save</button>
            {d.status === "open" && <button className="btn sm" onClick={() => status.mutate({ status: "in_review", summary: summary ?? d.summary, conclusion: conclusion ?? d.conclusion })}>Send for review</button>}
            <button className="btn sm primary" onClick={() => status.mutate({ status: "closed", summary: summary ?? d.summary, conclusion: conclusion ?? d.conclusion })}>Close</button>
          </div>}
          {status.isError && <p className="panel-note" style={{ color: "var(--st-critical-ink)" }}>{(status.error as ApiError).message}</p>}
          {editable && <Assist id={id} onAccept={(text) => setSummary(text)} />}
          <PanelHead label="Tasks" title="Follow-up actions" />
          <ul className="tasks">{d.tasks.map((t: any) => (
            <li key={t.id} className={t.status === "done" ? "done" : ""}><input type="checkbox" checked={t.status === "done"} disabled={!editable} onChange={() => toggleT.mutate(t.id)} aria-label={t.title} />
              <span>{t.title}</span><span className="muted num" style={{ marginLeft: "auto" }}>{t.assignee}{t.due ? ` · ${t.due}` : ""}</span></li>
          ))}</ul>
          {editable && <AddTask id={id} onDone={refresh} />}
          <PanelHead label="Audit" title="Trail" />
          <ul className="mini">{d.audit.map((a: any, i: number) => <li key={i}><span>{a.action}<span className="sub">{a.actor}</span></span><span className="num muted">{a.ts.slice(0, 16).replace("T", " ")}</span></li>)}</ul>
        </aside>
      </div>
    </div>
  );
}

function AddFinding({ id, records, onDone }: { id: number; records: any[]; onDone: (r?: any) => void }) {
  const [kind, setKind] = useState("finding");
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [ct, setCt] = useState("inference");
  const [sel, setSel] = useState<string[]>([]);
  const m = useMutation({
    mutationFn: () => api.post(`/api/investigations/${id}/findings`, { kind, title, body, claim_type: ct, evidence: records.filter((r) => sel.includes(`${r.type}:${r.id}`)) }),
    onSuccess: (r) => { setTitle(""); setBody(""); setSel([]); onDone(r); },
  });
  return (
    <div className="formrow inset">
      <div className="row2">
        <label className="field">Add<select className="select" value={kind} onChange={(e) => setKind(e.target.value)}><option value="finding">Finding</option><option value="question">Open question</option><option value="note">Note</option></select></label>
        <label className="field">Type<select className="select" value={ct} onChange={(e) => setCt(e.target.value)}>{["observed", "calculated", "model", "inference", "hypothesis"].map((k) => <option key={k}>{k}</option>)}</select></label>
      </div>
      <input className="input" placeholder="Title" value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Title" />
      <textarea className="input" rows={2} placeholder="Details" value={body} onChange={(e) => setBody(e.target.value)} aria-label="Details" />
      {records.length > 0 && <div className="row" style={{ gap: 4 }}>{records.slice(0, 12).map((r) => { const k = `${r.type}:${r.id}`; return (
        <button key={k} className={`tag${sel.includes(k) ? " on" : ""}`} title={r.label} onClick={() => setSel((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]))}>{r.type} {String(r.id).slice(0, 12)}</button>); })}</div>}
      <div className="row"><button className="btn sm primary" disabled={title.length < 3 || m.isPending} onClick={() => m.mutate()}>Add</button>
        {m.isError && <span style={{ color: "var(--st-critical-ink)", fontSize: 12 }}>{(m.error as Error).message}</span>}
        <span className="muted" style={{ fontSize: 11 }}>Observed, calculated and model findings must cite a source record.</span></div>
    </div>
  );
}

function AddTask({ id, onDone }: { id: number; onDone: (r?: any) => void }) {
  const [title, setTitle] = useState("");
  const [due, setDue] = useState("");
  const m = useMutation({ mutationFn: () => api.post(`/api/investigations/${id}/tasks`, { title, due: due || null }), onSuccess: (r) => { setTitle(""); setDue(""); onDone(r); } });
  return (
    <div className="row" style={{ marginTop: 8 }}>
      <input className="input" placeholder="New task" value={title} onChange={(e) => setTitle(e.target.value)} style={{ flex: 1 }} aria-label="New task" />
      <input className="input" type="date" value={due} onChange={(e) => setDue(e.target.value)} aria-label="Due date" />
      <button className="btn sm" disabled={title.length < 3} onClick={() => m.mutate()}>Add</button>
    </div>
  );
}

function Assist({ id, onAccept }: { id: number; onAccept: (text: string) => void }) {
  const qc = useQueryClient();
  const m = useMutation({ mutationFn: () => api.post(`/api/investigations/${id}/assist`) });
  const addQ = useMutation({
    mutationFn: async (qs: string[]) => { for (const t of qs) await api.post(`/api/investigations/${id}/findings`, { kind: "question", title: t.slice(0, 240), claim_type: "inference", body: "Suggested by the assistant; accepted by an analyst." }); },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["investigation", id] }),
  });
  const r = m.data;
  return (
    <div style={{ marginTop: 14 }}>
      <PanelHead label="Assist" title="Synthesis suggestion" tools={<button className="btn sm" onClick={() => m.mutate()} disabled={m.isPending}>{m.isPending ? "Working…" : "Suggest"}</button>} />
      {m.isError && <ErrorBox error={m.error} />}
      {r && (
        <div className="assist">
          <div className="gen">{r.generated_by.kind === "deterministic" ? "Deterministic synthesis (no AI model)" : `Local model ${r.generated_by.model}${r.generated_by.seconds ? ` · ${r.generated_by.seconds}s` : ""}`}{r.blocking ? " · contains unsupported figures" : ""}</div>
          {r.warning && <p className="panel-note">{r.warning}</p>}
          <ul style={{ margin: "8px 0", paddingLeft: 16 }}>{r.summary.map((c: any, i: number) => (
            <li key={i}><Kind k={c.type} /> {c.text} <span className="muted num">[{c.evidence.join(", ")}]</span> <span className={`check ${c.verification === "verified" ? "ok" : c.verification === "warning" ? "" : "bad"}`}>{c.verification}</span></li>
          ))}</ul>
          {r.questions.length > 0 && <><b style={{ fontSize: 12 }}>Suggested questions</b><ul style={{ margin: "4px 0 8px", paddingLeft: 16 }}>{r.questions.map((q: string, i: number) => <li key={i}>{q}</li>)}</ul></>}
          <div className="row">
            <button className="btn sm" disabled={r.blocking} title={r.blocking ? "Resolve unsupported figures first" : ""} onClick={() => onAccept(r.summary.map((c: any) => c.text).join(" "))}>Use as summary draft</button>
            {r.questions.length > 0 && <button className="btn sm" onClick={() => addQ.mutate(r.questions)} disabled={addQ.isPending}>Add questions</button>}
          </div>
          <p className="panel-note">{r.note}</p>
        </div>
      )}
    </div>
  );
}

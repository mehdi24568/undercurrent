import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, download } from "../api";
import { useAuth } from "../auth";
import { evidenceLink } from "../components/SignalAnswers";
import { Empty, ErrorBox, Kind, Loading, PanelHead } from "../components/ui";
import { stamp } from "../lib/format";

const PURPOSES: Record<string, string> = { monitoring: "Portfolio monitoring", due_diligence: "Due diligence", counterparty: "Counterparty assessment", portfolio_review: "Portfolio review" };

const RATING_SEV: Record<string, string> = { low: "good", moderate: "watch", elevated: "high", severe: "critical" };
const RATING_LABEL: Record<string, string> = { low: "Low", moderate: "Moderate", elevated: "Elevated", severe: "Severe" };
const Rating = ({ r }: { r: string | null }) => (r ? <span className={`sev ${RATING_SEV[r]}`}><i aria-hidden="true" />{RATING_LABEL[r]}</span> : <span className="muted">not rated</span>);
/** One word for where an investigation stands. The review status is more specific than the status, so it wins. */
export const stage = (i: any): string => (i.review_status === "submitted" ? "with reviewer" : i.review_status === "approved" ? "approved" : i.review_status === "returned" ? "returned" : i.status === "closed" ? "closed" : i.status === "in_review" ? "escalated" : "open");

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
  const chosen = useQuery({ queryKey: ["identity", Number(subject)], queryFn: () => api.get(`/api/groups/${subject}/identity`), enabled: !!subject });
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
          <p className="lede">An investigation collects what is known about a company: findings with their source records, open questions, tasks, a risk rating and a conclusion. It closes only when a second person who did not work on it approves it. This is analytical work, not a regulated AML or financial-crime process.</p>
        </div>
      </div>
      <div className="ws">
        <section className="panel">
          <PanelHead label="01" title="Investigations" />
          {list.isError ? <ErrorBox error={list.error} /> : !list.data ? <Loading /> : list.data.investigations.length === 0 ? (
            <Empty title="No investigations yet">Open one from the intelligence feed, from a dossier, or with the form on the right.</Empty>
          ) : (
            <div className="tablewrap"><table className="t">
              <thead><tr><th>Investigation</th><th>Purpose</th><th>Stage</th><th>Risk rating</th><th className="r">Findings</th><th className="r">Open questions</th><th>Analyst</th><th>Reviewer</th><th>Updated</th></tr></thead>
              <tbody>{list.data.investigations.map((i: any) => (
                <tr key={i.id} className="click" onClick={() => nav(`/investigations/${i.id}`)}>
                  <td><span className="name">#{i.id} {i.subject_label}</span><span className="sub">{i.title}</span></td><td>{PURPOSES[i.purpose] || i.purpose}</td>
                  <td><span className={`pill${stage(i) === "with reviewer" ? " new" : stage(i) === "returned" ? " warn" : stage(i) === "approved" ? " done" : ""}`}>{stage(i)}</span></td><td><Rating r={i.risk_rating} /></td><td className="r num">{i.findings}</td><td className="r num">{i.open_questions}</td><td>{i.owner}</td><td>{i.reviewer || <span className="muted">—</span>}</td><td className="num">{i.updated_at.slice(0, 10)}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </section>
        <aside className="siderail">
          <PanelHead label="New" title="Open an investigation" />
          {!can("investigate") ? <p className="panel-note">Your role is read-only.</p> : (
            <div className="formrow">
              <label className="field">Purpose<select className="select" value={purpose} onChange={(e) => setPurpose(e.target.value)}>{Object.entries(PURPOSES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
              <label className="field">Company<input className="input" placeholder="Search by name" value={q} onChange={(e) => setQ(e.target.value)} /></label>
              {subject && !existing && <button className="btn primary" onClick={() => create.mutate(Number(subject))} disabled={create.isPending}>Open for {chosen.data?.name || "the selected company"}</button>}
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
  const { can, user } = useAuth();
  const q = useQuery({ queryKey: ["investigation", id], queryFn: () => api.get(`/api/investigations/${id}`) });
  const d = q.data;
  const refresh = (r?: any) => { if (r && r.id) qc.setQueryData(["investigation", id], r); else qc.invalidateQueries({ queryKey: ["investigation", id] }); qc.invalidateQueries({ queryKey: ["investigations"] }); };
  const patchF = useMutation({ mutationFn: (b: { fid: number; status: string }) => api.patch(`/api/investigations/${id}/findings/${b.fid}`, { status: b.status }), onSuccess: refresh });
  const toggleT = useMutation({ mutationFn: (tid: number) => api.post(`/api/investigations/${id}/tasks/${tid}/toggle`), onSuccess: refresh });
  const save = useMutation({ mutationFn: (b: any) => api.patch(`/api/investigations/${id}`, b), onSuccess: (r) => { refresh(r); setDraft({}); } });
  const submit = useMutation({
    mutationFn: async (b: any) => { if (Object.keys(b).length) await api.patch(`/api/investigations/${id}`, b); return api.post(`/api/investigations/${id}/submit`); },
    onSuccess: (r) => { refresh(r); setDraft({}); }, onError: () => refresh(),
  });
  const reopen = useMutation({ mutationFn: () => api.post(`/api/investigations/${id}/reopen`), onSuccess: refresh });
  const escalate = useMutation({ mutationFn: () => api.post(`/api/investigations/${id}/escalate`), onSuccess: (r: any) => { refresh(); nav(`/cases/${r.case_id}`); } });
  const [draft, setDraft] = useState<Record<string, string>>({});
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  if (!d) return <div className="page"><Loading /></div>;
  const locked = d.review_status === "submitted";
  const editable = d.status !== "closed" && !locked && can("investigate");
  const val = (k: string) => draft[k] ?? d[k] ?? "";
  const set = (k: string, v: string) => setDraft((s) => ({ ...s, [k]: v }));
  const dirty = Object.keys(draft).some((k) => draft[k] !== (d[k] ?? ""));
  const findings = d.findings.filter((f: any) => f.kind === "finding");
  const questions = d.findings.filter((f: any) => f.kind === "question");
  const notes = d.findings.filter((f: any) => f.kind === "note");
  const records = Array.from(new Map(findings.flatMap((f: any) => f.evidence).map((e: any) => [`${e.type}:${e.id}`, e])).values()) as any[];
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" /><Link to="/investigations">Investigations</Link> / #{d.id} · {d.purpose_label}</div>
          <h1 className="page-title">{d.subject_label} <em>· {stage(d)}</em></h1>
          <p className="lede">Assigned to {d.owner}, opened {stamp(d.created_at, false)}. {findings.filter((f: any) => f.evidence.length).length} of {findings.length} findings cite source records.</p>
          <div className="stepper mt8" aria-label="Progress">
            {([["Investigate", d.status !== "closed" && !locked, locked || d.status === "closed"], ["Independent review", locked, d.status === "closed"], ["Closed", d.status === "closed", false]] as [string, boolean, boolean][]).map(([l, now, done]) =>
              <span key={l} className={now ? "now" : done ? "done" : ""} aria-current={now ? "step" : undefined}>{l}</span>)}
          </div>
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
      {d.review_status === "returned" && <div className="callout" style={{ marginBottom: 16 }}><b>Returned by {d.reviewer}.</b> {d.review_comment}</div>}
      {d.review_status === "approved" && <div className="callout info between" style={{ marginBottom: 16 }}><span><b>Approved by {d.reviewer}</b> on {stamp(d.reviewed_at)}.{d.review_comment ? ` ${d.review_comment}` : ""}</span>{can("investigate") && <button className="btn sm" onClick={() => reopen.mutate()} disabled={reopen.isPending}>Reopen</button>}</div>}
      {locked && <ReviewBox d={d} me={user?.username || ""} mayApprove={can("approve_case")} onDone={refresh} />}
      <div className="ws">
        <section className="panel">
          <PanelHead label="01" title={`Findings (${findings.length})`} />
          {findings.map((f: any, i: number) => (
            <div className="finding" key={f.id}>
              <div className="fid">F{i + 1}</div>
              <div><div className="ft">{f.title} <Kind k={f.claim_type} /></div>{f.body && <div className="fb">{f.body}</div>}<Origin f={f} />
                <div className="ev">{f.evidence.map((e: any, k: number) => {
                  const text = `${String(e.type).replace(/_/g, " ")}${e.id != null ? ` ${String(e.id).slice(0, 18)}` : ""}${e.period ? ` · ${e.period}` : ""}`;
                  return d.subject_type === "group" ? <Link key={k} className="evref" title={e.label} to={evidenceLink(e, Number(d.subject_id))}>{text}</Link> : <span key={k} className="evref" title={e.label}>{text}</span>;
                })}
                  {!f.evidence.length && <span className="muted" style={{ fontSize: 11 }}>no source record cited</span>}</div></div>
              <div className="row" style={{ gap: 4, alignItems: "flex-start" }}><span className="pill">{f.status}</span>
                {editable && f.status === "open" && <><button className="btn sm" onClick={() => patchF.mutate({ fid: f.id, status: "supported" })}>Supported</button><button className="btn sm ghost" onClick={() => patchF.mutate({ fid: f.id, status: "refuted" })}>Refuted</button></>}</div>
            </div>
          ))}
          {editable && <AddFinding id={id} records={records} onDone={refresh} />}
          <PanelHead label="02" title={`Open questions (${questions.filter((x: any) => x.status === "open").length} of ${questions.length})`} />
          {questions.map((f: any) => (
            <div className="finding" key={f.id}><div className="fid">Q</div><div><div className="ft">{f.title}</div>{f.body && <div className="fb">{f.body}</div>}<Origin f={f} /></div>
              <div className="row" style={{ gap: 4 }}><span className="pill">{f.status}</span>{editable && f.status === "open" && <><button className="btn sm" onClick={() => patchF.mutate({ fid: f.id, status: "answered" })}>Answered</button><button className="btn sm ghost" onClick={() => patchF.mutate({ fid: f.id, status: "closed" })}>Close</button></>}</div></div>
          ))}
          {notes.length > 0 && <><PanelHead label="03" title="Notes" />{notes.map((f: any) => <div className="finding" key={f.id}><div className="fid">N</div><div><div className="ft">{f.title}</div><div className="fb">{f.body}</div></div><span /></div>)}</>}
        </section>
        <aside className="siderail">
          <PanelHead label="Assessment" title="Risk rating and conclusion" />
          <div className="formrow">
            <fieldset className="ratings" disabled={!editable}><legend>Risk rating</legend>
              {Object.keys(d.ratings).map((r) => <label key={r} className={val("risk_rating") === r ? "on" : ""}><input type="radio" name="rating" value={r} checked={val("risk_rating") === r} onChange={() => set("risk_rating", r)} /><Rating r={r} /></label>)}
            </fieldset>
            <label className="field">Why this rating<textarea className="input" rows={3} disabled={!editable} value={val("risk_rationale")} onChange={(e) => set("risk_rationale", e.target.value)} placeholder="Name the findings that support it." /></label>
            <label className="field">Summary<textarea className="input" rows={4} disabled={!editable} value={val("summary")} onChange={(e) => set("summary", e.target.value)} /></label>
            <label className="field">Conclusion<textarea className="input" rows={3} disabled={!editable} value={val("conclusion")} onChange={(e) => set("conclusion", e.target.value)} placeholder="If a question stays unresolved, say why." /></label>
            <label className="field">Recommendations<textarea className="input" rows={3} disabled={!editable} value={val("recommendations")} onChange={(e) => set("recommendations", e.target.value)} placeholder="What should be investigated or decided next?" /></label>
          </div>
          {editable && <>
            <div className="row" style={{ marginTop: 8 }}>
              <button className="btn sm" disabled={!dirty || save.isPending} onClick={() => save.mutate(draft)}>{save.isPending ? "Saving…" : "Save"}</button>
              <button className="btn sm primary" disabled={submit.isPending} onClick={() => submit.mutate(dirty ? draft : {})}>{submit.isPending ? "Submitting…" : "Submit for review"}</button>
              {dirty && <span className="muted tiny">unsaved changes</span>}
            </div>
            {d.to_do.length > 0 && <div className="todo"><b>Before it can go to a reviewer</b><ul>{d.to_do.map((x: string) => <li key={x}>{x}</li>)}</ul></div>}
          </>}
          {(save.isError || submit.isError) && <p className="panel-note" role="alert" style={{ color: "var(--st-critical-ink)" }}>{((submit.error || save.error) as Error).message}</p>}
          {editable && <Assist id={id} onAccept={(text) => set("summary", text)} />}
          <PanelHead label="Tasks" title="Follow-up actions" />
          <ul className="tasks">{d.tasks.map((t: any) => (
            <li key={t.id} className={t.status === "done" ? "done" : ""}><input type="checkbox" checked={t.status === "done"} disabled={!editable} onChange={() => toggleT.mutate(t.id)} aria-label={t.title} />
              <span>{t.title}</span><span className="muted num" style={{ marginLeft: "auto" }}>{t.assignee}{t.due ? ` · ${t.due}` : ""}</span></li>
          ))}</ul>
          {editable && <AddTask id={id} onDone={refresh} />}
          <PanelHead label="Audit" title="Trail" />
          <ul className="mini">{[...d.audit].reverse().map((a: any, i: number) => <li key={i}><span>{a.action.replace(/^investigation\./, "").replace(/[._]/g, " ")}<span className="sub">{a.actor}{a.details?.content_sha256 ? ` · content ${a.details.content_sha256.slice(0, 10)}` : ""}</span></span><span className="num muted" title={`Audit entry ${a.hash}`}>{stamp(a.ts)}</span></li>)}</ul>
          <p className="panel-note">Each entry is chained to the one before it. The content fingerprint shows that the reviewer approved exactly what was submitted.</p>
        </aside>
      </div>
    </div>
  );
}

const Origin = ({ f }: { f: any }) => <div className="obs">{f.origin === "assistant" ? "Suggested by the assistant, accepted by " : f.origin === "signal" ? "From a signal, opened by " : f.origin === "gap" ? "Information gap, noted for " : "Written by "}{f.created_by}</div>;

function ReviewBox({ d, me, mayApprove, onDone }: { d: any; me: string; mayApprove: boolean; onDone: (r?: any) => void }) {
  const [comment, setComment] = useState("");
  const m = useMutation({ mutationFn: (decision: string) => api.post(`/api/investigations/${d.id}/review`, { decision, comment }), onSuccess: onDone });
  const worked = d.authors.includes(me);
  return (
    <section className="panel reviewbox">
      <PanelHead label="Review" title={`Submitted by ${d.submitted_by} on ${stamp(d.submitted_at)}`} />
      <p className="ink2" style={{ margin: "0 0 8px" }}>Rated <Rating r={d.risk_rating} />. The content is locked until the review is finished. People who worked on it ({d.authors.join(", ")}) cannot approve it.</p>
      {!mayApprove ? <p className="panel-note">A credit officer has to review this. Your role can read it.</p> : worked ? <p className="panel-note">You worked on this investigation, so someone else has to review it.</p> : (
        <>
          <label className="field">Review comment<textarea className="input" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} placeholder="Required when you return it." /></label>
          <div className="row mt8">
            <button className="btn primary" disabled={m.isPending} onClick={() => m.mutate("approve")}>Approve and close</button>
            <button className="btn" disabled={m.isPending || comment.trim().length < 5} onClick={() => m.mutate("return")}>Return for changes</button>
          </div>
        </>
      )}
      {m.isError && <p className="panel-note" role="alert" style={{ color: "var(--st-critical-ink)" }}>{(m.error as Error).message}</p>}
    </section>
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
    mutationFn: async (qs: string[]) => { for (const t of qs) await api.post(`/api/investigations/${id}/findings`, { kind: "question", title: t.slice(0, 240), claim_type: "inference", origin: "assistant" }); },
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

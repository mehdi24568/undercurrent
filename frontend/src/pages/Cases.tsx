import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { Fragment, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, download, type Claim, type Evidence, type MemoContent } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Kind, Loading, PanelHead, StatusPill } from "../components/ui";
import { money, pct, pdPct } from "../lib/format";

const STEPS = ["open", "drafted", "in_review", "approved"];
const CLAIM_TYPES = ["observed", "calculated", "model", "inference", "hypothesis", "recommendation", "missing"];

export function Cases() {
  const nav = useNavigate();
  const [status, setStatus] = useState("");
  const q = useQuery({ queryKey: ["cases", status], queryFn: () => api.get(`/api/cases${status ? `?status=${status}` : ""}`) });
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Watchlist cases</div>
          <h1 className="page-title">Cases, <em>from signal to signed decision</em></h1>
          <p className="lede">An analyst drafts an evidence-cited memo; a credit officer who did not write it approves or returns it. Every action is recorded in the hash-chained audit log.</p>
        </div>
      </div>
      <div className="filters">
        {["", "open", "drafted", "in_review", "returned", "approved"].map((s) => <button key={s} className={`tag ${status === s ? "on" : ""}`} onClick={() => setStatus(s)}>{s ? s.replace("_", " ") : "All"}</button>)}
      </div>
      {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <Loading /> : !q.data.cases.length ? (
        <Empty title="No cases yet">Open a case from the signal queue or an obligor dossier.</Empty>
      ) : (
        <table className="t">
          <thead><tr><th>#</th><th>Obligor / title</th><th>Status</th><th>Recommendation</th><th className="r">Verified claims</th><th>Owner</th><th>Reviewer</th><th>Updated</th></tr></thead>
          <tbody>{q.data.cases.map((c: any) => (
            <tr key={c.id} className="click" onClick={() => nav(`/cases/${c.id}`)}>
              <td className="num muted">{c.id}</td>
              <td><span className="name">{c.group_name}</span><span className="sub">{c.title}</span></td>
              <td><StatusPill status={c.status} /></td>
              <td className="small">{c.decision_label || c.recommendation_label || <span className="muted">—</span>}</td>
              <td className="r num">{c.verification_summary ? `${c.verification_summary.counts.verified}/${c.verification_summary.claims}` : "—"}</td>
              <td className="small">{c.created_by}</td><td className="small">{c.reviewer || "—"}</td>
              <td className="mono tiny">{c.updated_at.slice(0, 16).replace("T", " ")}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </div>
  );
}

export function CaseDetail() {
  const { id } = useParams();
  const cid = Number(id);
  const qc = useQueryClient();
  const { user, can } = useAuth();
  const q = useQuery({ queryKey: ["case", cid], queryFn: () => api.get(`/api/cases/${cid}`) });
  const meta = useQuery({ queryKey: ["meta"], queryFn: () => api.get("/api/meta") });
  const [hl, setHl] = useState<string | null>(null);
  const [edit, setEdit] = useState<MemoContent | null>(null);
  const [override, setOverride] = useState("");
  const [showOverride, setShowOverride] = useState(false);
  const [decision, setDecision] = useState<{ comment: string; action: string }>({ comment: "", action: "" });
  const [evFilter, setEvFilter] = useState("");
  const set = (r: any) => qc.setQueryData(["case", cid], r);
  const draft = useMutation({ mutationFn: (mode: string) => api.post(`/api/cases/${cid}/draft`, { mode }), onSuccess: set });
  const save = useMutation({ mutationFn: (content: MemoContent) => api.put(`/api/cases/${cid}/memo`, content), onSuccess: (r) => { set(r); setEdit(null); } });
  const submit = useMutation({ mutationFn: (oc?: string) => api.post(`/api/cases/${cid}/submit`, { override_comment: oc || null }), onSuccess: (r) => { set(r); setShowOverride(false); } });
  const decide = useMutation({ mutationFn: (d: { decision: string; comment: string; action?: string }) => api.post(`/api/cases/${cid}/decision`, d), onSuccess: set });
  const c = q.data;
  const evidence: Evidence[] = useMemo(() => c?.evidence || [], [c]);
  const evMap = useMemo(() => new Map(evidence.map((e) => [e.id, e])), [evidence]);
  const vres = useMemo(() => new Map((c?.memo?.verification?.results || []).map((r: any) => [r.claim, r])), [c]);
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  if (!c) return <div className="page"><Loading lines={8} /></div>;
  const memo: MemoContent | null = c.memo?.content || null;
  const ver = c.memo?.verification;
  const stepIdx = c.status === "returned" ? 1 : STEPS.indexOf(c.status);
  const authored = (c.audit || []).some((a: any) => a.actor === user?.username && ["memo.draft", "memo.edit", "case.submit"].includes(a.action));
  const canDraft = can("write_case") && ["open", "drafted", "returned"].includes(c.status);
  const canDecide = can("approve_case") && c.status === "in_review";
  const aiOn = meta.data?.ai?.mode === "llm";
  const cite = (eid: string) => {
    setHl(eid);
    document.getElementById(`ev-${eid}`)?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  };
  const mark = (key: string) => {
    const r: any = vres.get(key);
    if (!r) return <span className="vmark">·</span>;
    const cls = r.status === "verified" ? "verified" : r.status === "warning" ? "warning" : "bad";
    const sym = r.status === "verified" ? "✓" : r.status === "warning" ? "!" : "✗";
    const tip = r.status === "verified" ? `${r.numbers} figure(s) matched cited evidence` : r.status === "warning" ? `Figure(s) ${r.miscited.join(", ")} match evidence not cited` : r.status === "unsupported" ? `Unsupported figure(s): ${r.unsupported.join(", ")}` : r.status === "uncited" ? "Evidence-bound claim without citation" : `Invalid citation(s): ${r.invalid_citations?.join(", ")}`;
    return <span className={`vmark ${cls}`} title={tip} aria-label={tip}>{sym}</span>;
  };
  const claimRow = (cl: Claim, key: string) => {
    const r: any = vres.get(key);
    const flagged = r && !["verified"].includes(r.status);
    return (
      <div className={`claim ${flagged ? "flag" : ""}`} key={key}>
        <span><Kind k={cl.type} /></span>
        {mark(key)}
        <p>{cl.text}{" "}{cl.evidence.map((e) => <button key={e} className={`cite ${hl === e ? "on" : ""}`} onClick={() => cite(e)} title={evMap.get(e) ? `${evMap.get(e)!.label}: ${evMap.get(e)!.display}` : "missing evidence"}>{e}</button>)}</p>
      </div>
    );
  };
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><Link to="/cases" className="muted">Cases</Link> / #{c.id} · opened by {c.created_by}</div>
          <h1 className="page-title"><Link to={`/obligor/${c.group_id}`}>{c.group_name}</Link> <em>· watchlist review</em></h1>
          <div className="row">
            <div className="stepper">{STEPS.map((s, i) => <span key={s} className={i < stepIdx ? "done" : i === stepIdx ? "now" : ""}>{s === "in_review" ? "In review" : s}</span>)}{c.status === "returned" && <span className="now" style={{ background: "var(--st-high)", borderColor: "var(--st-high)" }}>Returned</span>}</div>
            <span className="small ink2">PD {pdPct(c.card.pd_12m)} · exposure {money(c.card.total_ead)}</span>
          </div>
        </div>
        <div className="head-actions">
          {c.memo && <>
            <button className="btn" onClick={() => download(`/api/cases/${cid}/export?fmt=html`, `case-${cid}.html`)}><Download size={14} />HTML</button>
            <button className="btn" onClick={() => download(`/api/cases/${cid}/export?fmt=md`, `case-${cid}.md`)}><Download size={14} />Markdown</button>
          </>}
        </div>
      </div>
      <div className="grid">
        <section className="panel c8">
          {!memo ? (
            <div className="stack">
              <PanelHead title="Memo" />
              <Empty title="No draft yet">Generate a draft from the evidence store. Without an AI provider the deterministic composer restates evidence only; with one, the model drafts and every figure is independently verified.</Empty>
              {canDraft && <div className="row"><button className="btn primary" onClick={() => draft.mutate("auto")} disabled={draft.isPending}>{draft.isPending ? "Drafting…" : aiOn ? `Draft with ${meta.data?.ai?.model}` : "Draft memo (deterministic)"}</button>
                {aiOn && <button className="btn" onClick={() => draft.mutate("deterministic")}>Deterministic draft</button>}</div>}
              {draft.isError && <ErrorBox error={draft.error} />}
            </div>
          ) : edit ? (
            <MemoEditor value={edit} onChange={setEdit} evidence={evidence} onCancel={() => setEdit(null)} onSave={() => save.mutate(edit)} saving={save.isPending} error={save.error} />
          ) : (
            <article className="memo">
              <div className="between" style={{ fontFamily: "var(--font-sans)" }}>
                <span className="eyebrow">Memo v{c.memo.version} · {c.memo.generator.startsWith("llm") ? `AI draft (${c.memo.generator.split(":").slice(2).join(":")})` : c.memo.generator.startsWith("edited") ? c.memo.generator : "deterministic draft (no LLM)"} · {c.memo.created_by}</span>
                {canDraft && <span className="row"><button className="btn sm" onClick={() => setEdit(JSON.parse(JSON.stringify({ ...memo, warnings: undefined })))}>Edit</button><button className="btn sm ghost" onClick={() => draft.mutate("auto")} disabled={draft.isPending}>Redraft</button></span>}
              </div>
              <div className="memo-headline" role="heading" aria-level={2}>{memo.headline}</div>
              {(memo.warnings || []).map((w) => <div key={w} className="callout mt8" style={{ fontFamily: "var(--font-sans)" }}>{w}</div>)}
              <div className="recommend">
                <div className="eyebrow">Recommendation (for approval) {mark("recommendation")}</div>
                <div className="act">{c.actions?.[memo.recommendation.action] || memo.recommendation.action}</div>
                <div className="small ink2">{memo.recommendation.text} {memo.recommendation.evidence.map((e) => <button key={e} className={`cite ${hl === e ? "on" : ""}`} onClick={() => cite(e)}>{e}</button>)}</div>
                {c.status === "approved" && <div className="mt8"><span className="sev good"><i />Approved by {c.reviewer}</span>: {c.decision_label}. {c.decision_comment}</div>}
                {c.status === "returned" && <div className="mt8"><span className="sev high"><i />Returned by {c.reviewer}</span>: {c.decision_comment}</div>}
              </div>
              {memo.sections.map((s, si) => (
                <Fragment key={s.key}><h2>{s.heading}</h2>{s.claims.map((cl, ci) => claimRow(cl, `s${si}.c${ci}`))}</Fragment>
              ))}
              {memo.missing_information.length > 0 && <><h2>Missing information</h2><ul style={{ fontSize: 14.5, margin: 0, paddingLeft: 18 }}>{memo.missing_information.map((m) => <li key={m}>{m}</li>)}</ul></>}
            </article>
          )}
        </section>
        <aside className="panel c4">
          <PanelHead title="Verification" />
          {ver ? (
            <div className="stack" style={{ gap: 8 }}>
              <div className="strip" style={{ marginBottom: 0 }}>
                <div className="fig"><div className="l">Claims verified</div><div className="v" style={{ fontSize: 20 }}>{ver.counts.verified}<small>/{ver.claims}</small></div></div>
                <div className="fig"><div className="l">Figures supported</div><div className="v" style={{ fontSize: 20 }}>{pct(ver.numeric_support_rate, 0)}</div><div className="s">{ver.numbers_supported}/{ver.numbers}</div></div>
              </div>
              <div className="small">{ver.blocking ? <span className="sev critical"><i />Blocking: unsupported or uncited claims must be fixed or justified before submission.</span> : <span className="sev good"><i />No blocking issues</span>}</div>
              <div className="tiny muted">✓ figures match cited evidence · ! figure matches evidence that is not cited · ✗ unsupported figure, missing or invalid citation</div>
            </div>
          ) : <p className="small muted">Appears after the first draft.</p>}
          <div className="stack mt16">
            {can("write_case") && ["drafted", "returned"].includes(c.status) && !edit && (
              showOverride || ver?.blocking ? (
                <div className="inset">
                  <div className="small"><b>Submit with justification</b> (required when blocking issues remain, ≥ 20 characters)</div>
                  <textarea className="input mt8" rows={3} value={override} onChange={(e) => setOverride(e.target.value)} placeholder="e.g. Recovery estimate provided by workout team in email of 14 Nov." />
                  <div className="row mt8"><button className="btn primary" onClick={() => submit.mutate(override)} disabled={submit.isPending || override.trim().length < 20}>Submit for approval</button>{!ver?.blocking && <button className="btn ghost" onClick={() => setShowOverride(false)}>Cancel</button>}</div>
                </div>
              ) : <button className="btn primary" onClick={() => submit.mutate(undefined)} disabled={submit.isPending}>Submit for credit-officer approval</button>
            )}
            {submit.isError && <ErrorBox error={submit.error} />}
            {c.status === "in_review" && !canDecide && <div className="callout info">Awaiting decision by a credit officer.</div>}
            {canDecide && (
              <div className="inset">
                <div className="eyebrow">Credit officer decision</div>
                {authored ? <div className="callout mt8">Four-eyes rule: you drafted, edited or submitted this memo, so another officer must decide.</div> : <>
                  <label className="field mt8">Action<select className="select" value={decision.action || c.recommendation} onChange={(e) => setDecision({ ...decision, action: e.target.value })}>{Object.entries(c.actions).map(([k, v]) => <option key={k} value={k}>{v as string}{k === c.recommendation ? " (recommended)" : ""}</option>)}</select></label>
                  <label className="field mt8">Comment<textarea className="input" rows={3} value={decision.comment} onChange={(e) => setDecision({ ...decision, comment: e.target.value })} /></label>
                  <div className="row mt8">
                    <button className="btn primary" onClick={() => decide.mutate({ decision: "approve", comment: decision.comment, action: decision.action || c.recommendation })} disabled={decide.isPending}>Approve</button>
                    <button className="btn" onClick={() => decide.mutate({ decision: "return", comment: decision.comment })} disabled={decide.isPending || decision.comment.trim().length < 5}>Return to analyst</button>
                  </div>
                </>}
                {decide.isError && <ErrorBox error={decide.error} />}
              </div>
            )}
          </div>
          <PanelHead title="Evidence" tools={<input className="input" style={{ height: 24, width: 120 }} placeholder="filter" value={evFilter} onChange={(e) => setEvFilter(e.target.value)} aria-label="Filter evidence" />} />
          {!evidence.length ? <p className="small muted">Snapshot captured when the memo is drafted.</p> : (
            <ul className="evlist" style={{ maxHeight: 520, overflowY: "auto" }}>
              {evidence.filter((e) => !evFilter || `${e.id} ${e.label} ${e.display}`.toLowerCase().includes(evFilter.toLowerCase())).map((e) => (
                <li key={e.id} id={`ev-${e.id}`} className={hl === e.id ? "on" : ""} onClick={() => setHl(e.id)}>
                  <span className="eid">{e.id}</span>
                  <span>{e.label}<span className="src"><Kind k={e.kind} /> {e.source?.document || e.source?.formula || e.source?.type}{e.period ? ` · ${e.period}` : ""}</span></span>
                  <span className="ev">{e.unit === "text" ? "" : e.display}</span>
                </li>
              ))}
            </ul>
          )}
          <PanelHead title="Audit trail" tools={<span className="muted tiny">hash-chained</span>} />
          <ul className="siglist">{(c.audit || []).map((a: any, i: number) => <li key={i} style={{ gridTemplateColumns: "110px 1fr" }}><span className="mono tiny muted">{a.ts.slice(5, 16).replace("T", " ")}</span><span className="small"><b>{a.actor}</b> {a.action.replace(".", " ")}<span className="mono tiny muted" style={{ display: "block" }}>{a.hash}</span></span></li>)}</ul>
          {c.versions?.length > 1 && <><PanelHead title="Versions" /><ul className="siglist">{c.versions.map((v: any) => <li key={v.version} style={{ gridTemplateColumns: "40px 1fr" }}><span className="mono">v{v.version}</span><span className="small">{v.generator.split(" (")[0]} · {v.created_by}{v.blocking ? " · blocking" : ""}</span></li>)}</ul></>}
        </aside>
      </div>
    </div>
  );
}

function MemoEditor({ value, onChange, evidence, onCancel, onSave, saving, error }: {
  value: MemoContent; onChange: (v: MemoContent) => void; evidence: Evidence[]; onCancel: () => void; onSave: () => void; saving: boolean; error: unknown;
}) {
  const ids = new Set(evidence.map((e) => e.id));
  const upd = (si: number, ci: number, patch: Partial<Claim>) => {
    const v = structuredClone(value);
    v.sections[si].claims[ci] = { ...v.sections[si].claims[ci], ...patch };
    onChange(v);
  };
  return (
    <div className="stack">
      <PanelHead title="Edit memo" tools={<span className="muted tiny">Figures are re-verified on save</span>} />
      <label className="field">Headline<input className="input" value={value.headline} onChange={(e) => onChange({ ...value, headline: e.target.value })} /></label>
      <label className="field">Recommendation text<textarea className="input" rows={2} value={value.recommendation.text} onChange={(e) => onChange({ ...value, recommendation: { ...value.recommendation, text: e.target.value } })} /></label>
      {value.sections.map((s, si) => (
        <div key={s.key}>
          <div className="eyebrow mt8">{s.heading}</div>
          {s.claims.map((cl, ci) => (
            <div key={ci} className="row mt8" style={{ alignItems: "flex-start", flexWrap: "nowrap" }}>
              <select className="select" value={cl.type} onChange={(e) => upd(si, ci, { type: e.target.value })} aria-label="Claim type">{CLAIM_TYPES.map((t) => <option key={t}>{t}</option>)}</select>
              <textarea className="input" rows={2} value={cl.text} onChange={(e) => upd(si, ci, { text: e.target.value })} aria-label="Claim text" />
              <input className="input" style={{ width: 120 }} value={cl.evidence.join(", ")} onChange={(e) => upd(si, ci, { evidence: e.target.value.split(/[\s,]+/).filter(Boolean) })} aria-label="Evidence IDs"
                title={cl.evidence.filter((x) => !ids.has(x)).length ? "Unknown evidence id" : "Evidence IDs"} />
              <button className="btn sm ghost" onClick={() => { const v = structuredClone(value); v.sections[si].claims.splice(ci, 1); onChange(v); }} aria-label="Remove claim">✕</button>
            </div>
          ))}
          <button className="btn sm ghost mt8" onClick={() => { const v = structuredClone(value); v.sections[si].claims.push({ text: "", type: "inference", evidence: [] }); onChange(v); }}>+ claim</button>
        </div>
      ))}
      <div className="row"><button className="btn primary" onClick={onSave} disabled={saving}>{saving ? "Saving…" : "Save new version"}</button><button className="btn ghost" onClick={onCancel}>Cancel</button></div>
      {error ? <ErrorBox error={error} /> : null}
    </div>
  );
}

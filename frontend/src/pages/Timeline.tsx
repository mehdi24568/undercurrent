import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { CompanySearch } from "../components/CompanySearch";
import { KIND_LABEL, KindKey, MissingList, SourceDrawer } from "../components/evidence";
import { useMeta } from "../components/Shell";
import { panels, seriesValue, TimelineChart, type Basis } from "../components/TimelineChart";
import { Empty, ErrorBox, Kind, Loading, PanelHead, Sev } from "../components/ui";
import { useEntity } from "../lib/entity";
import { isNum, pdPct, pct, periodLabel, stamp } from "../lib/format";
import type { EventKind, Timeline, TimelineEvent } from "../types";

const DEFAULT_ROWS = ["pd", "unlisted_debt", "mark_min"];
const FIRST = 10;
const d8 = (s: string | null | undefined) => stamp(s || null, false);

/** First and last reading of the measures that moved the wrong way. Comparison only: no figure is derived here. */
function moved(t: Timeline): { label: string; from: string; to: string }[] {
  const order = ["unlisted_debt", "mark_min", "ebitda", "leverage", "headroom", "interest_cover", "cash", "total_debt"];
  return order.map((k) => t.series.find((s) => s.key === k)).filter((s): s is NonNullable<typeof s> => !!s).flatMap((s) => {
    const p = s.points.filter((x) => isNum(x.value));
    if (p.length < 2) return [];
    const a = p[0].value as number, b = p[p.length - 1].value as number;
    const from = seriesValue(s, a), to = seriesValue(s, b);
    return (s.worse_when === "higher" ? b > a : b < a) && from !== to ? [{ label: s.label, from, to }] : [];
  }).slice(0, 3);
}

function Answers({ t, onSelect }: { t: Timeline; onSelect: (id: string) => void }) {
  const dt = t.detection, m = moved(t);
  const strong = (dt.crossings || []).filter((c) => c.level >= 0.1);
  return (
    <div className="answers4">
      <section><h2>Largest change</h2>{m.length ? <><p><b>{m[0].label}: <span className="num">{m[0].from} to {m[0].to}</span></b></p><p className="s">{m.slice(1).map((x) => `${x.label} ${x.from} to ${x.to}`).join(", ") || "No other measure ended worse than it began"}</p></> : <p>None of the measures ended this window worse than it began.</p>}</section>
      <section><h2>First evidence on record</h2>{dt.first_evidence ? <><p><button className="linkbtn" onClick={() => onSelect(dt.first_evidence!.id)}>{dt.first_evidence.title}</button></p><p className="s">Known {d8(dt.first_evidence.on)}</p></> : <p>No high or critical event is on record in this window.</p>}</section>
      <section><h2>What the model said</h2>{!dt.available ? <p>{dt.note}</p> : <><p><b>{dt.latest ? <span className="num">{pdPct(dt.latest.value)}</span> : "—"}{dt.starts && <> from <span className="num">{pdPct(dt.starts.value)}</span></>}</b> <Kind k="model" /></p><p className="s">{strong.length ? <>Above {strong.map((c, i) => <span key={c.period + c.level}>{i ? ", and " : ""}{i && c.level === strong[i - 1].level ? "again" : pct(c.level, 0)} on {d8(c.on)}{c.held ? "" : ", then below"}</span>)}</> : "Never above 10%"}, by the model of the time</p></>}</section>
      <section><h2>What came of it</h2>{dt.outcome ? <p><b>{dt.outcome.title}</b>, {d8(dt.outcome.on)}.</p> : <><p><b>No credit event on record</b></p><p className="s">The outcome is not known.</p></>}{t.prediction && <p className="s"><span className="num">{pdPct(t.prediction.value)}</span> for the 12 months to {d8(t.prediction.horizon_ends)}, an estimate</p>}</section>
    </div>
  );
}

function EventPanel({ e, gid, onSource }: { e: TimelineEvent; gid: number; onSource: (id: number) => void }) {
  const claim = { observed: "A record says so.", calculated: "Arithmetic on records crossed a stated rule.", model: "An estimate. Nothing had happened yet." }[e.kind];
  return (
    <div className="evpanel" aria-live="polite">
      <div className="row" style={{ gap: 6 }}><Kind k={e.kind} />{e.severity && <Sev s={e.severity} />}{e.still_on && <span className="pill">still on</span>}{e.hindsight && <span className="pill warn">worked out later</span>}</div>
      <h3>{e.title}</h3>
      <p className="ink2">{e.detail}</p>
      <dl className="dates">
        <div><dt>Happened</dt><dd>{d8(e.happened_on)}{e.period ? <span className="sub">{periodLabel(e.period)}</span> : null}</dd></div>
        <div><dt>Reported</dt><dd>{e.reported_on ? d8(e.reported_on) : <span className="muted">not a report</span>}</dd></div>
        <div><dt>We knew</dt><dd>{d8(e.known_on)}</dd></div>
      </dl>
      <p className="small">{claim} {e.date_note && <span className="muted">{e.date_note}</span>}</p>
      {e.rule && <div className="formula">{e.rule}</div>}
      {e.based_on && <p className="small">Built on the {periodLabel(e.based_on)} accounts{e.based_on_received ? `, received ${d8(e.based_on_received)}` : ""}.</p>}
      <h4>Evidence</h4>
      {e.evidence.length ? <ul className="mini" style={{ margin: 0 }}>{e.evidence.map((v, i) => <li key={`${v.type}${v.id}${i}`}><span>{v.label}<span className="sub">{v.type.replace(/_/g, " ")}{v.period ? ` · ${periodLabel(v.period)}` : ""}</span></span>{v.source_document_id ? <button className="btn sm ghost" onClick={() => onSource(v.source_document_id!)}>Source</button> : null}</li>)}</ul> : <p className="panel-note">No separate record is attached.</p>}
      {e.limit && <p className="panel-note"><b>Take care.</b> {e.limit}</p>}
      <div className="row mt16">
        <Link className="btn sm" to={`/analysis/${gid}`}>Financials</Link>
        {e.fund_entity_id && <Link className="btn sm" to={`/fund/${e.fund_entity_id}`}>The fund</Link>}
        {(e.category === "filing" || e.code?.includes("SECURED") || e.code === "UNREPORTED_CLAIMS") && <Link className="btn sm" to={`/relationships?node=G${gid}&show=claim,holding`}>Who holds the claims</Link>}
        <Link className="btn sm" to={`/investigations?subject=${gid}`}>Investigate</Link>
      </div>
    </div>
  );
}

export function TimelinePage() {
  const { id } = useParams();
  const nav = useNavigate();
  const meta = useMeta();
  const { gid } = useEntity();
  const [sp, setSp] = useSearchParams();
  useEffect(() => { const g = gid ?? meta.data?.showcase_group_id; if (!id && g) nav(`/timeline/${g}`, { replace: true }); }, [id, gid, meta.data, nav]);
  const quarters = Math.min(24, Math.max(4, Number(sp.get("quarters")) || 12));
  const basis: Basis = sp.get("basis") === "known" ? "known" : "happened";
  const selected = sp.get("event");
  const only = sp.get("kind") as EventKind | null;
  const patch = (o: Record<string, string | null>) => { const n = new URLSearchParams(sp); for (const [k, v] of Object.entries(o)) { if (v) n.set(k, v); else n.delete(k); } setSp(n, { replace: true }); };
  const [rows, setRows] = useState(DEFAULT_ROWS);
  const [every, setEvery] = useState(false);
  const [src, setSrc] = useState<number | null>(null);
  const q = useQuery({ queryKey: ["timeline", id, quarters], queryFn: () => api.get<Timeline>(`/api/groups/${id}/timeline?quarters=${quarters}`), enabled: !!id });
  const t = q.data;
  const first = t?.detection.first_evidence?.id;
  const cur = t?.events.find((e) => e.id === (selected || first)) || t?.events[t.events.length - 1];
  const all = useMemo(() => (t ? panels(t) : []), [t]);
  const table = [...(t?.events || [])].filter((e) => !only || e.kind === only).sort((a, b) => (basis === "known" ? b.known_on.localeCompare(a.known_on) : b.happened_on.localeCompare(a.happened_on)));
  const pick = (e: string) => patch({ event: e });
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">What changed at {t?.name || "…"}</h1>
          {t && <p className="lede">Every event keeps two dates: when it happened, and when we could first know. As known on {d8(t.knowledge_date)}.</p>}
        </div>
        <div className="head-actions">
          <div className="seg" role="group" aria-label="Place events by"><button className={basis === "happened" ? "on" : ""} aria-pressed={basis === "happened"} onClick={() => patch({ basis: null })}>When it happened</button><button className={basis === "known" ? "on" : ""} aria-pressed={basis === "known"} onClick={() => patch({ basis: "known" })}>When we knew</button></div>
          <select className="select" value={quarters} onChange={(e) => patch({ quarters: e.target.value === "12" ? null : e.target.value })} aria-label="Window">{[8, 12, 16, 24].map((n) => <option key={n} value={n}>{n / 4} years</option>)}</select>
          <CompanySearch onPick={(h) => nav(`/timeline/${h.id}`)} />
        </div>
      </div>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !t ? <Loading lines={9} height={20} /> : (
        <>
          <Answers t={t} onSelect={pick} />
          <div className="tlgrid">
            <section aria-label="Timeline">
              <div className="between"><KindKey /><span className="muted tiny">{basis === "happened" ? "A tail runs to the day we could know it" : "A tail runs back to the day it happened"}</span></div>
              <TimelineChart t={t} basis={basis} selected={cur?.id || null} onSelect={pick} shown={rows} />
              <details className="more"><summary>Measures: {all.filter((p) => rows.includes(p.key)).length} of {all.length} shown</summary><div className="rowpick">{all.map((p) => <button key={p.key} className={`tag${rows.includes(p.key) ? " on" : ""}`} aria-pressed={rows.includes(p.key)} onClick={() => setRows(rows.includes(p.key) ? rows.filter((r) => r !== p.key) : [...rows, p.key])}>{p.label}</button>)}</div></details>
            </section>
            <aside className="sidepane">{cur ? <EventPanel e={cur} gid={t.group_id} onSource={setSrc} /> : <Empty title="No events in this window">Nothing crossed a rule and no record is on file. That is not proof that nothing happened.</Empty>}</aside>
          </div>
            <section className="mt40">
              <PanelHead title="Every event, in order" tools={<div className="seg" role="group" aria-label="Kind of event"><button className={only ? "" : "on"} aria-pressed={!only} onClick={() => patch({ kind: null })}>All {t.events.length}</button>{(["observed", "calculated", "model"] as EventKind[]).map((k) => <button key={k} className={only === k ? "on" : ""} aria-pressed={only === k} onClick={() => patch({ kind: k })}>{KIND_LABEL[k]} {t.counts[k]}</button>)}</div>} />
              <div className="tablewrap"><table className="t compact">
                <thead><tr><th>Happened</th><th>We knew</th><th>Kind</th><th>Event</th><th>Weight</th></tr></thead>
                <tbody>{(every ? table : table.slice(0, FIRST)).map((e) => <tr key={e.id} className={`click${cur?.id === e.id ? " sel" : ""}`} onClick={() => pick(e.id)}><td className="num nowrap"><time dateTime={e.happened_on}>{d8(e.happened_on)}</time></td><td className="num nowrap"><time dateTime={e.known_on}>{d8(e.known_on)}</time></td><td><Kind k={e.kind} /></td><td><button className="linkbtn name" onClick={(k) => { k.stopPropagation(); pick(e.id); }}>{e.title}</button></td><td>{e.severity ? <Sev s={e.severity} /> : "—"}</td></tr>)}</tbody>
              </table></div>
              {!table.length && <p className="panel-note">No event of this kind.</p>}
              {table.length > FIRST && <button className="more-btn" aria-expanded={every} onClick={() => setEvery((v) => !v)}>{every ? "Show fewer" : `All ${table.length} events`}</button>}
            </section>
            <details className="fold mt24"><summary>What this record cannot show</summary><div className="two">
              <MissingList items={t.gaps} title="Gaps in the record" />
              <section><h3 className="subhead" style={{ marginTop: 0 }}>Two readings of the same model</h3><p className="small ink2" style={{ marginTop: 0 }}>{t.detection.note}</p>{t.series.find((s) => s.key === "pd_now")?.note && <p className="small ink2"><b>Today's model, looking back.</b> {t.series.find((s) => s.key === "pd_now")!.note}</p>}<p className="panel-note">Only the model of the time can show when risk was detected. <Link to="/models">How good the models are</Link></p></section>
            </div></details>
        </>
      )}
      {src !== null && <SourceDrawer id={src} onClose={() => setSrc(null)} />}
    </div>
  );
}

import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { CompanySearch } from "../components/CompanySearch";
import { LimitTag, MissingList, Provenance } from "../components/evidence";
import { ExposureWaterfall, GroupLimits, type Pick } from "../components/ExposureWaterfall";
import { LedgerLine } from "../components/LedgerLine";
import { Empty, ErrorBox, Kind, LedgerStatus, Loading, PanelHead } from "../components/ui";
import { useEntity } from "../lib/entity";
import { money, num, pct, periodLabel } from "../lib/format";
import type { Attention, Waterfall, WaterfallComponent, WaterfallRecord, WaterfallStep } from "../types";

const ledgerHref = (c: WaterfallComponent) => { const p = new URLSearchParams(); for (const [k, v] of Object.entries(c.ledger)) p.set(k, String(v)); return `/exposure?${p}`; };

/** "Our direct positions suggest X. The connected exposure is Y." The figures are the server's. */
export function Headline({ w }: { w: Waterfall }) {
  const h = w.headline;
  const company = w.scope === "company";
  return (
    <div className="headline">
      <div><span className="l">{company ? "Direct positions" : "Direct view of the book"}</span><b className="num">{money(h.direct)}</b><span className="s">what we lend or hold in our own name</span></div>
      <div className="beyond"><span className="l">Beyond the direct view</span><b className="num">{h.beyond_direct > 0 ? "+" : ""}{money(h.beyond_direct)}</b><span className="s">{h.beyond_direct_share != null ? `${pct(h.beyond_direct_share, 0)} of the total${company && w.connected && w.connected.members > 1 ? ", through funds and connected companies" : ", through funds"}` : "nothing to add"}</span></div>
      <div><span className="l">{company ? "Connected exposure" : "Total exposure"}</span><b className="num">{money(h.total)}</b><span className="s">{h.multiple ? `${num(h.multiple, 2)} × the direct view` : company ? "no direct claims at all" : ""}</span></div>
      {company ? (
        <div><span className="l">Room to the limit</span><b className="num">{money(w.limits.headroom)}</b><span className="s"><LimitTag s={w.limits.status} /> {pct(h.total / w.limits.tier1)} of Tier 1</span></div>
      ) : w.groups && (
        <div><span className="l">Groups over the {pct(w.limits.threshold.pct, 0)} threshold</span><b className="num">{w.groups.above_threshold}</b><span className="s">{w.groups.hidden_by_direct_view} not visible in a direct view · {w.groups.breaches} over the limit</span></div>
      )}
    </div>
  );
}

function AttentionList({ a }: { a: Attention }) {
  if (!a.records) return <p className="panel-note">No record behind this figure needs a check.</p>;
  return (
    <table className="recon"><tbody>
      {a.reasons.map((r) => <tr key={r.type}><td><span className="sev watch"><i aria-hidden="true" /></span> {r.label}<span className="sub">{r.records} record{r.records === 1 ? "" : "s"}</span></td><td className="r">{money(r.amount)}</td></tr>)}
      {a.reasons.length > 1 && <tr className="total"><td>Records with at least one point<span className="sub">a record can have several, so the lines overlap</span></td><td className="r">{money(a.amount)}</td></tr>}
    </tbody></table>
  );
}

function Records({ w, c, onOpen }: { w: Waterfall; c: WaterfallComponent; onOpen: (id: string) => void }) {
  const ids = new Set(c.line_ids);
  const local = w.records.filter((r) => ids.has(r.line_id));
  const complete = local.length === c.line_ids.length;
  const filter = new URLSearchParams(Object.entries(c.ledger).map(([k, v]) => [k, String(v)]));
  const q = useQuery({ queryKey: ["component-records", w.period, w.group_id, c.key], enabled: !complete, queryFn: () => api.get(`/api/ledger?${filter}&limit=1000`) });
  if (!complete && q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  if (!complete && !q.data) return <Loading lines={4} />;
  const rows: Pick2[] = complete ? local : (q.data.rows as any[]).filter((r) => ids.has(r.line_id)).map((r) => ({ ...r, reasons: r.breaks.map((b: any) => b.label) }));
  return (
    <>
      <div className="tablewrap"><table className="t compact" aria-label="Records behind the amount">
        <thead><tr><th>Record</th><th>Name as reported</th><th className="r">Exposure</th><th>State</th></tr></thead>
        <tbody>{rows.slice(0, 8).map((r) => (
          <tr key={r.line_id} className="click" onClick={() => onOpen(r.line_id)}>
            <td><button className="linkbtn name" onClick={(e) => { e.stopPropagation(); onOpen(r.line_id); }}>{r.reference}</button><span className="sub">{r.product}{r.report_date ? ` · reported ${r.report_date}` : ""}</span></td>
            <td className="small">{r.raw_name}</td><td className="r num"><b>{money(r.ead)}</b></td><td><LedgerStatus s={r.status} />{r.reasons.length > 0 && <span className="sub">{r.reasons.join(" · ")}</span>}</td>
          </tr>
        ))}</tbody>
      </table></div>
      {rows.length > 8 && <p className="panel-note">The 8 largest of {rows.length} records. {Object.keys(c.ledger).length > 0 && <Link to={ledgerHref(c)}>Open them all in the ledger</Link>}</p>}
    </>
  );
}
type Pick2 = Omit<WaterfallRecord, "pathway_label"> & { pathway_label?: string };

function Behind({ w, step, comp, onPick, onOpen }: { w: Waterfall; step: WaterfallStep; comp?: WaterfallComponent; onPick: (p: Pick) => void; onOpen: (id: string) => void }) {
  const src = comp || step;
  return (
    <section className="panel" aria-live="polite">
      <PanelHead label="Behind" title={comp ? <>{comp.label} <span className="muted">in {step.label.toLowerCase()}</span></> : step.label} tools={comp && <button className="btn sm ghost" onClick={() => onPick({ step: step.key })}>Whole step</button>} />
      <p className="small ink2" style={{ margin: "0 0 10px" }}>{step.meaning}</p>
      {comp?.type === "fund" || comp?.type === "fund_units" ? (
        <div className="formula">{comp.our_facility != null && comp.par != null && comp.pool_par != null ? <>{money(comp.our_facility)} our facility × {money(comp.par)} position ÷ {money(comp.pool_par)} pool = <b>{money(comp.amount)}</b></> : step.method}<span className="sub">{comp.relation}{comp.share != null && w.scope === "company" ? `. The company is ${pct(comp.share)} of the fund's loan pool.` : ""}</span></div>
      ) : <div className="formula">{step.method}</div>}
      {comp?.links?.map((l) => <div key={`${l.supplier}-${l.customer}`} className="callout" style={{ marginBottom: 10 }}><Kind k="inference" /> {l.supplier_name} earns {pct(l.share, 0)} of its revenue from {l.customer_name}. The two are treated as one risk. The share is a data vendor's estimate.</div>)}
      {comp?.names && <p className="small">{comp.names.join(", ")}</p>}
      <div className="row" style={{ margin: "0 0 12px" }}>
        {comp?.fund_entity_id && <Link className="btn sm" to={`/fund/${comp.fund_entity_id}`}>Fund and its holdings</Link>}
        {comp?.group_id && comp.group_id !== w.group_id && <><Link className="btn sm" to={`/connected/${comp.group_id}`}>Its own exposure</Link><Link className="btn sm" to={`/obligor/${comp.group_id}`}>Dossier</Link></>}
        {comp && Object.keys(comp.ledger).length > 0 && <Link className="btn sm" to={ledgerHref(comp)}>Records in the ledger</Link>}
        {w.group_id && <Link className="btn sm" to={`/relationships?node=G${w.group_id}`}>See the relationships</Link>}
      </div>
      {comp ? <Records w={w} c={comp} onOpen={onOpen} /> : (
        <div className="tablewrap"><table className="t compact">
          <thead><tr><th>Component</th><th className="r">Amount</th><th className="r">Share</th><th className="r">Records</th></tr></thead>
          <tbody>{step.components.map((c) => <tr key={c.key} className="click" onClick={() => onPick({ step: step.key, component: c.key })}><td><button className="linkbtn name" onClick={(e) => { e.stopPropagation(); onPick({ step: step.key, component: c.key }); }}>{c.label}</button></td><td className="r num">{money(c.amount)}</td><td className="r num">{step.amount ? pct(c.amount / step.amount) : "—"}</td><td className="r num">{c.records}</td></tr>)}</tbody>
        </table></div>
      )}
      <h3 className="subhead">Points to check</h3>
      <AttentionList a={src.attention} />
    </section>
  );
}

export function Connected() {
  const { id } = useParams();
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const { gid } = useEntity();
  const [line, setLine] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["waterfall", id || "book"], queryFn: () => api.get<Waterfall>(`/api/exposure/waterfall${id ? `?group_id=${id}` : ""}`) });
  const w = q.data;
  const pick: Pick | null = sp.get("step") ? { step: sp.get("step")!, component: sp.get("part") || undefined } : null;
  const setPick = (p: Pick) => { const n = new URLSearchParams(sp); n.set("step", p.step); if (p.component) n.set("part", p.component); else n.delete("part"); setSp(n, { replace: true }); };
  const adding = w?.steps.filter((s) => s.components.length > 0) || [];
  // Start where the answer usually lies: the largest step that a direct view would miss.
  const start = [...adding].filter((s) => !["direct", "other"].includes(s.key)).sort((a, b) => b.amount - a.amount)[0] || adding[0];
  const step = adding.find((s) => s.key === pick?.step) || start;
  const comp = step?.components.find((c) => c.key === pick?.component);
  useEffect(() => setLine(null), [id]);
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Connected exposure{w ? ` · ${periodLabel(w.period)}` : ""}</div>
          <h1 className="page-title">{id ? <>What we are really exposed to <em>at {w?.name || "…"}</em></> : <>Where our exposure comes from, <em>and how much of it a direct view misses</em></>}</h1>
        </div>
        <div className="head-actions">
          <div className="seg" role="tablist" aria-label="Scope">
            <button role="tab" aria-selected={!id} className={id ? "" : "on"} onClick={() => nav("/connected")}>Whole book</button>
            <button role="tab" aria-selected={!!id} className={id ? "on" : ""} disabled={!id && gid === null} title={!id && gid === null ? "Choose a company first" : undefined} onClick={() => !id && gid !== null && nav(`/connected/${gid}`)}>One company</button>
          </div>
          <CompanySearch onPick={(h) => nav(`/connected/${h.id}`)} />
        </div>
      </div>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !w ? <Loading lines={9} height={20} /> : (
        <>
          <Headline w={w} />
          <section className="surface" aria-label="Exposure waterfall">
            {w.headline.total > 0 ? <ExposureWaterfall w={w} picked={{ step: step?.key || "", component: comp?.key }} onPick={setPick} /> : <Empty title="No exposure today">We have no counted claim on this company, direct or through a fund.</Empty>}
            <Provenance items={[
              ["Reporting period", periodLabel(w.period)], ["Data received to", w.knowledge_date], ["Basis", <Kind key="k" k="calculated" />],
              ["Counted once", <span key="c" className={`check ${w.check.ok ? "ok" : "bad"}`}>{w.check.ok ? `✓ ${w.check.unique_records.toLocaleString("en-US")} records, none twice` : `✗ ${w.check.counted_twice} counted twice`}</span>],
              ["Records less total", <span key="d" className="num">{money(Math.abs(w.check.difference), 1)}</span>], ["Tier 1 capital", <span key="t"><span className="num">{money(w.limits.tier1)}</span> <Kind k="assumption" /></span>],
            ]} />
          </section>
          {w.groups && (
            <section className="panel mt24">
              <PanelHead title="Connected groups against the limit" tools={<span className="muted small">{w.groups.connected} of {w.groups.total} groups join more than one company</span>} />
              <GroupLimits groups={w.groups.shown} limits={w.limits} onOpen={(g) => nav(`/connected/${g}`)} max={8} />
              <p className="panel-note">{w.groups.note}</p>
            </section>
          )}
          <div className="grid mt24">
            <div className="c7">{step ? <Behind w={w} step={step} comp={comp} onPick={setPick} onOpen={setLine} /> : <Empty title="Nothing to inspect" />}</div>
            <aside className="c5 stack" style={{ gap: 20 }}>
              <section className="panel">
                <PanelHead title="How it is worked out" />
                <dl className="method">{w.method.map((m) => <div key={m.title}><dt>{m.title}</dt><dd>{m.text}</dd></div>)}</dl>
                <p className="panel-note">{w.limits.note} Exposure is a calculation from records. It is not a confirmed legal liability of anyone.</p>
              </section>
              <MissingList items={w.missing} title="What the records cannot tell" />
              {w.excluded.length > 0 && <section className="missing"><h3>Left out so nothing counts twice</h3><dl>{w.excluded.map((e) => <div key={e.line_id}><dt><button className="linkbtn" onClick={() => setLine(e.line_id)}>{e.reference}</button>{e.name ? ` · ${e.name}` : ""} · {money(e.amount)}</dt><dd>{e.reason}</dd></div>)}</dl></section>}
            </aside>
          </div>
        </>
      )}
      {line && <LedgerLine id={line} onClose={() => setLine(null)} />}
    </div>
  );
}

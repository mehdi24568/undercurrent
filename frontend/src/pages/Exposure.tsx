import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, download } from "../api";
import { Waterfall, type WaterfallRow } from "../components/charts";
import { LedgerLine } from "../components/LedgerLine";
import { Empty, ErrorBox, Fig, LedgerStatus, Loading, PanelHead } from "../components/ui";
import { useMeta } from "../components/Shell";
import { money, num, pct, periodLabel, shiftPeriod } from "../lib/format";

const PAGE = 100;
const TABS = [["records", "Records"], ["systems", "Reconciliation by source"], ["measures", "Exposure measures"]];
const FILTERS = ["system", "pathway", "status", "currency", "break_type"] as const;
const FILTER_LABELS: Record<(typeof FILTERS)[number], string> = { system: "Any source system", pathway: "Any pathway", status: "Any status", currency: "Any currency", break_type: "Any issue" };
/** Everything that defines a view of the ledger. Paging and the open record are left out on purpose. */
const VIEW_KEYS = ["period", "group_id", "fund_id", ...FILTERS, "q", "sort", "dir"];
const MEASURE_LABELS: Record<string, string> = {
  gross: "Gross exposure", ead: "Exposure at default (EAD)", committed: "Committed", contingent: "Contingent", lookthrough: "Look-through", legal: "Legal (direct claims)", secured: "Secured",
  unsecured: "Unsecured", unvalued: "Cover unknown", guaranteed: "Guaranteed", net: "Net exposure", economic: "Economic exposure",
};
const SYSTEMS: Record<string, string> = {
  loan_system: "Loan system", treasury: "Treasury (bonds)", trade_finance: "Trade finance", derivatives: "Derivatives", digital_assets: "Digital-asset book", fund_report: "Fund look-through reports",
};

export function bridgeRows(t: any): WaterfallRow[] {
  return [
    { key: "src", label: "Source amounts", value: t.source_usd, total: true },
    ...t.adjustments.filter((a: any) => Math.abs(a.amount) > 1e-9).map((a: any) => ({ key: a.type, label: a.label, value: a.amount })),
    { key: "ead", label: "Exposure at default", value: t.ead, total: true },
    { key: "sec", label: "Collateral with a current valuation", value: -t.secured },
    { key: "gua", label: "Eligible guarantees", value: -t.guaranteed },
    { key: "net", label: "Net exposure", value: t.net, total: true },
  ];
}

export function Exposure() {
  const [sp, setSp] = useSearchParams();
  const tab = TABS.find(([k]) => k === sp.get("tab"))?.[0] ?? "records";
  const setTab = (t: string) => { const n = new URLSearchParams(sp); n.set("tab", t); n.delete("line"); setSp(n, { replace: true }); };
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">Every exposure, <em>traced to the record it came from</em></h1>
          <p className="lede">One line for each loan, bond, guarantee, derivative, fund position and token. A line starts with the amount in the source file, lists every adjustment, and ends with the exposure counted against a company. The lines add up to the book total.</p>
        </div>
      </div>
      <div className="tabs" role="tablist">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      {tab === "systems" ? <Systems /> : tab === "measures" ? <Measures /> : <Records />}
    </div>
  );
}

function Records() {
  const meta = useMeta();
  const [sp, setSp] = useSearchParams();
  const get = (k: string) => sp.get(k) || "";
  const [text, setText] = useState(get("q"));
  const page = Number(sp.get("page") || 0);
  const sort = get("sort") || "ead";
  const desc = sp.get("dir") !== "asc";
  const patch = (o: Record<string, string | null>) => { const n = new URLSearchParams(sp); for (const [k, v] of Object.entries(o)) { if (v) n.set(k, v); else n.delete(k); } if (!("page" in o) && !("line" in o)) n.delete("page"); setSp(n, { replace: true }); };
  const q0 = get("q");
  useEffect(() => setText(q0), [q0]);
  const params = new URLSearchParams();
  for (const k of ["period", "group_id", "fund_id", ...FILTERS, "q"]) if (get(k)) params.set(k, get(k));
  params.set("sort", sort); params.set("descending", String(desc));
  const base = params.toString();
  const q = useQuery({ queryKey: ["ledger", base, page], queryFn: () => api.get(`/api/ledger?${base}&limit=${PAGE}&offset=${page * PAGE}`), placeholderData: keepPreviousData });
  const d = q.data;
  const t = d?.totals;
  const [busy, setBusy] = useState<string | null>(null);
  const exportCsv = async () => { setBusy("Preparing…"); try { await download(`/api/ledger?${base}&fmt=csv`, `exposure-ledger-${d?.period || ""}.csv`); setBusy(null); } catch (e) { setBusy((e as Error).message); } };
  const sortBy = (k: string) => patch({ sort: k === "ead" ? null : k, dir: sort === k && desc ? "asc" : null });
  const th = (k: string, l: string, r = false) => (
    <th className={r ? "r" : ""} aria-sort={sort === k ? (desc ? "descending" : "ascending") : "none"}><button className="thbtn" onClick={() => sortBy(k)}>{l}{sort === k ? (desc ? " ↓" : " ↑") : ""}</button></th>
  );
  const group = get("group_id");
  const active = VIEW_KEYS.filter((k) => get(k)).length;
  const hidden = FILTERS.filter((k) => k !== "status" && get(k)).length;
  const pick = (f: (typeof FILTERS)[number]) => (
      <select key={f} className="select" value={get(f)} onChange={(e) => patch({ [f]: e.target.value || null })} aria-label={FILTER_LABELS[f]}>
        <option value="">{FILTER_LABELS[f]}</option>
        {(d?.facets?.[f] || []).map((o: any) => <option key={o.value} value={o.value}>{o.label} ({o.n})</option>)}
        {get(f) && !(d?.facets?.[f] || []).some((o: any) => o.value === get(f)) && <option value={get(f)}>{get(f)} (0)</option>}
      </select>
  );
  const asOf = meta.data?.as_of;
  if (q.isError && !d) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  return (
    <>
      <div className="filters" role="toolbar" aria-label="Filters">
        <form onSubmit={(e) => { e.preventDefault(); patch({ q: text.trim() || null }); }}><input className="input" style={{ width: 220 }} placeholder="Name, company or reference" value={text} onChange={(e) => setText(e.target.value)} onBlur={() => text.trim() !== q0 && patch({ q: text.trim() || null })} aria-label="Search records" /></form>
        <select className="select" value={get("period") || asOf || ""} onChange={(e) => patch({ period: e.target.value === asOf ? null : e.target.value })} aria-label="Reporting date">
          {asOf ? Array.from({ length: 12 }, (_, i) => shiftPeriod(asOf, -i)).map((p) => <option key={p} value={p}>{periodLabel(p)}</option>) : <option value="">…</option>}
        </select>
        {pick("status")}
        <details className="filterpop"><summary>More filters{hidden ? ` (${hidden})` : ""}</summary><div className="fgroup">{FILTERS.filter((f) => f !== "status").map(pick)}</div></details>
        {group && <button className="tag on" onClick={() => patch({ group_id: null })}>{d?.rows?.[0]?.group_name || `Company #${group}`} <X size={12} aria-label="Remove company filter" /></button>}
        {get("fund_id") && <button className="tag on" onClick={() => patch({ fund_id: null })}>{d?.fund || `Fund #${get("fund_id")}`} <X size={12} aria-label="Remove fund filter" /></button>}
        {active > 0 && <button className="btn sm ghost" onClick={() => setSp({}, { replace: true })}>Clear</button>}
        <span style={{ flex: 1 }} />
        <SavedViews current={Object.fromEntries(VIEW_KEYS.filter((k) => get(k)).map((k) => [k, get(k)]))} onOpen={(p) => setSp(p as Record<string, string>)} />
        <button className="btn sm" onClick={exportCsv} disabled={!d || busy === "Preparing…"}><Download size={13} />{busy === "Preparing…" ? busy : "Export CSV"}</button>
      </div>
      {busy && busy !== "Preparing…" && <ErrorBox error={new Error(busy)} />}
      {!d ? <Loading lines={10} /> : (
        <div className={q.isPlaceholderData ? "stale" : ""}>
          <div className="strip">
            <Fig label="Records" value={num(t.records, 0)} sub={active ? "in this view" : "whole book"} />
            <Fig label="Source amounts" value={money(t.source_usd)} sub="as reported, in USD" />
            <Fig label="Exposure at default" value={money(t.ead)} sub={<span className={`check ${Math.abs(t.difference) < 1e-6 ? "ok" : "bad"}`}>{Math.abs(t.difference) < 1e-6 ? "✓ source + adjustments" : `✗ off by ${money(t.difference)}`}</span>} />
            <Fig label="Net exposure" value={money(t.net)} sub={`${money(t.secured)} collateral · ${money(t.guaranteed)} guarantees`} />
            <Fig label="Need attention" value={num(t.needs_check, 0)} sub={t.needs_check === 0 ? "none in this view" : <button className="linkbtn" onClick={() => patch({ status: "break", break_type: null })}>show records with an issue</button>} alert={t.needs_check > 0} />
          </div>
          <div className="grid">
            <section className="panel c12">
              <PanelHead label="01" title="From source amounts to net exposure" tools={<span className="muted tiny">USD m · {periodLabel(d.period)}{active ? " · filtered" : ""}</span>} />
              <Waterfall rows={bridgeRows(t)} format={(v) => money(v)} title="Source amounts, adjustments, exposure at default, protection and net exposure" />
            </section>
            <section className="panel c12">
              <PanelHead label="02" title="Records" tools={<Pager page={page} total={t.records} onPage={(p) => patch({ page: p ? String(p) : null })} />} />
              {!d.rows.length ? <Empty title="No records match">Remove a filter to widen the view.</Empty> : (
                <div className="tablewrap"><table className="t">
                  <thead><tr>{th("reference", "Record")}{th("raw_name", "Name as reported → company")}<th>Pathway</th><th className="r">Original amount</th>{th("source_usd", "Source USD", true)}<th className="r">Adjustments</th>{th("ead", "EAD", true)}<th className="r">Net</th>{th("report_date", "Reported")}<th>Status</th></tr></thead>
                  <tbody>{d.rows.map((r: any) => (
                    <tr key={r.line_id} className="click" onClick={() => patch({ line: r.line_id })}>
                      <td><button className="linkbtn name" onClick={(e) => { e.stopPropagation(); patch({ line: r.line_id }); }}>{r.reference}</button><span className="sub">{r.system_label}</span></td>
                      <td style={{ minWidth: 220 }}>{r.raw_name || <span className="muted">no name</span>}<span className="sub">{r.group_name ? <>→ {r.group_name}{r.entity_name && r.entity_name !== r.group_name ? ` (${r.entity_name})` : ""}</> : <span className="sev watch"><i />not linked to a company</span>}</span></td>
                      <td className="small">{r.pathway_label}<span className="sub">{r.product}</span></td>
                      <td className="r num">{r.nominal_ccy != null ? num(r.nominal_ccy, 1) : "—"} <span className="muted">{r.currency}</span></td>
                      <td className="r num">{money(r.source_usd)}</td>
                      <td className="r num" title={r.adjustments.map((a: any) => `${a.label}: ${a.amount.toFixed(1)}m`).join("\n")}>{Math.abs(r.adjustment_total) > 1e-9 ? `${r.adjustment_total < 0 ? "−" : "+"}${money(Math.abs(r.adjustment_total))}` : <span className="muted">0</span>}</td>
                      <td className="r num"><b>{money(r.ead)}</b></td>
                      <td className="r num">{money(r.net)}</td>
                      <td className="num small nowrap">{r.report_date || "—"}</td>
                      <td><LedgerStatus s={r.status} label={r.status_label} />{r.breaks.length > 0 && <span className="sub">{r.breaks.map((b: any) => b.label).join(" · ")}</span>}{r.exclusion && <span className="sub">{r.exclusion}</span>}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              )}
              <div className="between mt8"><p className="panel-note">Click a record to see its source file, the name match, the owner chain, each adjustment and its protection.</p><Pager page={page} total={t.records} onPage={(p) => patch({ page: p ? String(p) : null })} /></div>
            </section>
          </div>
        </div>
      )}
      {sp.get("line") && <LedgerLine id={sp.get("line")!} period={get("period") || undefined} onClose={() => patch({ line: null })} />}
    </>
  );
}

function Pager({ page, total, onPage }: { page: number; total: number; onPage: (p: number) => void }) {
  if (total <= PAGE) return <span className="muted tiny">{total} records</span>;
  const last = Math.ceil(total / PAGE) - 1;
  return <span className="row" style={{ gap: 6 }}><span className="muted tiny">{page * PAGE + 1}–{Math.min(total, (page + 1) * PAGE)} of {num(total, 0)}</span><button className="btn sm" disabled={page <= 0} onClick={() => onPage(page - 1)} aria-label="Previous page">←</button><button className="btn sm" disabled={page >= last} onClick={() => onPage(page + 1)} aria-label="Next page">→</button></span>;
}

function SavedViews({ current, onOpen }: { current: Record<string, string>; onOpen: (p: Record<string, unknown>) => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["views", "exposure"], queryFn: () => api.get("/api/views?page=exposure") });
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const refresh = () => qc.invalidateQueries({ queryKey: ["views", "exposure"] });
  const save = useMutation({ mutationFn: () => api.post("/api/views", { page: "exposure", name, params: current }), onSuccess: () => { setNaming(false); setName(""); refresh(); } });
  const del = useMutation({ mutationFn: (id: number) => api.del(`/api/views/${id}`), onSuccess: refresh });
  const views = (q.data?.views || []) as any[];
  const same = views.find((v) => JSON.stringify(Object.entries(v.params).sort()) === JSON.stringify(Object.entries(current).sort()));
  if (naming) return (
    <form className="row" style={{ gap: 6 }} onSubmit={(e) => { e.preventDefault(); if (name.trim()) save.mutate(); }}>
      <input className="input" autoFocus placeholder="Name this view" value={name} maxLength={120} onChange={(e) => setName(e.target.value)} aria-label="View name" />
      <button className="btn sm primary" disabled={!name.trim() || save.isPending}>Save</button><button type="button" className="btn sm ghost" onClick={() => setNaming(false)}>Cancel</button>
      {save.isError && <span className="small" style={{ color: "var(--st-critical-ink)" }}>{(save.error as Error).message}</span>}
    </form>
  );
  return (
    <span className="row" style={{ gap: 6 }}>
      {views.length > 0 && <select className="select" value={same ? String(same.id) : ""} onChange={(e) => { const v = views.find((x) => String(x.id) === e.target.value); if (v) onOpen(v.params); }} aria-label="Saved views">
        <option value="">Saved views</option>{views.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}
      </select>}
      {same ? <button className="btn sm ghost" onClick={() => del.mutate(same.id)} disabled={del.isPending}>Delete view</button>
        : Object.keys(current).length > 0 && <button className="btn sm ghost" onClick={() => setNaming(true)}>Save view</button>}
    </span>
  );
}

function useRecon() {
  return useQuery({ queryKey: ["recon"], queryFn: () => api.get("/api/exposure/reconciliation") });
}
const Tie = ({ v }: { v: number }) => <span className={`check ${Math.abs(v) < 1e-6 ? "ok" : "bad"}`}>{Math.abs(v) < 1e-6 ? "✓ ties" : `✗ ${money(v)}`}</span>;

function Systems() {
  const q = useRecon();
  if (q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  const r = q.data;
  if (!r) return <Loading lines={8} />;
  const sum = (o: any) => Object.values(o as Record<string, number>).reduce((a, b) => a + b, 0);
  return (
    <div className="grid">
      <section className="panel c12">
        <PanelHead label="01" title="Each source system, from its own total to exposure at default" tools={<span className="muted tiny">USD m · {periodLabel(r.period)}</span>} />
        <div className="tablewrap"><table className="t">
          <thead><tr><th>Source system</th><th className="r">Records</th><th className="r">Source amounts</th><th className="r">Adjustments</th><th className="r">EAD</th><th className="r">Linked to companies</th><th className="r">Not linked</th><th className="r">Need attention</th><th className="r">Not counted</th><th>Check</th></tr></thead>
          <tbody>{r.bridge.systems.map((s: any) => (
            <tr key={s.system}><td className="name"><Link to={`/exposure?system=${s.system}`}>{SYSTEMS[s.system] || s.system}</Link></td><td className="r num">{num(s.records, 0)}</td><td className="r num">{money(s.source_usd)}</td><td className="r num">{money(sum(s.adjustments))}</td>
              <td className="r num">{money(s.ead)}</td><td className="r num">{money(s.ead_linked)}</td><td className="r num">{money(s.ead_unlinked)}</td><td className="r num">{s.breaks}</td><td className="r num">{s.excluded}</td><td><Tie v={s.difference} /></td></tr>
          ))}</tbody>
          <tfoot><tr><td>Book</td><td className="r num">{num(r.bridge.systems.reduce((a: number, s: any) => a + s.records, 0), 0)}</td><td className="r num">{money(r.bridge.source_usd)}</td><td className="r num">{money(r.bridge.adjustments.reduce((a: number, x: any) => a + x.amount, 0))}</td>
            <td className="r num">{money(r.bridge.ead)}</td><td className="r num">{money(r.bridge.systems.reduce((a: number, s: any) => a + s.ead_linked, 0))}</td><td className="r num">{money(r.bridge.systems.reduce((a: number, s: any) => a + s.ead_unlinked, 0))}</td><td className="r num">{r.bridge.systems.reduce((a: number, s: any) => a + s.breaks, 0)}</td><td className="r num">{r.bridge.systems.reduce((a: number, s: any) => a + s.excluded, 0)}</td><td><Tie v={r.bridge.difference} /></td></tr></tfoot>
        </table></div>
      </section>
      <section className="panel c5">
        <PanelHead label="02" title="How the book total is built" />
        <table className="recon"><tbody>
          <tr><td>Direct claims on companies</td><td className="r">{money(r.direct_ead)}</td></tr>
          <tr><td>Direct claims not linked to a company<span className="sub">sovereign and other issuers, or names waiting for review</span></td><td className="r">{money(r.other_direct_ead)}</td></tr>
          <tr><td>Look-through, linked to a company</td><td className="r">{money(r.lookthrough_on_obligors)}</td></tr>
          <tr><td>Look-through, name not linked</td><td className="r">{money(r.unallocated_ead)}</td></tr>
          <tr className="total"><td>Book total</td><td className="r">{money(r.book_total_ead)}</td></tr>
          <tr><td>Difference to the sum of all records</td><td className="r"><Tie v={r.bridge_difference} /></td></tr>
        </tbody></table>
        <p className="panel-note"><Link to="/data?tab=resolution"><b>Review the pending names</b></Link> to move their exposure to a company. The book total does not change when you do.</p>
      </section>
      <section className="panel c7">
        <PanelHead label="03" title="Funds we finance: our loan, split across the fund's borrowers" />
        <div className="tablewrap"><table className="t compact">
          <thead><tr><th>Fund</th><th className="r">Our EAD</th><th className="r">Loan pool</th><th className="r">Positions</th><th className="r">Linked</th><th className="r">Not linked</th><th>Check</th></tr></thead>
          <tbody>{r.funds.map((f: any) => (
            <tr key={f.fund_entity_id}><td className="name">{f.fund}</td><td className="r num">{money(f.bl_ead)}</td><td className="r num">{money(f.pool_par)}</td><td className="r num">{f.positions}</td>
              <td className="r num">{money(f.allocated_ead)}</td><td className="r num">{money(f.unallocated_ead)}{f.unresolved_positions ? <span className="sub">{f.unresolved_positions} name{f.unresolved_positions > 1 ? "s" : ""}</span> : null}</td><td><Tie v={f.check} /></td></tr>
          ))}</tbody>
        </table></div>
        <p className="panel-note">Each borrower receives our loan × its share of the pool at par. The loan to the fund is not counted a second time.</p>
      </section>
      <section className="panel c12">
        <PanelHead label="04" title="What keeps a claim from being counted twice" />
        <ul className="rules">
          <li><b>Fund loans</b>Our loan to a fund is divided among the fund's borrowers. The fund itself adds nothing on top.</li>
          <li><b>Fund interests</b>A holding in a fund is divided the same way, by the value of each loan.</li>
          <li><b>Mirrored tokens</b>A token that represents a bond already in the treasury book is listed, but not counted.</li>
          <li><b>Guarantees</b>A guarantee never adds to exposure. It lowers the net figure and moves economic exposure to the guarantor.</li>
          <li><b>Collateral</b>Collateral lowers net exposure only, and only with a valuation less than 12 months old.</li>
          <li><b>Connected groups</b>Group totals are a separate view for limits. They are never added to the book total.</li>
        </ul>
      </section>
    </div>
  );
}

function Measures() {
  const q = useRecon();
  const defs = useQuery({ queryKey: ["definitions"], queryFn: () => api.get("/api/definitions") });
  if (q.isError || defs.isError) return <ErrorBox error={q.error || defs.error} />;
  if (!q.data || !defs.data) return <Loading lines={8} />;
  const m = q.data.measures;
  const D = defs.data.exposure_measures as Record<string, string>;
  return (
    <section className="panel">
      <PanelHead title="One book, twelve ways to measure it" tools={<span className="muted tiny">USD m · {periodLabel(q.data.period)}</span>} />
      <p className="panel-note" style={{ marginTop: 0 }}>These figures answer different questions and overlap, so they are never added together. EAD is the main measure in this product.</p>
      <div className="tablewrap"><table className="t">
        <thead><tr><th>Measure</th><th className="r">Whole book</th><th className="r">Share of EAD</th><th>What it means</th></tr></thead>
        <tbody>{Object.keys(MEASURE_LABELS).filter((k) => k in m).map((k) => (
          <tr key={k}><td className="name" style={{ whiteSpace: "nowrap" }}>{MEASURE_LABELS[k]}</td><td className="r num">{money(m[k])}</td><td className="r num">{["gross", "committed", "contingent"].includes(k) ? "—" : pct(m[k] / m.ead, 0)}</td><td className="ink2">{D[k]}</td></tr>
        ))}</tbody>
      </table></div>
    </section>
  );
}

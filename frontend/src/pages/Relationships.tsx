import { useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { CompanySearch } from "../components/CompanySearch";
import { LimitTag, SourceDrawer } from "../components/evidence";
import { CLAIM_DASH, FAMILY_COLOR, GraphCanvas, kindName, NodeShape, sizeText } from "../components/GraphCanvas";
import { LedgerLine } from "../components/LedgerLine";
import { useMeta } from "../components/Shell";
import { ClaimClass, Empty, ErrorBox, Kind, Loading, Sev } from "../components/ui";
import { useEntity } from "../lib/entity";
import { isNum, money, mult, num, pct, pdPct, periodLabel, stamp } from "../lib/format";
import { emptyTree, FIRST, layout, MAX_NODES, NEXT, type PlacedNode, type TreeState } from "../lib/graphLayout";
import type { GraphBranch, GraphLink, GraphPayload, LinkRecord, NodeDetail } from "../types";

const EVIDENCE = [["all", "Any evidence"], ["known", "Leave out uncertain links"], ["recorded", "Records only, nothing inferred"]];
const RISK = [["all", "Any risk"], ["signals", "With a high or critical alert"], ["pd10", "PD of 10% or more"]];

function factText(f: LinkRecord["facts"][number]): string {
  const v = f.value;
  if (!isNum(v)) return v === null || v === "" ? "—" : String(v).replace(/_/g, " ");
  return f.unit === "usd_m" ? money(v) : f.unit === "pct100" ? `${num(v, v % 1 ? 1 : 0)}%` : f.unit === "share" ? pct(v, v < 0.1 ? 1 : 0) : f.unit === "price" ? `${num(v, 1)} of par` : f.unit === "multiple" ? mult(v) : num(v, 1);
}
/** The exposure record a relationship rests on, where there is one. */
function ledgerId(r: LinkRecord): string | null {
  const t = r.record?.type, i = r.record?.id;
  return t === "facility" ? `F${i}` : t === "holding" ? `H${i}` : null;
}
const VERIFIED: Record<string, string> = {
  registry: "Public registry", system_of_record: "Our own system", matched_auto: "Matched by name, automatically", matched_confirmed: "Match confirmed by a person", reported: "Reported by the other party",
  estimate: "Vendor estimate", derived: "Derived by a rule", unconfirmed: "Match not confirmed", contract: "Contract", observed: "Read from the ledger", unverified: "Not verified", verified: "Document read",
};

function Evidence({ link, branch, owner, classes }: { link: GraphLink; branch?: GraphBranch; owner: string; classes: GraphPayload["claim_classes"] }) {
  const [src, setSrc] = useState<number | null>(null);
  const [line, setLine] = useState<string | null>(null);
  const [all, setAll] = useState(false);
  const shown = all ? link.records : link.records.slice(0, 3);
  return (
    <section className="gp-sec" aria-label="Evidence for the relationship">
      <h3>Why they are linked</h3>
      <p className="small ink2">{branch?.meaning}</p>
      <div className="row" style={{ gap: 6, marginBottom: 6 }}><ClaimClass c={link.claim_class} title={classes[link.claim_class]?.text} />{sizeText(link) && <span className="num small">{sizeText(link)}</span>}{link.ended && <span className="pill">ended</span>}</div>
      <p className="tiny muted" style={{ margin: "0 0 8px" }}>{classes[link.claim_class]?.text}{link.best_class !== link.claim_class ? ` This is the weakest of its records; the strongest is “${classes[link.best_class]?.label.toLowerCase()}”.` : ""}</p>
      {shown.map((r) => {
        const led = ledgerId(r);
        return (
          <article key={r.id} className="evi">
            <header><b>{r.type_label}</b>{r.our_amount ? <span className="num">{money(r.our_amount)} ours</span> : null}</header>
            <div className="ends"><span>{r.source.label}</span><span aria-label="to">→</span><span>{r.target.label}</span></div>
            <dl>
              {r.facts.map((f) => <div key={f.label}><dt>{f.label}</dt><dd className={isNum(f.value) ? "num" : ""}>{factText(f)}</dd></div>)}
              <div><dt>Evidence</dt><dd>{VERIFIED[r.verification] || r.verification.replace(/_/g, " ")}</dd></div>
              <div><dt>Confidence</dt><dd>{r.confidence != null ? <><span className="num">{pct(r.confidence, 0)}</span><span className="sub">{r.confidence_basis}</span></> : <span className="muted">not scored: it is a record, not a match</span>}</dd></div>
              {(r.valid_from || r.valid_to) && <div><dt>Valid</dt><dd className="num">{periodLabel(r.valid_from)}{r.valid_to ? ` to ${periodLabel(r.valid_to)}` : " to today"}</dd></div>}
              {r.observed_at && <div><dt>Last seen</dt><dd className="num">{stamp(r.observed_at, false)}</dd></div>}
            </dl>
            <div className="row" style={{ gap: 6 }}>{led && !r.ended && r.our_amount ? <button className="btn sm" onClick={() => setLine(led)}>Exposure record</button> : null}{r.record?.source_document_id ? <button className="btn sm ghost" onClick={() => setSrc(r.record!.source_document_id!)}>Source file{r.record.ref ? ` · ${r.record.ref}` : ""}</button> : <span className="tiny muted">{r.record?.ref || "Held in our reference data"}</span>}</div>
          </article>
        );
      })}
      {link.records.length > 3 && <button className="tableview-toggle" onClick={() => setAll(!all)}>{all ? "Fewer records" : `All ${link.records.length} records`}</button>}
      {!link.records.length && <p className="panel-note">No record between {owner} and {link.node.label} is on file.</p>}
      {src !== null && <SourceDrawer id={src} onClose={() => setSrc(null)} />}
      {line && <LedgerLine id={line} onClose={() => setLine(null)} />}
    </section>
  );
}

function Panel({ p, owner, classes, onCentre, isRoot }: { p: PlacedNode; owner: string; classes: GraphPayload["claim_classes"]; onCentre: (id: string) => void; isRoot: boolean }) {
  const n = p.node;
  const q = useQuery({ queryKey: ["graph-detail", n.id], queryFn: () => api.get<NodeDetail>(`/api/graph/detail?node=${encodeURIComponent(n.id)}`), staleTime: 60_000 });
  const d = q.data;
  const x = n.exposure;
  const gid = n.kind === "company" ? n.group_id : null;
  return (
    <div className="gpanel-in">
      <header>
        <div className="eyebrow"><NodeShape kind={n.kind} size={10} />{kindName(n.kind)}{n.sub ? ` · ${n.sub}` : ""}</div>
        <h2>{n.label}</h2>
        <div className="row" style={{ gap: 6 }}>
          {!isRoot && <button className="btn sm primary" onClick={() => onCentre(n.id)}>Centre on it</button>}
          {gid && <><Link className="btn sm" to={`/connected/${gid}`}>Exposure</Link><Link className="btn sm" to={`/timeline/${gid}`}>Timeline</Link><Link className="btn sm" to={`/obligor/${gid}`}>Dossier</Link></>}
          {n.kind === "fund" && n.entity_id && <Link className="btn sm" to={`/fund/${n.entity_id}`}>Fund and holdings</Link>}
          {n.kind === "legal_entity" && n.group_id && <Link className="btn sm" to={`/entities?node=G${n.group_id}`}>Registry entry</Link>}
        </div>
      </header>
      {p.link && <Evidence link={p.link} branch={p.branch} owner={owner} classes={classes} />}
      {x && (
        <section className="gp-sec">
          <h3>{n.kind === "instrument" || n.kind === "fund" ? "Our position" : "Our exposure"}</h3>
          <table className="recon"><tbody>
            <tr><td>Direct</td><td className="r">{money(x.direct)}</td></tr>
            {n.kind === "company" && <tr><td>Indirect, through funds</td><td className="r">{money(x.through_funds)}</td></tr>}
            {n.kind === "company" && <tr className="total"><td>Total<span className="sub">{pct(x.pct_tier1)} of Tier 1{d?.concentration ? `, ${pct(d.concentration.share_of_book)} of the book` : ""}</span></td><td className="r">{money(x.total)}</td></tr>}
            {d?.connected && d.connected.members.length > 1 && <tr><td>With its connected group<span className="sub">{d.connected.members.map((m) => m.name).join(", ")}</span></td><td className="r">{money(d.connected.total)}</td></tr>}
          </tbody></table>
          {d?.connected && <div className="mt8"><LimitTag s={d.connected.status} /> <span className="small ink2">{pct(d.connected.pct_tier1)} of Tier 1{d.connected.hidden_by_direct_view ? ", not visible in a direct view" : ""}</span></div>}
          {x.note && <p className="panel-note">{x.note}</p>}
        </section>
      )}
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !d ? <Loading lines={5} /> : (
        <>
          {(n.pd != null || d.signals.length > 0) && (
            <section className="gp-sec">
              <h3>Risk</h3>
              {n.pd != null && <div className="small">12-month default probability <b className="num">{n.default ? "in default" : pdPct(n.pd)}</b> <Kind k="model" /></div>}
              <ul className="mini" style={{ margin: "4px 0 0" }}>{d.signals.slice(0, 3).map((s) => <li key={s.code}><span>{s.title}<span className="sub">{s.basis} · dated {stamp(s.observed_at, false)}</span></span><Sev s={s.severity} /></li>)}</ul>
              {d.signals.length > 3 && gid && <Link className="small ext" to={`/obligor/${gid}`}>All {d.signals.length} alerts</Link>}
              {d.reconciliation && (d.reconciliation.unreported > 0 || d.reconciliation.filings > 0) && <p className="panel-note">Outside records show {money(d.reconciliation.unreported)} of claims{d.reconciliation.filings ? ` and ${d.reconciliation.filings} filings` : ""} that its debt schedule does not list. <Link to={`/analysis/${gid}`}>Read the comparison</Link></p>}
            </section>
          )}
          <details className="more gp-more"><summary>Ownership, connected parties and work</summary>
          {d.tail && <section className="gp-sec"><h3>Under stress</h3>{d.tail.rank === null || d.tail.contribution === null || d.tail.share === null ? <p className="small" style={{ margin: 0 }}>Not in the simulation: we have no performing exposure to it.</p> : <p className="small" style={{ margin: 0 }}>No. {d.tail.rank} of {d.tail.companies} in the worst {pct(1 - d.tail.confidence, 0)} of simulated years: <b className="num">{money(d.tail.contribution)}</b> of loss, {pct(d.tail.share)} of the total. <Link to={`/scenarios?key=${d.tail.key}&focus=${gid}`}>{d.tail.scenario}</Link></p>}</section>}
          {d.owners.length > 0 && <section className="gp-sec"><h3>Ownership</h3><ul className="mini" style={{ margin: 0 }}>{d.owners.map((o) => <li key={o.id + o.role}><button className="linkbtn" onClick={() => onCentre(o.id)}>{o.label}<span className="sub">{o.role}{o.size ? ` · ${sizeText({ size: o.size as GraphLink["size"] })}` : ""}</span></button><ClaimClass c={o.claim_class} /></li>)}</ul></section>}
          {d.counterparties.length > 0 && <section className="gp-sec"><h3>Connected parties</h3><ul className="mini" style={{ margin: 0 }}>{d.counterparties.map((c) => <li key={c.branch}><span>{c.label}<span className="sub">{c.top.slice(0, 3).map((t) => t.label).join(", ")}{c.count > 3 ? ` and ${c.count - 3} more` : ""}</span></span><span className="num">{c.our_amount ? money(c.our_amount) : c.count}</span></li>)}</ul></section>}
          {gid && <section className="gp-sec"><h3>Investigations</h3>{d.investigations.length ? <ul className="mini" style={{ margin: 0 }}>{d.investigations.map((i) => <li key={i.id}><Link to={`/investigations/${i.id}`}>#{i.id} {i.title}</Link><span className="pill">{i.status}</span></li>)}</ul> : <p className="panel-note" style={{ margin: 0 }}>None. <Link to={`/investigations?subject=${gid}`}>Prepare one</Link></p>}</section>}
          </details>
        </>
      )}
    </div>
  );
}

function Key({ families, classes }: { families: string[]; classes: GraphPayload["claim_classes"] }) {
  return (
    <details className="gkey"><summary>How to read this</summary>
      <div><b>Line style: how well it is known</b>{["verified_legal", "third_party_attribution", "model_inference", "uncertain"].map((c) => <span key={c} title={classes[c]?.text}><svg width="34" height="8" aria-hidden="true"><line x1="1" x2="33" y1="4" y2="4" stroke="var(--ink-2)" strokeWidth="2" strokeDasharray={CLAIM_DASH[c]} /></svg>{classes[c]?.label}</span>)}</div>
      <div><b>Line colour: what kind of link</b>{[["Lending and fund holdings", "lending"], ["Ownership", "ownership"], ["Security and guarantees", "claim"], ["Trade", "trade"], ["Connected group, inferred", "connected"], ["Instruments", "instrument"]].filter(([, f]) => families.includes(f) || f !== "instrument").map(([l, f]) => <span key={f}><svg width="16" height="8" aria-hidden="true"><line x1="0" x2="16" y1="4" y2="4" stroke={FAMILY_COLOR[f]} strokeWidth="3" /></svg>{l}</span>)}</div>
      <div><b>Shape: what it is</b>{["company", "legal_entity", "fund", "manager", "instrument", "unresolved"].map((k) => <span key={k}><NodeShape kind={k} size={10} />{kindName(k)}</span>)}</div>
      <p>A thicker line carries more of our own money. A larger company shape means more total exposure. Drag to move, hold Ctrl and scroll to zoom.</p>
    </details>
  );
}

function AsTable({ nodes, onSelect }: { nodes: PlacedNode[]; onSelect: (p: PlacedNode) => void }) {
  const name = new Map(nodes.map((n) => [n.path, n.node.label]));
  return (
    <div className="tablewrap gtable"><table className="t compact" aria-label="Relationships shown">
      <thead><tr><th>From</th><th>Relationship</th><th>With</th><th>Size</th><th className="r">Our amount</th><th>Evidence</th><th className="r">Confidence</th></tr></thead>
      <tbody>{nodes.filter((n) => n.link).map((n) => <tr key={n.path} className="click" onClick={() => onSelect(n)}><td>{name.get(n.parentPath!)}</td><td className="small">{n.branch!.label}</td><td><button className="linkbtn name" onClick={(e) => { e.stopPropagation(); onSelect(n); }}>{n.node.label}</button><span className="sub">{kindName(n.node.kind)}</span></td><td className="small">{sizeText(n.link!) || "—"}</td><td className="r num">{n.link!.our_amount ? money(n.link!.our_amount) : "—"}</td><td><ClaimClass c={n.link!.claim_class} /></td><td className="r num">{n.link!.confidence != null ? pct(n.link!.confidence, 0) : "—"}</td></tr>)}</tbody>
    </table></div>
  );
}

export function Relationships() {
  const [sp, setSp] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const meta = useMeta();
  const { gid } = useEntity();
  const root = sp.get("node");
  useEffect(() => {
    if (root) return;
    const g = gid ?? meta.data?.showcase_group_id;
    if (g) nav(`/relationships?node=G${g}`, { replace: true });
  }, [root, gid, meta.data, nav]);

  const get = (k: string, d: string) => sp.get(k) || d;
  const patch = (o: Record<string, string | null>) => { const n = new URLSearchParams(sp); for (const [k, v] of Object.entries(o)) { if (v) n.set(k, v); else n.delete(k); } setSp(n, { replace: true }); };
  const filters = useMemo(() => {
    const f = new URLSearchParams();
    if (Number(sp.get("min")) > 0) f.set("min_exposure", sp.get("min")!);
    if (sp.get("evidence")) f.set("evidence", sp.get("evidence")!);
    if (Number(sp.get("conf")) > 0) f.set("min_confidence", sp.get("conf")!);
    if (sp.get("risk")) f.set("risk", sp.get("risk")!);
    if (sp.get("ended")) f.set("ended", "true");
    return f.toString();
  }, [sp]);
  const families = useMemo(() => (sp.get("show") ? new Set(sp.get("show")!.split(",")) : null), [sp]);

  // What is open is remembered for every company visited, so going back restores the picture as it was left.
  const [trees, setTrees] = useState<Record<string, TreeState>>({});
  const [trail, setTrail] = useState<{ id: string; label: string }[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [focus, setFocus] = useState<string | null>(null);
  const treeKey = `${root}|${filters}`;
  const tree = trees[treeKey] || emptyTree();
  const setTree = (f: (t: TreeState) => TreeState) => setTrees((all) => ({ ...all, [treeKey]: f(all[treeKey] || emptyTree()) }));

  const openIds = useMemo(() => [...new Set(Object.entries(tree.open).filter(([, v]) => v).map(([p]) => p.slice(p.lastIndexOf("/") + 1)))], [tree.open]);
  const ask = (id: string) => ({ queryKey: ["graph", id, filters], queryFn: () => api.get<GraphPayload>(`/api/graph?node=${encodeURIComponent(id)}&limit=${FIRST}${filters ? `&${filters}` : ""}`), staleTime: 60_000 });
  const main = useQuery({ ...ask(root || ""), enabled: !!root });
  const subs = useQueries({ queries: openIds.map(ask) });
  const byId = new Map(openIds.map((id, i) => [id, subs[i]?.data]));
  const d = main.data;
  const stamp = subs.map((s) => s.dataUpdatedAt).join();
  const lay = useMemo(() => (d ? layout(d, (id) => byId.get(id), tree, families) : null), [d, tree, families, stamp]); // eslint-disable-line react-hooks/exhaustive-deps

  const before = useRef<string | null>(null);
  useEffect(() => { if (before.current !== root) { setSel(null); setFocus(null); setNote(null); before.current = root; } }, [root]);
  useEffect(() => { if (d) setTrail((t) => { const i = t.findIndex((x) => x.id === d.node.id); return i >= 0 ? t.slice(0, i + 1) : [...t, { id: d.node.id, label: d.node.label }].slice(-6); }); }, [d]);
  const goTo = (id: string) => { const n = new URLSearchParams(sp); n.set("node", id); setSp(n); };

  const picked = lay?.nodes.find((n) => n.path === sel) || lay?.nodes[0];
  const owner = lay?.nodes.find((n) => n.path === picked?.parentPath)?.node.label || "";
  const toggleNode = (p: PlacedNode) => {
    if (!p.expanded && lay && lay.nodes.length >= MAX_NODES) { setNote(`${lay.nodes.length} parties are on screen. Fold a branch, or centre the graph on one of them.`); return; }
    setNote(null);
    setFocus(p.path);
    setTree((t) => ({ ...t, open: { ...t.open, [p.path]: !p.expanded } }));
  };
  const more = async (path: string, ownerId: string, branch: string, have: number) => {
    if (lay && lay.nodes.length >= MAX_NODES) { setNote(`${lay.nodes.length} parties are on screen. Use a filter, or centre the graph on one of them.`); return; }
    setBusy(path);
    setFocus(lay?.nodes.filter((n) => n.path.startsWith(`${path}/`)).pop()?.path || null);
    try {
      const page = await qc.fetchQuery({ queryKey: ["graph-page", ownerId, branch, have, filters], queryFn: () => api.get<GraphPayload>(`/api/graph?node=${encodeURIComponent(ownerId)}&branch=${branch}&limit=${NEXT}&offset=${have}${filters ? `&${filters}` : ""}`) });
      setTree((t) => ({ ...t, extra: { ...t.extra, [path]: [...(t.extra[path] || []), ...(page.branches[0]?.links || [])] } }));
      setNote(null);
    } catch (e) { setNote((e as Error).message); } finally { setBusy(null); }
  };
  const present = d ? Object.keys(d.families).filter((f) => d.branches.some((b) => b.family === f && b.count + b.hidden > 0)) : [];
  const toggleFamily = (f: string) => { const now = families ? new Set(families) : new Set<string>(); if (now.has(f)) now.delete(f); else now.add(f); patch({ show: [...now].join(",") || null }); };
  const hidden = d ? d.branches.reduce((a, b) => a + b.hidden, 0) : 0;
  const ended = d ? d.branches.reduce((a, b) => a + b.ended, 0) : 0;
  // A phone is too narrow for both sides of the graph, so it starts with the table.
  const table = sp.get("view") ? sp.get("view") === "table" : window.innerWidth < 700;
  const filtered = !!filters || !!families;
  const narrowed = ["min", "evidence", "conf", "risk", "ended"].filter((k) => sp.get(k)).length;
  return (
    <div className="relwrap">
      <header className="relhead">
        <h1 className="page-title">{d ? `How is ${d.node.label} connected?` : "Relationships"}</h1>
        <div className="head-actions">
          <div className="seg" role="group" aria-label="View"><button className={table ? "" : "on"} aria-pressed={!table} onClick={() => patch({ view: "graph" })}>Graph</button><button className={table ? "on" : ""} aria-pressed={table} onClick={() => patch({ view: "table" })}>Table</button></div>
          <CompanySearch source="graph" placeholder="Company, fund or owner" width={230} onPick={(h) => goTo(h.id)} />
        </div>
      </header>
      <div className="reltop">
        <nav className="trail" aria-label="Path so far">
          {trail.length > 1 && <button className="iconbtn" aria-label={`Back to ${trail[trail.length - 2].label}`} title={`Back to ${trail[trail.length - 2].label}`} onClick={() => goTo(trail[trail.length - 2].id)}><ArrowLeft size={14} /></button>}
          {trail.map((t, i) => (i === trail.length - 1 ? <b key={t.id}>{t.label}</b> : <span key={t.id}><button className="linkbtn" onClick={() => goTo(t.id)}>{t.label}</button> ›</span>))}
        </nav>
        {present.map((f) => <button key={f} className={`tag${families?.has(f) ? " on" : ""}`} aria-pressed={!!families?.has(f)} onClick={() => toggleFamily(f)}><i style={{ background: FAMILY_COLOR[f] }} aria-hidden="true" />{d!.families[f]}</button>)}
        <details className="filterpop"><summary>Filters{narrowed ? ` (${narrowed})` : ""}</summary><div className="fgroup">
        <select className="select" value={get("min", "0")} onChange={(e) => patch({ min: e.target.value === "0" ? null : e.target.value })} aria-label="Smallest exposure">{[["0", "Any exposure"], ["1", "Over 1m"], ["10", "Over 10m"], ["50", "Over 50m"], ["100", "Over 100m"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="select" value={get("evidence", "all")} onChange={(e) => patch({ evidence: e.target.value === "all" ? null : e.target.value })} aria-label="Evidence">{EVIDENCE.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="select" value={get("conf", "0")} onChange={(e) => patch({ conf: e.target.value === "0" ? null : e.target.value })} aria-label="Lowest confidence">{[["0", "Any confidence"], ["0.6", "Scored 60% or more"], ["0.8", "Scored 80% or more"], ["0.95", "Scored 95% or more"]].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <select className="select" value={get("risk", "all")} onChange={(e) => patch({ risk: e.target.value === "all" ? null : e.target.value })} aria-label="Risk status">{RISK.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <label className="row small" style={{ gap: 5 }}><input type="checkbox" checked={!!sp.get("ended")} onChange={(e) => patch({ ended: e.target.checked ? "1" : null })} />Include ended{ended ? ` (${ended})` : ""}</label>
        {filtered && <button className="btn sm ghost" onClick={() => patch({ min: null, evidence: null, conf: null, risk: null, ended: null, show: null })}>Clear</button>}
        </div></details>
      </div>
      <div className="relbody">
        <div className="relmain">
          {main.isError ? <div className="page"><ErrorBox error={main.error} retry={() => main.refetch()} /></div> : !lay || !d ? <div className="page"><Loading lines={7} /></div>
            : lay.nodes.length === 1 && filtered ? <div className="page"><Empty title="No relationship fits these filters">{hidden > 0 ? `${hidden} are hidden by them.` : "Clear a filter to see more."}</Empty></div>
              : table ? <AsTable nodes={lay.nodes} onSelect={(p) => setSel(p.path)} />
                : <GraphCanvas lay={lay} selected={sel} focus={focus} fitKey={`${treeKey}|${Object.keys(tree.open).filter((k) => tree.open[k]).join()}|${Object.keys(tree.closed).filter((k) => tree.closed[k]).join()}|${stamp}|${Object.values(tree.extra).flat().length}|${sp.get("show")}`} busy={busy}
                  onSelect={(p) => setSel(p.path)} onToggleNode={toggleNode} onToggleBranch={(path) => setTree((t) => ({ ...t, closed: { ...t.closed, [path]: !t.closed[path] } }))} onMore={more} />}
          {d && !table && <Key families={present} classes={d.claim_classes} />}
          {(note || (filtered && hidden > 0)) && <div className="gnote" role="status">{note || `${hidden} relationship${hidden === 1 ? " is" : "s are"} hidden by the filters.`}</div>}
          {d && <div className="gstamp">{periodLabel(d.as_of)}</div>}
        </div>
        <aside className="gpanel" aria-label="Details">{picked && d ? <Panel key={picked.path} p={picked} owner={owner} classes={d.claim_classes} onCentre={goTo} isRoot={picked.depth === 0} /> : !main.isError && <Loading lines={6} />}</aside>
      </div>
    </div>
  );
}

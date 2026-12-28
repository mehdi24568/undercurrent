import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ClaimClass, Empty, ErrorBox, Loading, PanelHead } from "../components/ui";
import { money, pct } from "../lib/format";

const kindName = (k: string) => (k === "spv" ? "special purpose" : k.replace(/_/g, " "));

const TYPE_SHORT: Record<string, string> = {
  ownership: "Ownership", sponsor: "Sponsor", direct_lending: "Our loan", fund_finance: "Our fund finance", fund_position: "Fund position",
  secured_claim: "Security filing", trade_dependency: "Trade dependency", economic_interdependence: "Connected group", guarantee: "Guarantee", issuer_security: "Issuer",
  our_position: "Our position", collateral: "Collateral", pool_position: "Tokenised fund position", token_issuer: "Token issuer", token_underlying: "Token stands for", holds_token: "Holds token",
  wallet_attribution: "Address owner", collateral_dependency: "Protocol dependency", settlement_asset: "Settles in", reserve_bank: "Reserve bank",
};
const SCHEME: Record<string, string> = { lei: "LEI", registration_no: "Registration no.", address: "Registered address", predecessor: "Former name" };
const VER_LABEL: Record<string, string> = {
  registry: "Registry", system_of_record: "Our system", matched_auto: "Matched (auto)", matched_confirmed: "Matched (confirmed)",
  reported: "Reported", estimate: "Estimate", derived: "Derived", unconfirmed: "Unconfirmed match", contract: "Contract", verified: "Document read",
};

function EndLink({ e }: { e: any }) {
  if (!e) return <span className="muted">—</span>;
  if (e.group_id) return <Link to={`/obligor/${e.group_id}`}>{e.label}</Link>;
  if (e.kind === "unresolved") return <span className="muted" title="Name not resolved to an entity">{e.label}</span>;
  return <Link to={`/entities?node=E${e.id}`}>{e.label}</Link>;
}

function attrs(r: any): string {
  const a = r.attributes || {};
  const out: string[] = [];
  if (a.ownership_pct != null) out.push(`${a.ownership_pct}% owned${a.control ? " (control)" : ""}`);
  if (a.par != null) out.push(`par ${money(a.par)} · mark ${Number(a.mark).toFixed(1)}${a.non_accrual ? " · non-accrual" : ""}`);
  if (a.drawn != null) out.push(`drawn ${money(a.drawn)} of ${money(a.commitment)}`);
  if (a.revenue_share != null) out.push(`${pct(a.revenue_share, 0)} of supplier revenue`);
  if (a.collateral) out.push(a.collateral);
  if (a.carrying_usd_m != null) out.push(`carried at ${money(a.carrying_usd_m)}`);
  if (a.value_usd_m != null) out.push(`${a.collateral_type} valued at ${money(a.value_usd_m)} on ${a.valuation_date}, haircut ${pct(a.haircut, 0)}`);
  if (a.par_usd_m != null) out.push(`par ${money(a.par_usd_m)}`);
  if (a.economic) out.push(a.economic);
  if (a.method) out.push(a.method);
  if (a.rule) out.push(a.rule);
  if (a.instrument && a.par == null) out.push(a.instrument);
  if (a.raw_name) out.push(`as named in source: “${a.raw_name}”`);
  return out.join(" · ");
}

/** Who the group is in law: hierarchy, identifiers, and every name a source has used for each entity. */
function Identity({ gid }: { gid: string }) {
  const q = useQuery({ queryKey: ["identity", gid], queryFn: () => api.get(`/api/groups/${gid}/identity`) });
  const [open, setOpen] = useState<number | null>(null);
  if (q.isError) return <ErrorBox error={q.error} />;
  if (!q.data) return <Loading lines={4} />;
  const rows = q.data.entities as any[];
  const depth = (e: any): number => { let n = 0; let p = e.parent_id; while (p && n < 6) { n += 1; p = rows.find((x) => x.entity_id === p)?.parent_id; } return n; };
  const ordered: any[] = [];
  const walk = (parent: number | null) => rows.filter((e) => (e.parent_id ?? null) === parent || (parent === null && e.parent_id && !rows.some((x) => x.entity_id === e.parent_id))).forEach((e) => { if (!ordered.includes(e)) { ordered.push(e); walk(e.entity_id); } });
  walk(null);
  const first = (e: any, scheme: string) => e.identifiers.find((x: any) => x.scheme === scheme && !x.valid_to)?.value;
  return (
    <>
      <div className="tablewrap"><table className="t compact">
        <thead><tr><th>Legal entity</th><th>Type</th><th>Registration no. and LEI</th><th>Registered address</th><th className="r">Owned</th><th className="r">Names used</th></tr></thead>
        <tbody>{ordered.map((e) => (
          <FragmentRow key={e.entity_id} e={e} depth={depth(e)} first={first} open={open === e.entity_id} toggle={() => setOpen(open === e.entity_id ? null : e.entity_id)} />
        ))}</tbody>
      </table></div>
      {q.data.pending.length > 0 && <div className="callout mt8"><b>{q.data.pending.length} name{q.data.pending.length > 1 ? "s" : ""} may belong here.</b> {q.data.pending.slice(0, 4).map((p: any) => p.raw_name).join("; ")}. <Link to="/data?tab=resolution">Review the matches</Link></div>}
      {q.data.merged_from.length > 0 && <p className="panel-note">Includes {q.data.merged_from.map((m: any) => `${m.merged_name} (merged by ${m.created_by})`).join(", ")}.</p>}
      <p className="panel-note">{q.data.note} <Link to="/data?tab=resolution&view=duplicates">Possible duplicates</Link></p>
    </>
  );
}

function FragmentRow({ e, depth, first, open, toggle }: { e: any; depth: number; first: (e: any, s: string) => string | undefined; open: boolean; toggle: () => void }) {
  return (
    <>
      <tr>
        <td className="name" style={{ paddingLeft: 8 + depth * 16 }}>{depth > 0 ? "└ " : ""}{e.name} {e.legal_form}</td><td className="small">{kindName(e.kind)}</td>
        <td className="mono tiny">{e.ref}<span className="sub">{first(e, "lei") || "no LEI on file"}</span></td><td className="small">{first(e, "address") || `${e.city}, ${e.country}`}</td>
        <td className="r num">{e.ownership_pct != null ? `${e.ownership_pct}%` : "—"}</td>
        <td className="r">{e.names.length ? <button className="linkbtn num" aria-expanded={open} onClick={toggle}>{e.names.length}</button> : "0"}</td>
      </tr>
      {open && <tr className="hit"><td colSpan={6} className="small">{e.names.map((n: any) => <div key={n.alias_id}>“{n.raw_name}” <span className="muted">{n.source.replace(/_/g, " ")} · {n.method === "manual" ? `linked by ${n.reviewed_by}` : `${n.method} match, ${pct(n.confidence, 0)}`}</span></div>)}
        {e.identifiers.filter((x: any) => x.valid_to || x.scheme === "predecessor").map((x: any, i: number) => <div key={i}>{SCHEME[x.scheme] || x.scheme}: {x.value} <span className="muted">{x.valid_from || ""}{x.valid_to ? ` to ${x.valid_to}` : ""}</span></div>)}</td></tr>}
    </>
  );
}

export function Entities() {
  const [sp, setSp] = useSearchParams();
  const node = sp.get("node") || "";
  const [q, setQ] = useState("");
  const [deb, setDeb] = useState("");
  const [kind, setKind] = useState("");
  const [type, setType] = useState("");
  const [cls, setCls] = useState("");
  const other = sp.get("with") || "";
  const setOther = (v: string) => setSp((o) => { const n = new URLSearchParams(o); n.set("with", v); return n; });
  const [otherQ, setOtherQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setDeb(q), 160); return () => clearTimeout(t); }, [q]);
  const search = useQuery({ queryKey: ["ents", deb, kind], placeholderData: keepPreviousData, queryFn: () => api.get(`/api/entities?q=${encodeURIComponent(deb)}&limit=40${kind ? `&kind=${kind}` : ""}`) });
  const isGroup = node.startsWith("G");
  const id = node.slice(1);
  const rel = useQuery({ queryKey: ["rels", node, type], queryFn: () => api.get(`/api/relationships?${isGroup ? `group_id=${id}` : `entity_id=${id}`}${type ? `&type=${type}` : ""}&limit=600`), enabled: !!node });
  const otherSearch = useQuery({ queryKey: ["ents2", otherQ], queryFn: () => api.get(`/api/entities?q=${encodeURIComponent(otherQ)}&limit=8`), enabled: otherQ.trim().length >= 2 });
  const paths = useQuery({ queryKey: ["paths", node, other], queryFn: () => api.get(`/api/relationships/paths?a=${node}&b=${other}`), enabled: !!node && !!other });
  const title = useMemo(() => {
    const r = (rel.data?.relationships || []) as any[];
    for (const x of r) for (const e of [x.source, x.target]) if (e && ((isGroup && e.group_id === Number(id) && e.kind === "obligor") || (!isGroup && e.id === id))) return e.label;
    for (const x of r) for (const e of [x.source, x.target]) if (e && isGroup && e.group_id === Number(id)) return e.label;
    return node;
  }, [rel.data, node, isGroup, id]);
  const kinds = search.data?.kinds || {};
  const shown = ((rel.data?.relationships || []) as any[]).filter((r) => !cls || r.claim_class === cls);
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Entities & relationships</div>
          <h1 className="page-title">Who is connected to whom, <em>and how we know</em></h1>
          <p className="lede">Every relationship carries its type, source record, dates, confidence and how well it is known. A link is evidence of a connection, not proof of control or cause; only registry ownership above 50% counts as control.</p>
        </div>
        <div className="head-actions"><Link className="btn" to="/network">Open the book map</Link></div>
      </div>
      <div className="ws">
        <section className="panel">
          {!node ? <Empty title="Choose an entity">Search for a company, fund, sponsor or lender, or open one from a dossier.</Empty> : (
            <>
              {isGroup && <><PanelHead title={<>{title} <span className="muted" style={{ fontWeight: 400 }}>· legal identity</span></>} tools={<><Link className="btn sm" to={`/obligor/${id}`}>Dossier</Link><Link className="btn sm" to={`/exposure?group_id=${id}`}>Exposure records</Link></>} /><Identity gid={id} /></>}
              <PanelHead title={<>{isGroup ? "Relationships" : title} <span className="muted" style={{ fontWeight: 400 }}>· {rel.data?.total ?? "…"}</span></>}
                tools={<>
                  <select className="select" value={cls} onChange={(e) => setCls(e.target.value)} aria-label="How well it is known">
                    <option value="">Any evidence level</option>
                    {Object.entries(rel.data?.classes || {}).map(([k, n]) => <option key={k} value={k}>{rel.data.claim_classes[k]?.label || k} ({n as number})</option>)}
                  </select>
                  <select className="select" value={type} onChange={(e) => setType(e.target.value)} aria-label="Relationship type">
                    <option value="">All types</option>
                    {Object.entries(rel.data?.types || {}).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}
                  </select>
                </>} />
              {rel.isError ? <ErrorBox error={rel.error} /> : !rel.data ? <Loading /> : (
                <div className="tablewrap"><table className="t compact">
                  <thead><tr><th>Type</th><th>From → to</th><th>How we know</th><th>Details and source record</th></tr></thead>
                  <tbody>{shown.map((r) => (
                    <tr key={r.id} className="relrow">
                      <td title={rel.data.types[r.type]} style={{ whiteSpace: "nowrap" }}>{TYPE_SHORT[r.type] || r.type}</td>
                      <td><div className="ends"><EndLink e={r.source} /><span className="arrow">→</span><EndLink e={r.target} /></div></td>
                      <td><ClaimClass c={r.claim_class} title={rel.data.claim_classes[r.claim_class]?.text} /><span className="sub">{VER_LABEL[r.verification] || r.verification}</span>
                        <span className="sub num" style={{ whiteSpace: "nowrap" }}>{r.valid_from || "—"} → {r.valid_to || "current"}</span>
                        <span className="sub num">{r.confidence != null ? `confidence ${Number(r.confidence).toFixed(2)}` : "confidence not stated by the source"}</span></td>
                      <td style={{ minWidth: 200 }}>{attrs(r)}<span className="sub num">{r.record?.ref || `${r.record?.type} ${r.record?.id}`}{r.record?.source_document_id ? ` · document #${r.record.source_document_id}` : ""}</span></td>
                    </tr>
                  ))}</tbody>
                </table></div>
              )}
              <PanelHead title="How is it connected to…" />
              <div className="row">
                <input className="input" placeholder="Another company, fund or sponsor" value={otherQ} onChange={(e) => setOtherQ(e.target.value)} aria-label="Find another entity" style={{ minWidth: 260 }} />
                {(otherSearch.data?.results || []).slice(0, 6).map((r: any) => (
                  <button key={r.node} className={`tag${other === r.node ? " on" : ""}`} onClick={() => setOther(r.node)}>{r.group_name || r.name}</button>
                ))}
              </div>
              {other && (paths.isError ? <ErrorBox error={paths.error} /> : paths.isLoading ? <Loading lines={2} /> : (paths.data?.paths || []).length === 0 ? <p className="panel-note">No path within four steps (paths through our own bank are excluded: “we lend to both” connects everything).</p> : (
                <div style={{ marginTop: 10 }}>
                  {paths.data.paths.map((p: any, i: number) => (
                    <div className="pathbox" key={i}>
                      <div className="muted" style={{ fontSize: 11 }}>Path {i + 1} · {p.length} step{p.length > 1 ? "s" : ""}</div>
                      {p.steps.map((s: any, k: number) => <div className="step" key={k}><b>{s.source_label}</b><span className="t">{s.text}</span><b>{s.target_label}</b></div>)}
                    </div>
                  ))}
                  <p className="panel-note">{paths.data.note}</p>
                </div>
              ))}
            </>
          )}
        </section>
        <aside className="siderail">
          <PanelHead label="Find" title="Entities" />
          <input className="input" style={{ width: "100%" }} placeholder="Name, e.g. Varrow, Brightline, Ashgrove" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search entities" />
          <div className="row" style={{ margin: "8px 0" }}>
            <button className={`tag${!kind ? " on" : ""}`} onClick={() => setKind("")}>All</button>
            {Object.entries(kinds).map(([k, n]) => <button key={k} className={`tag${kind === k ? " on" : ""}`} onClick={() => setKind(k)}>{kindName(k)}<span className="n">{n as number}</span></button>)}
          </div>
          {!search.data ? <Loading /> : (
            <ul className="mini">{(search.data.results as any[]).map((r) => (
              <li key={r.entity_id} style={{ cursor: "pointer", background: node === r.node ? "var(--select-wash)" : undefined }} onClick={() => setSp({ node: r.node })}>
                <span>{r.name}<span className="sub">{kindName(r.kind)}{r.group_name && r.group_name !== r.name ? ` · group: ${r.group_name}` : ""} · {r.country}</span></span>
                <span className="num muted">{r.ref}</span>
              </li>
            ))}</ul>
          )}
        </aside>
      </div>
    </div>
  );
}

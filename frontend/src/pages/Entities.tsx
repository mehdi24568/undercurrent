import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Empty, ErrorBox, Loading, PanelHead } from "../components/ui";
import { money, pct } from "../lib/format";

const TYPE_SHORT: Record<string, string> = {
  ownership: "Ownership", sponsor: "Sponsor", direct_lending: "Our loan", fund_finance: "Our fund finance", fund_position: "Fund position",
  secured_claim: "Security filing", trade_dependency: "Trade dependency", economic_interdependence: "Connected group",
};
const VER_LABEL: Record<string, string> = {
  registry: "Registry", system_of_record: "Our system", matched_auto: "Matched (auto)", matched_confirmed: "Matched (confirmed)",
  reported: "Reported", estimate: "Estimate", derived: "Derived", unconfirmed: "Unconfirmed match",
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
  if (a.instrument && a.par == null) out.push(a.instrument);
  if (a.raw_name) out.push(`as named in source: “${a.raw_name}”`);
  return out.join(" · ");
}

export function Entities() {
  const [sp, setSp] = useSearchParams();
  const node = sp.get("node") || "";
  const [q, setQ] = useState("");
  const [deb, setDeb] = useState("");
  const [kind, setKind] = useState("");
  const [type, setType] = useState("");
  const [other, setOther] = useState("");
  const [otherQ, setOtherQ] = useState("");
  useEffect(() => { const t = setTimeout(() => setDeb(q), 160); return () => clearTimeout(t); }, [q]);
  const search = useQuery({ queryKey: ["ents", deb, kind], queryFn: () => api.get(`/api/entities?q=${encodeURIComponent(deb)}&limit=40${kind ? `&kind=${kind}` : ""}`) });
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
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Entities & relationships</div>
          <h1 className="page-title">Who is connected to whom, <em>and how we know</em></h1>
          <p className="lede">Every relationship has a type, a source record, a validity period and a verification status. A link is evidence of a connection, not proof of control or causation; only registry ownership above 50% is treated as control.</p>
        </div>
        <div className="head-actions"><Link className="btn" to="/network">Open the book map</Link></div>
      </div>
      <div className="ws">
        <section className="panel">
          {!node ? <Empty title="Choose an entity">Search on the right for a company, fund, sponsor or lender, or open one from a dossier.</Empty> : (
            <>
              <PanelHead label="01" title={<>{title} <span className="muted" style={{ fontWeight: 400 }}>· {rel.data?.total ?? "…"} relationships</span></>}
                tools={<>
                  {isGroup && <Link className="btn sm" to={`/obligor/${id}`}>Dossier</Link>}
                  {isGroup && <Link className="btn sm" to={`/portfolio?trace=${id}`}>Exposure trace</Link>}
                  <select className="select" value={type} onChange={(e) => setType(e.target.value)} aria-label="Relationship type">
                    <option value="">All types</option>
                    {Object.entries(rel.data?.types || {}).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}
                  </select>
                </>} />
              {rel.isError ? <ErrorBox error={rel.error} /> : !rel.data ? <Loading /> : (
                <div className="tablewrap"><table className="t compact">
                  <thead><tr><th>Type</th><th>From → to</th><th>Verification</th><th>Valid</th><th>Details</th><th>Source</th></tr></thead>
                  <tbody>{(rel.data.relationships as any[]).map((r) => (
                    <tr key={r.id} className="relrow">
                      <td title={rel.data.types[r.type]} style={{ whiteSpace: "nowrap" }}>{TYPE_SHORT[r.type] || r.type}</td>
                      <td><div className="ends"><EndLink e={r.source} /><span className="arrow">→</span><EndLink e={r.target} /></div></td>
                      <td><span className={`ver ${r.verification}`}>{VER_LABEL[r.verification] || r.verification}</span>{r.confidence != null && <span className="sub">confidence {Number(r.confidence).toFixed(2)}</span>}</td>
                      <td className="num" style={{ whiteSpace: "nowrap" }}>{r.valid_from || "—"} → {r.valid_to || "current"}</td>
                      <td style={{ maxWidth: 320 }}>{attrs(r)}</td>
                      <td className="num">{r.record?.ref || `${r.record?.type} ${r.record?.id}`}{r.record?.source_document_id ? <span className="sub">document #{r.record.source_document_id}</span> : null}</td>
                    </tr>
                  ))}</tbody>
                </table></div>
              )}
              <PanelHead label="02" title="How is it connected to…" />
              <div className="row">
                <input className="input" placeholder="Another company, fund or sponsor" value={otherQ} onChange={(e) => setOtherQ(e.target.value)} aria-label="Find another entity" style={{ minWidth: 260 }} />
                {(otherSearch.data?.results || []).slice(0, 6).map((r: any) => (
                  <button key={r.node} className={`tag${other === r.node ? " on" : ""}`} onClick={() => setOther(r.node)}>{r.group_name || r.name}</button>
                ))}
              </div>
              {other && (paths.isLoading ? <Loading lines={2} /> : (paths.data?.paths || []).length === 0 ? <p className="panel-note">No path within four steps (paths through our own bank are excluded: “we lend to both” connects everything).</p> : (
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
            {Object.entries(kinds).map(([k, n]) => <button key={k} className={`tag${kind === k ? " on" : ""}`} onClick={() => setKind(k)}>{k}<span className="n">{n as number}</span></button>)}
          </div>
          {!search.data ? <Loading /> : (
            <ul className="mini">{(search.data.results as any[]).map((r) => (
              <li key={r.entity_id} style={{ cursor: "pointer", background: node === r.node ? "var(--select-wash)" : undefined }} onClick={() => setSp({ node: r.node })}>
                <span>{r.name}<span className="sub">{r.kind}{r.group_name && r.group_name !== r.name ? ` · group: ${r.group_name}` : ""} · {r.country}</span></span>
                <span className="num muted">{r.ref}</span>
              </li>
            ))}</ul>
          )}
        </aside>
      </div>
    </div>
  );
}

// The companies of the S&P 500, as the fund that follows the index holds them.
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Glyph, Outside } from "../book/evidence";
import { day, pct, plural, when } from "../book/model";
import { fell, moved, PageHead } from "../book/parts";
import { Empty, ErrorBox, Loading } from "../components/ui";
import { level } from "./Markets";

interface Member { ticker: string; name: string; weight: number; price: number | null; sector: string; change: number | null }
export interface MembersData { at: string | null; before: string | null; rows: Member[]; sectors: { sector: string; weight: number; companies: number }[]; top10: number; read: string | null; url: string; method: string }
type Col = "name" | "weight" | "price" | "change";

export function Companies() {
  const q = useQuery({ queryKey: ["markets", "members"], queryFn: () => api.get<MembersData>("/api/markets/members"), staleTime: 300_000 });
  const [text, setText] = useState(""), [sector, setSector] = useState(""), [n, setN] = useState(50);
  const [sort, setSort] = useState<{ col: Col; down: boolean }>({ col: "weight", down: true });
  const d = q.data;
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase();
    return (d?.rows || []).filter((r) => (!sector || (r.sector || "Not in a sector fund") === sector) && (!t || `${r.ticker} ${r.name}`.toLowerCase().includes(t)))
      .sort((a, b) => { const x = a[sort.col], y = b[sort.col]; if (x === y) return b.weight - a.weight; if (x === null) return 1; if (y === null) return -1; return (x < y ? -1 : 1) * (sort.down ? -1 : 1); });
  }, [d, text, sector, sort]);
  if (q.isError) return <div className="page"><PageHead title="S&P 500 companies" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  if (!d) return <div className="page"><PageHead title="S&P 500 companies" /><Loading lines={8} height={18} /></div>;
  if (!d.at) return <div className="page"><PageHead title="S&P 500 companies" /><Empty title="The list has not been read yet"><Link className="linkbtn" to="/markets">Read the markets</Link> first.</Empty></div>;
  const max = d.sectors[0]?.weight || 1;
  const head = (col: Col, label: string, right = true, cls = "") => (
    <th className={`${right ? "r" : ""} ${cls}`} aria-sort={sort.col === col ? (sort.down ? "descending" : "ascending") : "none"}><button type="button" className="sorter" onClick={() => setSort((s) => ({ col, down: s.col === col ? !s.down : col !== "name" }))}>{label}{sort.col === col && (sort.down ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" />)}</button></th>
  );
  return (
    <div className="page">
      <PageHead title="S&P 500 companies">{plural(d.rows.length, "share")} held by the fund that follows the index, at the close of {day(d.at)}. The ten largest make up {pct(d.top10)} of it.</PageHead>
      <section className="sectors" aria-label="Weight of each sector">
        {d.sectors.map((s) => (
          <button key={s.sector} type="button" className={`secrow${sector === s.sector ? " on" : ""}`} aria-pressed={sector === s.sector} onClick={() => { setSector((o) => (o === s.sector ? "" : s.sector)); setN(50); }}>
            <span>{s.sector}</span><i aria-hidden="true"><b style={{ width: `${(100 * s.weight) / max}%` }} /></i><span className="num">{pct(s.weight)}</span><small className="num muted">{plural(s.companies, "share")}</small>
          </button>
        ))}
      </section>
      <div className="bar-row">
        <label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => { setText(e.target.value); setN(50); }} placeholder="Company or ticker" aria-label="Filter companies" /></label>
        {sector && <button type="button" className="tag on" onClick={() => setSector("")}>{sector} ×</button>}
        <p className="sum">{plural(rows.length, "share")}, <b className="num">{pct(rows.reduce((s, r) => s + r.weight, 0))}</b> of the fund</p>
      </div>
      {!rows.length ? <Empty title="No company matches">Clear the filter to see more.</Empty> : (
        <div className="scroll-x"><table className="t">
          <thead><tr>{head("name", "Company", false)}<th className="wide-only">Sector</th>{head("weight", "Weight")}{head("price", "Closing price")}{d.before && head("change", `Since ${day(d.before, false)}`)}</tr></thead>
          <tbody>{rows.slice(0, n).map((r) => <tr key={r.ticker + r.name}><td className="who"><b className="rowname">{r.name}</b><span className="sub">{r.ticker}</span></td><td className="ink2 wide-only">{r.sector || "—"}</td><td className="r num">{pct(r.weight, 2)}</td><td className="r num">{r.price === null ? "—" : <span className="read">{level(r.price, "USD")}<Glyph kind="calculated" /></span>}</td>{d.before && <td className={`r num${fell(r.change)}`}>{moved(r.change, "")}</td>}</tr>)}</tbody>
        </table></div>
      )}
      {rows.length > n && <button className="more-btn" onClick={() => setN(rows.length)}>Show all {rows.length}</button>}
      <p className="panel-note"><Glyph kind="calculated" /> The closing price is calculated, not quoted. {d.method} Sectors come from the holdings of the sector funds. <Outside href={d.url}>Open the holdings file</Outside>, read {when(d.read)}.</p>
    </div>
  );
}

// Every line of the schedule of investments, readable, and one click from the line in the source file.
import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Empty, ErrorBox, Loading } from "../../components/ui";
import { useBook, useBookData } from "../context";
import { KindLegend } from "../evidence";
import { COMPANY_KINDS, day, instrumentOf, pct, plural, money, type Figure, type Filing, type PositionRow } from "../model";
import { Mark, PageHead, Seg } from "../parts";

interface PositionsData { filing: Filing; rows: PositionRow[]; kinds: Record<string, string>; share: Figure; reviewed: string[]; missing: { fair_value: number; cost: number } }
type Col = "name" | "fair_value" | "cost" | "mark" | "rate" | "maturity";
const STEP = 60;
const FIRST_DOWN: Record<Col, boolean> = { name: false, fair_value: true, cost: true, mark: false, rate: true, maturity: false };

export function sortRows(rows: PositionRow[], col: Col, down: boolean): PositionRow[] {
  const v = (r: PositionRow) => (col === "name" ? r.name.toLowerCase() : r[col]);
  return [...rows].sort((a, b) => {
    const x = v(a), y = v(b);
    if (x === y) return a.id - b.id;
    if (x === null) return 1; // what is not stated goes last, whichever way the column is sorted
    if (y === null) return -1;
    return (x < y ? -1 : 1) * (down ? -1 : 1);
  });
}

export function Positions() {
  const { period, showPosition, me, jv, file, info } = useBook();
  const q = useBookData<PositionsData>("positions");
  const [params, setParams] = useSearchParams();
  const [shown, setShown] = useState(STEP);
  const [text, setText] = useState(params.get("q") || "");
  const set = (k: string, v: string | null) => setParams((o) => { const n = new URLSearchParams(o); if (v) n.set(k, v); else n.delete(k); return n; }, { replace: true });
  const book = jv && params.get("book") === "venture" ? "venture" : "own", kind = params.get("kind"), low = params.get("mark") === "low", pik = params.get("pik") === "1";
  const wanted = (params.get("sort") || "fair_value") as Col, col: Col = wanted in FIRST_DOWN ? wanted : "fair_value";
  const down = params.get("dir") ? params.get("dir") === "down" : FIRST_DOWN[col];
  const all = useMemo(() => (q.data?.rows || []).filter((r) => r.schedule === book), [q.data, book]);
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase();
    return sortRows(all.filter((r) => (!kind || r.kind === kind) && (!low || (r.mark !== null && r.mark < 0.8)) && (!pik || !!r.pik_rate) && (!t || `${r.identifier} ${r.industry || ""}`.toLowerCase().includes(t))), col, down);
  }, [all, kind, low, pik, text, col, down]);
  if (q.isError) return <div className="page"><PageHead title="Positions" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  if (!q.data) return <div className="page"><PageHead title="Positions" /><Loading lines={8} height={18} /></div>;
  const kinds = Object.keys(q.data.kinds).filter((k) => all.some((r) => r.kind === k));
  const sum = rows.reduce((s, r) => s + (r.fair_value || 0), 0), blank = rows.filter((r) => r.fair_value === null).length;
  const head = (c: Col, label: string, right = true, wide = false) => (
    <th className={`${right ? "r" : ""}${wide ? " wide-only" : ""}`} aria-sort={col === c ? (down ? "descending" : "ascending") : "none"}>
      <button type="button" className="sorter" onClick={() => setParams((o) => { const n = new URLSearchParams(o); n.set("sort", c); n.set("dir", col === c ? (down ? "up" : "down") : FIRST_DOWN[c] ? "down" : "up"); return n; }, { replace: true })}>
        {label}{col === c && (down ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" />)}
      </button>
    </th>
  );
  return (
    <div className="page">
      <PageHead title="Positions">
        {file ? "Every line taken from your file" : book === "own" ? `${me}'s own schedule of investments` : `Loans of the joint venture, which ${me} prints in the same filing. They are not ${me}'s own loans`}, at {day(period)}. Open a line to see it as the source states it.
      </PageHead>
      <div className="bar-row">
        {jv && <Seg label="Schedule" value={book} options={[["own", me], ["venture", "Joint venture"]]} onChange={(v) => { set("book", v === "own" ? null : v); setShown(STEP); }} />}
        <label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => { setText(e.target.value); setShown(STEP); }} placeholder="Company, instrument or industry" aria-label="Filter positions" /></label>
        <select className="select" aria-label="Instrument type" value={kind || ""} onChange={(e) => set("kind", e.target.value || null)}>
          <option value="">All instruments</option>{kinds.map((k) => <option key={k} value={k}>{COMPANY_KINDS[k] || q.data.kinds[k]}</option>)}
        </select>
        {(low || all.some((r) => r.mark !== null)) && <button type="button" className={`tag${low ? " on" : ""}`} aria-pressed={low} onClick={() => set("mark", low ? null : "low")}>Below 80% of cost</button>}
        {(pik || all.some((r) => r.pik_rate)) && <button type="button" className={`tag${pik ? " on" : ""}`} aria-pressed={pik} onClick={() => set("pik", pik ? null : "1")}>Interest paid in kind</button>}
        <p className="sum">{plural(rows.length, "position")}, <b className="num">{money(sum)}</b>{blank > 0 && <span className="muted">, {blank} without a stated value</span>}</p>
      </div>
      {rows.length === 0 ? <Empty title="No position matches these filters">Clear a filter to see more.</Empty> : (
        <div className="scroll-x">
          <table className="t positions">
            <thead><tr>{head("name", "Company", false)}<th className="wide-only">Industry</th>{head("fair_value", "Fair value")}{head("cost", "Cost", true, true)}{head("mark", "Of cost")}{head("rate", "Rate", true, true)}{head("maturity", "Matures", true, true)}</tr></thead>
            <tbody>
              {rows.slice(0, shown).map((r) => (
                <tr key={r.id} className="click" onClick={() => showPosition(r.id)}>
                  <td className="who"><button type="button" className="rowname" title={r.identifier} onClick={(e) => { e.stopPropagation(); showPosition(r.id); }}>{r.name}</button><span className="sub">{instrumentOf(r)}</span></td>
                  <td className="wide-only ink2">{r.industry || "—"}</td>
                  <td className="r num">{r.fair_value === null ? <span className="muted">not stated</span> : money(r.fair_value)}</td>
                  <td className="r num ink2 wide-only">{r.cost === null ? <span className="muted">—</span> : money(r.cost)}</td>
                  <td className="r num"><Mark v={r.mark} /></td>
                  <td className="r num ink2 wide-only">{r.rate === null ? "—" : pct(r.rate, 2)}{r.pik_rate ? <span className="sub">{pct(r.pik_rate, 2)} in kind</span> : null}</td>
                  <td className="r num ink2 wide-only">{r.maturity ? day(r.maturity) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > shown && <button className="more-btn" onClick={() => setShown(rows.length)}>Show all {rows.length}</button>}
      <KindLegend kinds={["reported", "calculated"]} />
      <p className="panel-note">Everything here is stated in the {info.doc} except "Of cost", which is fair value divided by cost.{!file && " Fair values are the lender's own estimates."}</p>
    </div>
  );
}

// What moved between two balance dates, and whether it was money or valuation.
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Empty, ErrorBox, Loading } from "../../components/ui";
import { useBook, useBookData } from "../context";
import { day, pct, plural, points, money, type ChangeRow, type ChangeSummary, type Filing } from "../model";
import { Mark, PageHead, Seg } from "../parts";

interface ChangesData { filing: Filing; previous: Filing | null; summary: ChangeSummary | null; rows: ChangeRow[]; note?: string }
type Show = "all" | "down" | "up" | "new" | "gone";
const STEP = 25;

export function Changes() {
  const { to, file, info } = useBook();
  const q = useBookData<ChangesData>("changes");
  const [show, setShow] = useState<Show>("all");
  const [all, setAll] = useState(false);
  const d = q.data;
  const rows = useMemo(() => {
    if (!d?.summary) return [];
    return show === "all" ? d.rows.filter((r) => Math.abs(r.change) >= 500 || r.state !== "held") : d.summary[show];
  }, [d, show]);
  if (q.isError) return <div className="page"><PageHead title="Changes" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  if (!d) return <div className="page"><PageHead title="Changes" /><Loading lines={8} height={18} /></div>;
  if (!d.summary || !d.previous) return <div className="page"><PageHead title="Changes" /><Empty title="Nothing earlier to compare with">{file ? <>Only one balance date is stored. <Link className="linkbtn" to={`/import?into=${info.id}`}>Import another date</Link> to see what moved.</> : <>This is the first balance date in the stored records.{!!info.earlier && <> <Link className="linkbtn" to={to("sources/datasets")}>Read earlier reports</Link></>}</>}</Empty></div>;
  const s = d.summary, max = Math.max(...rows.map((r) => Math.abs(r.change)), 1), shown = all ? rows : rows.slice(0, STEP);
  return (
    <div className="page">
      <PageHead title={`What changed since ${day(d.previous.period)}`}>
        Investments {s.fair_value < 0 ? "fell" : "rose"} by {money(Math.abs(s.fair_value))} to {day(d.filing.period)}, while their cost {s.cost < 0 ? "fell" : "rose"} by {money(Math.abs(s.cost))}. {plural(s.new.length, "company", "companies")} appeared, {s.gone.length} {s.gone.length === 1 ? "is" : "are"} no longer listed.
      </PageHead>
      <div className="bar-row">
        <Seg label="Which changes" value={show} options={[["all", "Largest moves"], ["down", `Marked down (${s.down.length})`], ["up", `Marked up (${s.up.length})`], ["new", `New (${s.new.length})`], ["gone", `No longer listed (${s.gone.length})`]]} onChange={(v) => { setShow(v); setAll(false); }} />
      </div>
      {rows.length === 0 ? <Empty title="No company in this group">Nothing moved this way between the two dates.</Empty> : (
        <div className="scroll-x">
          <table className="t changes">
            <thead><tr><th>Company</th><th className="r">{day(d.previous.period, false)}</th><th className="r">{day(d.filing.period, false)}</th><th className="r">Change</th><th className="barcol wide-only" aria-label="Change" /><th className="r wide-only">In cost</th><th className="r wide-only">In valuation</th><th className="r">Of cost</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.key}>
                  <td className="who">
                    <Link className="rowname" to={r.state === "gone" ? to("timeline", { company: r.key }) : to(`exposure/${encodeURIComponent(r.key)}`)} title={r.name}>{r.name}</Link>
                    <span className="sub">{r.state === "new" ? `New in this ${info.doc}` : r.state === "gone" ? `No longer listed; the ${info.doc} does not say why` : r.direct && r.through ? "Direct and through the venture" : r.through ? "Through the venture" : ""}
                      {r.maybe.map((m) => <span key={m.key} className="maybe-line" title={m.basis}> May be the same company as {m.name}, to review.</span>)}</span>
                  </td>
                  <td className="r num ink2">{r.state === "new" ? "—" : money(r.before)}</td><td className="r num ink2">{r.state === "gone" ? "—" : money(r.after)}</td>
                  <td className="r num"><b>{money(r.change, { sign: true })}</b></td>
                  <td className="barcol wide-only"><span className="diverge" aria-hidden="true"><i style={r.change < 0 ? { right: "50%", width: `${(-50 * r.change) / max}%` } : { left: "50%", width: `${(50 * r.change) / max}%` }} /></span></td>
                  <td className="r num ink2 wide-only">{r.invested === null || !r.direct ? "—" : <>{money(r.invested, { sign: true })}{r.through ? <span className="sub">direct part</span> : null}</>}</td><td className="r num ink2 wide-only">{r.revalued === null || !r.direct ? "—" : <>{money(r.revalued, { sign: true })}{r.through ? <span className="sub">direct part</span> : null}</>}</td>
                  <td className="r num">{r.mark_after === null ? <span className="muted">{r.mark_before === null ? "—" : `was ${pct(r.mark_before)}`}</span> : <Mark v={r.mark_after} />}{r.mark_change !== null && Math.abs(r.mark_change) >= 0.0005 && <span className="sub">{points(r.mark_change)}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > shown.length && <button className="more-btn" onClick={() => setAll(true)}>Show all {rows.length}</button>}
      <p className="panel-note">"In cost" is money added or repaid, "in valuation" is what remains; both cover direct holdings only. {d.note}{!file && ` The earlier report was public on ${day(d.previous.available)}, this one on ${day(d.filing.available)}.`}</p>
    </div>
  );
}

// Every lender in the newest SEC data set. One click turns any of them into a portfolio with all the views.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowRight, ArrowUp, RefreshCw, Search } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, useJob, type Book, type Job } from "../api";
import { Outside } from "../book/evidence";
import { day, money, pct, plural, when } from "../book/model";
import { PageHead, Seg } from "../book/parts";
import { Empty, ErrorBox, Loading, Progress } from "../components/ui";

export interface Lender { cik: string; name: string; short: string; form: string; period: string; url: string; positions: number; tagged: number; issuers: number; fair_value: number | null; cost: number | null; net_assets: number | null; stated: number | null; status: "agrees" | "difference" | "not_reported"; gap: number | null; open: boolean }
export interface LendersData { dataset: { name: string; url: string; retrieved_at: string; lines: number; earlier: string[] } | null; rows: Lender[]; absent: number }
type Col = "short" | "fair_value" | "issuers" | "mark" | "period";
const mark = (r: Lender) => (r.fair_value !== null && r.cost ? r.fair_value / r.cost : null);
const value = (r: Lender, c: Col) => (c === "mark" ? mark(r) : c === "short" ? r.short.toLowerCase() : r[c]);

export function Lenders() {
  const q = useQuery({ queryKey: ["lenders"], queryFn: () => api.get<LendersData>("/api/lenders"), staleTime: 300_000 });
  const qc = useQueryClient(), nav = useNavigate();
  const [params] = useSearchParams(), wanted = params.get("open");
  const [text, setText] = useState(""), [show, setShow] = useState<"all" | "agrees">("all"), [n, setN] = useState(40);
  const [sort, setSort] = useState<{ col: Col; down: boolean }>({ col: "fair_value", down: true });
  const open = useMutation({ mutationFn: (cik: string) => api.post<Book>("/api/portfolios", { cik }), onSuccess: async (b) => { await Promise.all([qc.invalidateQueries({ queryKey: ["state"] }), qc.invalidateQueries({ queryKey: ["lenders"] })]); nav(`/p/${b.id}/overview`); } });
  const newer = useJob(() => api.post<Job>("/api/lenders/update"), () => { for (const k of ["lenders", "state", "borrowers"]) qc.invalidateQueries({ queryKey: [k] }); });
  const d = q.data, row = useRef<HTMLTableRowElement>(null);
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase();
    return (d?.rows || []).filter((r) => (show === "all" || r.status === "agrees") && (!t || `${r.name} ${r.short}`.toLowerCase().includes(t)))
      .sort((a, b) => { const x = value(a, sort.col), y = value(b, sort.col); if (x === y) return 0; if (x === null) return 1; if (y === null) return -1; return (x < y ? -1 : 1) * (sort.down ? -1 : 1); });
  }, [d, text, show, sort]);
  const at = wanted ? rows.findIndex((r) => r.cik === wanted) : -1, shown = Math.max(n, at + 1);
  useEffect(() => { if (at >= 0) row.current?.scrollIntoView?.({ block: "center" }); }, [at]);
  if (q.isError) return <div className="page"><PageHead title="Lenders" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  if (!d) return <div className="page"><PageHead title="Lenders" /><Loading lines={8} height={18} /></div>;
  const agrees = d.rows.filter((r) => r.status === "agrees").length, positions = d.rows.reduce((s, r) => s + r.positions, 0);
  const head = (col: Col, label: string, right = true, cls = "") => <th className={`${right ? "r" : ""} ${cls}`} aria-sort={sort.col === col ? (sort.down ? "descending" : "ascending") : "none"}><button type="button" className="sorter" onClick={() => setSort((s) => ({ col, down: s.col === col ? !s.down : col !== "short" && col !== "mark" }))}>{label}{sort.col === col && (sort.down ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" />)}</button></th>;
  return (
    <div className="page">
      <PageHead title="Lenders" aside={<button type="button" className="btn" disabled={newer.busy} onClick={newer.start}><RefreshCw size={14} aria-hidden="true" />{newer.busy ? "Reading…" : "Look for a newer month"}</button>}>
        Business development companies: funds that lend to private companies and must publish every loan. {plural(d.rows.length, "lender")} with {positions.toLocaleString("en-US")} positions are stored. Open one to see all of it.
      </PageHead>
      <Progress job={newer.busy ? newer.job : undefined} />
      {newer.job?.status === "done" && newer.job.result.message && <p className="aside" role="status">{newer.job.result.message}</p>}
      {newer.error && <div className="mb16"><ErrorBox error={newer.error} title="Nothing was changed." />{/contact/i.test(newer.error.message) && <p className="small"><Link className="linkbtn" to="/settings">Open Settings</Link></p>}</div>}
      {open.isError && <div className="mb16"><ErrorBox error={open.error} title="This lender could not be opened." /></div>}
      <div className="bar-row">
        <label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => { setText(e.target.value); setN(40); }} placeholder="Name of a lender" aria-label="Filter lenders" /></label>
        <Seg label="Which lenders" value={show} options={[["all", "All"], ["agrees", `Adds up to its total (${agrees})`]]} onChange={setShow} />
        <p className="sum">{plural(rows.length, "lender")}, <b className="num">{money(rows.reduce((s, r) => s + (r.fair_value || 0), 0))}</b></p>
      </div>
      {!rows.length ? <Empty title="No lender of that name">Only business development companies publish their loans this way.</Empty> : (
        <div className="scroll-x"><table className="t lenders">
          <thead><tr>{head("short", "Lender", false)}{head("fair_value", "Investments")}{head("issuers", "Companies", true, "wide-only")}{head("mark", "Value of cost")}<th className="wide-only">Sum of the lines</th>{head("period", "Report", false, "wide-only")}<th><span className="sr-only">Open</span></th></tr></thead>
          <tbody>{rows.slice(0, shown).map((r) => (
            <tr key={r.cik} ref={r.cik === wanted ? row : undefined} className={r.cik === wanted ? "sel" : ""}>
              <td className="who"><b className="rowname" title={r.name}>{r.short}</b><span className="sub">{plural(r.positions, "position")}</span></td>
              <td className="r num">{money(r.fair_value)}</td><td className="r num ink2 wide-only">{r.issuers.toLocaleString("en-US")}</td><td className="r num">{mark(r) === null ? "—" : pct(mark(r))}</td>
              <td className="wide-only">{r.status === "agrees" ? <span className="checked ok">Agrees with the stated total</span> : r.status === "difference" ? <span className="checked off" title={`Stated ${money(r.stated)}, lines add up to ${money(r.fair_value)}`}>{r.stated && r.gap !== null ? `${pct(Math.abs(r.gap) / r.stated)} ${r.gap > 0 ? "above" : "below"} the stated total` : "Differs from the stated total"}</span> : <span className="muted">No total stated</span>}</td>
              <td className="ink2 wide-only"><Outside href={r.url}>{r.form}, {day(r.period)}</Outside></td>
              <td className="r">{r.open ? <Link className="btn sm" to={`/p/${r.cik}/overview`}>View<ArrowRight size={13} aria-hidden="true" /></Link> : <button type="button" className="btn sm" disabled={open.isPending} onClick={() => open.mutate(r.cik)}>{open.isPending && open.variables === r.cik ? "Opening…" : "Open"}</button>}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {rows.length > shown && <button className="more-btn" onClick={() => setN(rows.length)}>Show all {rows.length}</button>}
      <p className="panel-note">{d.dataset && <>The latest report of each lender, read from the SEC data set <Outside href={d.dataset.url}>{d.dataset.name.replace("_", "-")}</Outside>{d.dataset.earlier.length > 0 && ` and, for those that reported before, ${d.dataset.earlier.map((n) => n.replace("_", "-")).join(" and ")}`}, on {when(d.dataset.retrieved_at)}. Every lender is read with the same rules. </>}Where the lines do not add up to the total a lender states, some lines may be counted twice or missing in the data set. Open such a portfolio with care; its Sources page shows the difference.{d.absent > 0 && ` ${plural(d.absent, "more lender")} filed in earlier years but not for the current quarter and ${d.absent === 1 ? "is" : "are"} left out.`}</p>
    </div>
  );
}

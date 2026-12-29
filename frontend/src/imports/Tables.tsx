// Imported tables: every line, sorted, filtered, added up, grouped and drawn over time.
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowUp, Plus, RefreshCw, Search, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, useAppState, type TableColumn, type TableInfo } from "../api";
import { Outside } from "../book/evidence";
import { day, plural, when } from "../book/model";
import { PageHead, Seg } from "../book/parts";
import { TimeChart, type Point } from "../components/plot";
import { Confirm, Empty, ErrorBox, Loading } from "../components/ui";
import { useSettled } from "../lib/hooks";

type Op = "eq" | "ne" | "gt" | "ge" | "lt" | "le" | "has" | "empty";
interface Filter { column: string; op: Op; value: string }
interface RowsData { total: number; offset: number; rows: { line: number; cells: (string | number | null)[] }[]; sums: Record<string, number | null> }
const OPS: Record<Op, string> = { has: "contains", eq: "is", ne: "is not", gt: "above", ge: "at least", lt: "below", le: "at most", empty: "is empty" };
const CODE = /\b(id|cik|cusip|isin|code|zip|no|nr|year|jahr|année)\b/i;

/** A cell the way its column means it. Years and codes get no thousands separators. */
export function cell(v: string | number | null, c: Pick<TableColumn, "type" | "name"> & { percent?: boolean; low?: unknown; high?: unknown }): string {
  if (v === null) return "";
  if (typeof v === "number") {
    if (c.percent) return `${(v * 100).toLocaleString("en-US", { maximumFractionDigits: 4 })}%`;
    return v.toLocaleString("en-US", { maximumFractionDigits: Math.abs(v) < 1 ? 8 : 4, useGrouping: !(Number.isInteger(v) && (CODE.test(c.name) || (Number(c.low ?? v) >= 1800 && Number(c.high ?? v) <= 2100))) });
  }
  return c.type !== "date" ? v : v.length > 10 ? `${day(v)}, ${v.slice(11, v.endsWith(":00") ? 16 : 19)}` : day(v);
}

export function Tables() {
  const q = useAppState(), nav = useNavigate(), rows = q.data?.tables;
  return (
    <div className="page">
      <PageHead title="Tables" aside={<Link className="btn" to="/import"><Plus size={14} aria-hidden="true" />Import</Link>}>Tables you imported. They stay on this computer.</PageHead>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !rows ? <Loading lines={5} height={18} /> : !rows.length ? <Empty title="No table yet"><Link className="linkbtn" to="/import">Import a file, a link or a copied table</Link>. A portfolio of loans or shares gets its own views and is not listed here.</Empty> : (
        <table className="t">
          <thead><tr><th>Name</th><th>From</th><th className="r">Lines</th><th className="r wide-only">Columns</th><th className="wide-only">Read</th></tr></thead>
          <tbody>{rows.map((t) => <tr key={t.id} className="click" onClick={() => nav(`/tables/${t.id}`)}><td><Link className="rowname" to={`/tables/${t.id}`} onClick={(e) => e.stopPropagation()}>{t.name}</Link>{t.kind === "series" && <span className="sub">values over time</span>}</td><td className="ink2">{t.source.name}</td><td className="r num">{t.rows.toLocaleString("en-US")}</td><td className="r num ink2 wide-only">{t.columns}</td><td className="ink2 wide-only">{when(t.source.read)}</td></tr>)}</tbody>
        </table>
      )}
    </div>
  );
}

export function TablePage() {
  const { id = "" } = useParams(), nav = useNavigate(), qc = useQueryClient();
  const [ask, setAsk] = useState(false);
  const q = useQuery({ queryKey: ["tables", id], queryFn: () => api.get<TableInfo>(`/api/tables/${id}`) });
  const after = () => { for (const k of ["tables", "state"]) qc.invalidateQueries({ queryKey: [k] }); };
  const again = useMutation({ mutationFn: () => api.post<{ message: string }>(`/api/tables/${id}/refresh`), onSuccess: after });
  const drop = useMutation({ mutationFn: () => api.del(`/api/tables/${id}`), onSuccess: () => { nav("/tables"); qc.invalidateQueries({ queryKey: ["state"] }); } });
  const back = <Link className="backlink" to="/tables"><ArrowLeft size={14} aria-hidden="true" />All tables</Link>, t = q.data;
  if (!t) return <div className="page">{back}{q.isError ? <><PageHead title="Table" /><ErrorBox error={q.error} /></> : <Loading lines={8} height={18} />}</div>;
  const dates = t.columns.filter((c) => c.type === "date"), numbers = t.columns.filter((c) => c.type === "number");
  return (
    <div className="page">
      {back}
      <PageHead title={t.name} aside={<>{t.source.url && <button type="button" className="btn" disabled={again.isPending} onClick={() => again.mutate()}><RefreshCw size={14} aria-hidden="true" />{again.isPending ? "Fetching…" : "Fetch it again"}</button>}<button type="button" className="btn" onClick={() => setAsk(true)}><Trash2 size={14} aria-hidden="true" />Remove</button></>}>
        {plural(t.rows, "line")} from {t.source.url ? <Outside href={t.source.url}>{t.source.name}</Outside> : t.source.name}{t.source.sheet && t.source.sheet !== t.name && `, table "${t.source.sheet}"`}, read {when(t.source.read)}.
      </PageHead>
      {again.isSuccess && <p className="aside" role="status">{again.data.message}.</p>}
      {(again.isError || drop.isError) && <div className="mb16"><ErrorBox error={again.error || drop.error} title="Not done." /></div>}
      {dates.length > 0 && numbers.length > 0 && t.kind === "series" ? <Over t={t} dates={dates} numbers={numbers} /> : t.rows > 1 && <Grouped t={t} />}
      <Rows key={t.source.read} t={t} />
      {ask && <Confirm title={`Remove ${t.name}?`} action="Remove" busy={drop.isPending} onNo={() => setAsk(false)} onYes={() => drop.mutate()}><p>Its {plural(t.rows, "line")} are deleted from this computer. This cannot be undone. The original file is not touched.</p></Confirm>}
    </div>
  );
}

function Over({ t, dates, numbers }: { t: TableInfo; dates: TableColumn[]; numbers: TableColumn[] }) {
  const [at, setAt] = useState(dates.reduce((a, b) => ((b.distinct || 0) > (a.distinct || 0) ? b : a)).id), [on, setOn] = useState<string[]>([numbers[0].id]);
  const q = useQuery({ queryKey: ["tables", t.id, "series", t.source.read, at, on], queryFn: () => api.post<{ lines: { id: string; name: string; points: Point[] }[]; count: number; shown: number }>(`/api/tables/${t.id}/series`, { date: at, values: on }), placeholderData: keepPreviousData });
  const col = numbers.find((c) => c.id === on[0]) || numbers[0], time = dates.find((c) => c.id === at) || dates[0];
  return (
    <section className="mk-main" aria-label="Over time">
      <div className="bar-row">
        {dates.length > 1 && <select className="select" aria-label="Date column" value={at} onChange={(e) => setAt(e.target.value)}>{dates.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>}
        {numbers.length <= 8 ? numbers.map((c) => <button key={c.id} type="button" className={`tag${on.includes(c.id) ? " on" : ""}`} aria-pressed={on.includes(c.id)} onClick={() => setOn((o) => (o.includes(c.id) ? (o.length > 1 ? o.filter((x) => x !== c.id) : o) : [...o, c.id].slice(-4)))}>{c.name}</button>)
          : <><select className="select" aria-label="Values" value={on[0]} onChange={(e) => setOn([e.target.value, ...on.slice(1)])}>{numbers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select><select className="select" aria-label="Second line" value={on[1] || ""} onChange={(e) => setOn(e.target.value ? [on[0], e.target.value] : [on[0]])}><option value="">Add a second line…</option>{numbers.filter((c) => c.id !== on[0]).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></>}
      </div>
      {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <div style={{ height: 270 }}><Loading lines={3} /></div> : <TimeChart label={`${t.name} over time`} lines={q.data.lines.map((l) => ({ id: l.id, label: l.name, points: l.points }))} format={(v) => cell(v, col)} when={(s) => cell(s, time)} height={250} />}
      {q.data && q.data.shown < q.data.count && <p className="panel-note">{q.data.shown.toLocaleString("en-US")} of {q.data.count.toLocaleString("en-US")} points are drawn, evenly spaced. The table below holds all of them.</p>}
    </section>
  );
}

type How = "sum" | "avg" | "min" | "max" | "count";
const HOW: Record<How, string> = { sum: "Sum", avg: "Average", min: "Lowest", max: "Highest", count: "Number of lines" };

/** One bar for each value of a column. */
function Grouped({ t }: { t: TableInfo }) {
  const texts = t.columns.filter((c) => c.type !== "number" && (c.distinct || 2) > 1), numbers = t.columns.filter((c) => c.type === "number");
  const best = [...texts].sort((a, b) => Math.abs((a.distinct || 999) - 10) - Math.abs((b.distinct || 999) - 10))[0];
  const [open, setOpen] = useState(false), [by, setBy] = useState(best?.id || ""), [of, setOf] = useState(numbers[0]?.id || ""), [how, setHow] = useState<How>(numbers.length ? "sum" : "count"), [step, setStep] = useState<"day" | "month" | "year">("year");
  const col = t.columns.find((c) => c.id === by), num = numbers.find((c) => c.id === of), isDate = col?.type === "date";
  const q = useQuery({ queryKey: ["tables", t.id, "group", t.source.read, by, of, how, isDate ? step : ""], queryFn: () => api.post<{ points: { key: string; value: number | null; count: number }[]; groups: number }>(`/api/tables/${t.id}/group`, { by, value: how === "count" ? null : of, how, step: isDate ? step : "day", limit: 14 }), enabled: open && !!by, placeholderData: keepPreviousData });
  if (!best) return null;
  if (!open) return <button type="button" className="more-btn" onClick={() => setOpen(true)}><Plus size={13} aria-hidden="true" />Add up by a column</button>;
  const pts = (q.data?.points || []).slice(isDate ? -24 : 0), max = Math.max(...pts.map((p) => Math.abs(p.value || 0)), 1e-12);
  return (
    <section className="mk-main" aria-label="Added up by a column">
      <div className="bar-row">
        <select className="select" aria-label="Calculation" value={how} onChange={(e) => setHow(e.target.value as How)}>{(Object.keys(HOW) as How[]).filter((h) => h === "count" || numbers.length > 0).map((h) => <option key={h} value={h}>{HOW[h]}</option>)}</select>
        {how !== "count" && <><span className="muted small">of</span><select className="select" aria-label="Values" value={of} onChange={(e) => setOf(e.target.value)}>{numbers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></>}
        <span className="muted small">by</span><select className="select" aria-label="Group by" value={by} onChange={(e) => setBy(e.target.value)}>{texts.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
        {isDate && <Seg label="Step" value={step} options={[["month", "Month"], ["year", "Year"]]} onChange={setStep} />}
        <button type="button" className="btn sm ghost push" onClick={() => setOpen(false)}><X size={13} aria-hidden="true" />Close</button>
      </div>
      {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <Loading lines={5} /> : <ul className="gbars">{pts.map((p) => <li key={p.key}><span title={String(p.key)}>{isDate ? p.key : String(p.key)}</span><i aria-hidden="true"><b className={(p.value || 0) < 0 ? "neg" : ""} style={{ width: `${(100 * Math.abs(p.value || 0)) / max}%` }} /></i><span className="num">{p.value === null ? "—" : cell(p.value, how === "count" || !num ? { type: "number", name: "" } : num)}</span></li>)}</ul>}
      {q.data && q.data.groups > pts.length && <p className="panel-note">The {pts.length} {isDate ? "latest" : "largest"} of {q.data.groups.toLocaleString("en-US")} groups.</p>}
    </section>
  );
}

function Rows({ t }: { t: TableInfo }) {
  const [text, setText] = useState(""), [filters, setFilters] = useState<Filter[]>([]), [sort, setSort] = useState<{ col: string; down: boolean }>({ col: "", down: false }), [limit, setLimit] = useState(100), [adding, setAdding] = useState(false);
  const s = useSettled(text.trim(), 200);
  const all = useMemo(() => [...(s ? [{ column: "*", op: "has" as Op, value: s }] : []), ...filters], [s, filters]);
  useEffect(() => setLimit(100), [all, sort]);
  const q = useQuery({ queryKey: ["tables", t.id, "rows", all, sort, limit], queryFn: () => api.post<RowsData>(`/api/tables/${t.id}/rows`, { filters: all, sort: sort.col, down: sort.down, limit }), placeholderData: keepPreviousData });
  const d = q.data, numbers = t.columns.filter((c) => c.type === "number"), name = (id: string) => t.columns.find((c) => c.id === id)?.name || id;
  return (
    <section aria-label="Lines">
      <div className="bar-row">
        <label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Find in all columns" aria-label="Find in all columns" /></label>
        {filters.map((f, i) => <button key={i} type="button" className="tag on" aria-label={`Remove filter ${name(f.column)} ${OPS[f.op]} ${f.value}`} onClick={() => setFilters((o) => o.filter((_, k) => k !== i))}>{name(f.column)} {OPS[f.op]} {f.value} ×</button>)}
        {!adding && <button type="button" className="btn sm ghost" onClick={() => setAdding(true)}><Plus size={12} aria-hidden="true" />Filter</button>}
        {adding && <AddFilter t={t} onAdd={(f) => { setFilters((o) => [...o, f]); setAdding(false); }} onClose={() => setAdding(false)} />}
        {d && <p className="sum">{d.total === t.rows ? plural(t.rows, "line") : `${d.total.toLocaleString("en-US")} of ${plural(t.rows, "line")}`}</p>}
      </div>
      {q.isError ? <ErrorBox error={q.error} title="These lines cannot be shown." /> : !d ? <Loading lines={8} height={18} /> : !d.rows.length ? <Empty title="No line matches">Remove a filter to see more.</Empty> : (
        <div className={`scroll-x${q.isPlaceholderData ? " stale" : ""}`}>
          <table className="t compact rows">
            <thead><tr><th className="lineno">Line</th>{t.columns.map((c) => <th key={c.id} className={c.type === "number" ? "r" : ""} aria-sort={sort.col === c.id ? (sort.down ? "descending" : "ascending") : "none"}><button type="button" className="sorter" onClick={() => setSort((o) => (o.col !== c.id ? { col: c.id, down: c.type === "number" } : { col: c.id, down: !o.down }))}>{c.name}{sort.col === c.id && (sort.down ? <ArrowDown size={12} aria-hidden="true" /> : <ArrowUp size={12} aria-hidden="true" />)}</button></th>)}</tr></thead>
            <tbody>{d.rows.map((r) => <tr key={r.line}><td className="lineno num">{r.line}</td>{r.cells.map((v, i) => { const c = t.columns[i], x = cell(v, c); return <td key={c.id} className={c.type === "number" ? "r num" : ""} title={x.length > 60 ? x : undefined}>{v === null ? <span className="faint">—</span> : x.length > 60 ? `${x.slice(0, 58)}…` : x}</td>; })}</tr>)}</tbody>
            {numbers.some((c) => !CODE.test(c.name)) && d.total > 1 && <tfoot><tr><td>Sum</td>{t.columns.map((c) => <td key={c.id} className="r num">{c.type === "number" && !CODE.test(c.name) && !(c as { percent?: boolean }).percent && d.sums[c.id] !== null ? (d.sums[c.id] as number).toLocaleString("en-US", { maximumFractionDigits: 2 }) : ""}</td>)}</tr></tfoot>}
          </table>
        </div>
      )}
      {d && d.total > d.rows.length && (limit < 1000 ? <button type="button" className="more-btn" onClick={() => setLimit((n) => Math.min(n * 3 + 100, 1000))}>Show more</button> : <p className="panel-note">The first 1,000 lines are shown. Filter or sort to reach the others; sums cover all {d.total.toLocaleString("en-US")}.</p>)}
    </section>
  );
}

function AddFilter({ t, onAdd, onClose }: { t: TableInfo; onAdd: (f: Filter) => void; onClose: () => void }) {
  const [column, setColumn] = useState(t.columns[0].id), [op, setOp] = useState<Op>(t.columns[0].type === "text" ? "has" : "ge"), [value, setValue] = useState("");
  const c = t.columns.find((x) => x.id === column)!, ops: Op[] = c.type === "text" ? ["has", "eq", "ne", "empty"] : ["ge", "le", "gt", "lt", "eq", "empty"];
  return (
    <form className="row addfilter" onSubmit={(e) => { e.preventDefault(); if (value.trim() || op === "empty") onAdd({ column, op, value: value.trim() }); }}>
      <select className="select" aria-label="Column" value={column} onChange={(e) => { setColumn(e.target.value); setOp(t.columns.find((x) => x.id === e.target.value)!.type === "text" ? "has" : "ge"); setValue(""); }}>{t.columns.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
      <select className="select" aria-label="Condition" value={op} onChange={(e) => setOp(e.target.value as Op)}>{ops.map((o) => <option key={o} value={o}>{OPS[o]}</option>)}</select>
      {op !== "empty" && <input className="input" autoFocus type={c.type === "date" ? "date" : "text"} aria-label="Value" value={value} onChange={(e) => setValue(e.target.value)} />}
      <button className="btn sm">Apply</button><button type="button" className="iconbtn" aria-label="Close filter" onClick={onClose}><X size={13} /></button>
    </form>
  );
}

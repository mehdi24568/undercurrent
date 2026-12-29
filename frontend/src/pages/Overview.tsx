// The sandbox's "where should I look first": three figures, five companies in order of concern, then the largest groups and open work.
import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { GroupLimits } from "../components/ExposureWaterfall";
import { useSuggestions } from "../components/Suggestions";
import { Empty, ErrorBox, Loading, Sev } from "../components/ui";
import { money, pct, periodLabel, stamp } from "../lib/format";
import type { Waterfall } from "../types";
import { stage } from "./Investigations";

export function Overview() {
  const nav = useNavigate();
  const feed = useQuery({ queryKey: ["feed"], queryFn: () => api.get("/api/feed") });
  const book = useQuery({ queryKey: ["portfolio"], queryFn: () => api.get("/api/portfolio/summary") });
  const fall = useQuery({ queryKey: ["waterfall", "book"], queryFn: () => api.get<Waterfall>("/api/exposure/waterfall") });
  if (feed.isError) return <div className="page"><h1 className="page-title">Where to look first</h1><ErrorBox error={feed.error} retry={() => feed.refetch()} /></div>;
  const f = feed.data, S = f?.summary, w = fall.data;
  const loss = book.data?.portfolio_mc?.with_contagion;
  const fresh = S ? S.new_signals.critical + S.new_signals.high + S.new_signals.watch : 0;
  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1 className="page-title">Where to look first</h1>
          {S && <p className="lede">What changed between {periodLabel(S.previous)} and {periodLabel(S.as_of)}, as known on {stamp(S.knowledge_date, false)}.</p>}
        </div>
      </header>

      {fall.isError ? <ErrorBox error={fall.error} retry={() => fall.refetch()} /> : !w || !S ? <Loading lines={3} height={26} /> : (
        <section className="top3" aria-label="The book at a glance">
          <div className="big">
            <span>Connected exposure</span><b className="figure"><span className="num">{money(w.headline.total)}</span></b>
            <div className="mix" aria-hidden="true"><i className="first_lien" style={{ flexGrow: w.headline.direct }} /><i className="venture" style={{ flexGrow: w.headline.beyond_direct }} /></div>
            <small><span className="mixkey"><i className="key direct" />Direct {money(w.headline.direct)}</span><span className="mixkey"><i className="key through" />Through funds {money(w.headline.beyond_direct)}</span></small>
          </div>
          {w.groups && <div className="big"><span>Groups over {pct(w.limits.threshold.pct, 0)} of Tier 1</span><b className="figure"><span className="num">{w.groups.above_threshold}</span></b><small>{w.groups.hidden_by_direct_view} of them not visible in a direct view, {w.groups.breaches} over the {pct(w.limits.limit.pct, 0)} limit</small></div>}
          <div className="big"><span>Companies with new alerts</span><b className="figure"><span className="num">{S.obligors_with_new}</span></b><small>{fresh} alerts, {S.new_signals.critical + S.new_signals.high} of them high or critical. {S.packages_overdue} reports are overdue.</small></div>
          {/* After a change to the book the losses are simulated again, which takes some seconds. */}
          <div className="big"><span>Expected loss, next 12 months</span><b className="figure">{book.isPending ? <span className="skeleton" role="status" aria-label="Simulating" style={{ display: "inline-block", width: 110, height: 26, margin: "6px 0" }} /> : <span className="num">{money(loss?.el)}</span>}</b><small>A model's estimate. In the worst 1% of simulated years the average is {book.isPending ? "…" : money(loss?.es_99)}.</small></div>
        </section>
      )}

      <section aria-labelledby="att">
        <h2 id="att" className="sr-only">Companies that deserve attention</h2>
        {!f ? <Loading lines={6} /> : f.items.length === 0 ? <Empty title="Nothing changed">No alerts in the latest period.</Empty> : (
          <>
            <ol className="findings">
              {f.items.slice(0, 5).map((it: any) => (
                <li key={it.group_id} className={it.max_severity === "critical" || it.max_severity === "high" ? "look" : ""}>
                  <Link to={`/obligor/${it.group_id}`}><b>{it.name}: {lower(it.headline)}</b><span>{it.why}</span></Link>
                  <span className="amt2"><b className="num">{money(it.total_ead)}</b><Sev s={it.max_severity} /></span>
                  <Link className="go" to={`/obligor/${it.group_id}`} aria-label={`Look into ${it.name}`}><ArrowRight size={16} aria-hidden="true" /></Link>
                </li>
              ))}
            </ol>
            <Link className="more-btn" to="/feed">All {f.items.length} companies with alerts</Link>
          </>
        )}
      </section>

      <div className="two">
        <section aria-labelledby="groups">
          <div className="panel-head"><h2 id="groups">Largest groups against the limit</h2><Link className="quietlink" to="/connected">Connected exposure</Link></div>
          {!w?.groups ? <Loading lines={5} /> : <GroupLimits groups={w.groups.shown} limits={w.limits} onOpen={(g) => nav(`/connected/${g}`)} max={5} compact />}
        </section>
        <OpenWork feed={f} />
      </div>
    </div>
  );
}

/** Headlines follow a company name and a colon. Names and measures such as "PD up" keep their capital. */
const lower = (s: string) => (/^[A-Z][a-z]/.test(s) ? s[0].toLowerCase() + s.slice(1) : s);

function OpenWork({ feed }: { feed: any }) {
  const invs = useQuery({ queryKey: ["investigations"], queryFn: () => api.get("/api/investigations?active=true") });
  const sugg = useSuggestions();
  const open = (invs.data?.investigations || []) as any[];
  const group = (title: string, rows: { key: string; to: string; name: string; sub: string; end?: ReactNode }[], note?: string) => rows.length > 0 && (
    <div key={title}><h3>{title}</h3><ul>{rows.map((r) => <li key={r.key}><Link to={r.to}><b>{r.name}<small>{r.sub}</small></b><span>{r.end}</span></Link></li>)}</ul>{note && <p className="panel-note">{note}</p>}</div>
  );
  return (
    <section aria-labelledby="work">
      <div className="panel-head"><h2 id="work">Open work</h2><Link className="quietlink" to="/investigations">Investigations</Link></div>
      {!invs.data ? <Loading lines={4} /> : (
        <div className="since work">
          {open.length ? group("In progress", open.slice(0, 5).map((i) => ({ key: `i${i.id}`, to: `/investigations/${i.id}`, name: i.subject_label, sub: `${i.findings} findings, ${i.open_questions} open questions`, end: stage(i) })))
            : group("Worth investigating", (sugg.data?.suggestions || []).slice(0, 4).map((s) => ({ key: s.theme + s.group_id, to: `/investigations?subject=${s.group_id}`, name: s.name, sub: s.question, end: <Sev s={s.severity} /> })), "Suggested by rule. Nobody has opened an investigation yet.")}
          {group("Watchlist reviews", (feed?.watchlist || []).slice(0, 4).map((x: any) => ({ key: `w${x.id}`, to: `/obligor/${x.group_id}`, name: x.name, sub: x.reason, end: x.review_by ? stamp(x.review_by, false) : "no date" })))}
          {group("Follow-up tasks", (feed?.tasks || []).slice(0, 4).map((t: any) => ({ key: `t${t.id}`, to: `/investigations/${t.investigation_id}`, name: t.title, sub: t.assignee, end: t.due ? stamp(t.due, false) : "no date" })))}
        </div>
      )}
    </section>
  );
}

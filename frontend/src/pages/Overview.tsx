import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { ExposureWaterfall, GroupLimits } from "../components/ExposureWaterfall";
import { useSuggestions } from "../components/Suggestions";
import { Empty, ErrorBox, Fig, Kind, Loading, PanelHead, Sev } from "../components/ui";
import { money, pct, pdPct, periodLabel } from "../lib/format";
import type { Waterfall } from "../types";
import { Headline } from "./Connected";
import { FeedItem } from "./Feed";
import { stage } from "./Investigations";

export function Overview() {
  const nav = useNavigate();
  const { user } = useAuth();
  const feed = useQuery({ queryKey: ["feed"], queryFn: () => api.get("/api/feed") });
  const book = useQuery({ queryKey: ["portfolio"], queryFn: () => api.get("/api/portfolio/summary") });
  const invs = useQuery({ queryKey: ["investigations"], queryFn: () => api.get("/api/investigations?active=true") });
  const fall = useQuery({ queryKey: ["waterfall", "book"], queryFn: () => api.get<Waterfall>("/api/exposure/waterfall") });
  const sugg = useSuggestions();
  if (feed.isError) return <div className="page"><ErrorBox error={feed.error} retry={() => feed.refetch()} /></div>;
  const f = feed.data;
  const S = f?.summary;
  const B = book.data?.summary;
  const mc = book.data?.portfolio_mc;
  const w = fall.data;
  // After a change to the book the losses are simulated again, which takes some seconds.
  const sim = (v: string) => (book.isPending ? <span className="skeleton" role="status" aria-label="Simulating" style={{ display: "inline-block", width: 84, height: 17 }} /> : v);
  const open = invs.data?.investigations || [];
  const hour = new Date().getHours();
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Portfolio overview{S ? ` · ${periodLabel(S.previous)} to ${periodLabel(S.as_of)}` : ""}</div>
          <h1 className="page-title">Good {hour < 12 ? "morning" : hour < 18 ? "afternoon" : "evening"}{user ? `, ${user.display_name.split(" ")[0]}` : ""}. <em>Here is what deserves attention.</em></h1>
        </div>
        <div className="head-actions"><Link className="btn" to="/connected">Connected exposure</Link><Link className="btn primary" to="/feed">All alerts</Link></div>
      </div>
      {fall.isError ? <ErrorBox error={fall.error} retry={() => fall.refetch()} /> : !w ? <Loading lines={6} height={20} /> : (
        <>
          <Headline w={w} />
          <div className="ovtop">
            <section className="surface" aria-label="Where our exposure comes from">
              <PanelHead title="Where our exposure comes from" tools={<Kind k="calculated" />} />
              <ExposureWaterfall w={w} compact onPick={(p) => nav(`/connected?step=${p.step}${p.component ? `&part=${encodeURIComponent(p.component)}` : ""}`)} />
            </section>
            <section className="surface" aria-label="Largest connected groups">
              <PanelHead title="Largest groups against the limit" tools={<Link className="btn sm ghost" to="/connected">All groups</Link>} />
              {w.groups && <GroupLimits groups={w.groups.shown} limits={w.limits} onOpen={(g) => nav(`/connected/${g}`)} max={5} compact />}
            </section>
          </div>
        </>
      )}
      {!S ? <Loading lines={3} /> : (
        <div className="strip">
          <Fig label="New alerts" value={S.new_signals.critical + S.new_signals.high + S.new_signals.watch} sub={`${S.new_signals.critical} critical · ${S.new_signals.high} high`} alert={S.new_signals.critical > 0} />
          <Fig label="Companies affected" value={S.obligors_with_new} sub={`${money(S.exposure_with_new)} exposure`} />
          <Fig label="Reports overdue" value={S.packages_overdue} sub={`not received by ${S.knowledge_date}`} />
          <Fig label={<>Expected loss <Kind k="model" /></>} value={sim(money(mc?.with_contagion?.el))} sub="next 12 months, simulated" />
          <Fig label={<>Worst 1% of years <Kind k="model" /></>} value={sim(money(mc?.with_contagion?.es_99))} sub={mc?.contagion_addon ? `average loss, ${pct(mc.contagion_addon.es_99_pct, 0)} from contagion` : "average loss"} />
          <Fig label={<>Average PD <Kind k="model" /></>} value={sim(pdPct(B?.ewpd))} sub="weighted by exposure" />
        </div>
      )}
      <div className="brief">
        <section className="panel" aria-labelledby="att">
          <PanelHead title={<span id="att">What changed, most important first</span>} tools={<Link className="btn sm ghost" to="/feed">All {f ? f.items.length : ""} companies</Link>} />
          {!f ? <Loading /> : f.items.length === 0 ? <Empty title="Nothing changed">No alerts in the latest period.</Empty> :
            f.items.slice(0, 5).map((it: any, i: number) => <FeedItem key={it.group_id} it={it} rank={i + 1} compact />)}
        </section>
        <aside className="siderail">
          <PanelHead title={open.length ? "Investigations in progress" : "Worth investigating"} tools={<Link className="btn sm ghost" to="/investigations">{open.length ? "All" : "See why"}</Link>} />
          {!invs.data ? <Loading lines={3} /> : open.length ? (
            <ul className="mini">{open.slice(0, 5).map((i: any) => (
              <li key={i.id}><Link to={`/investigations/${i.id}`}>{i.subject_label}<span className="sub">{i.findings} findings · {i.open_questions} open questions</span></Link><span className="pill">{stage(i)}</span></li>
            ))}</ul>
          ) : (
            <>
              <ul className="mini" style={{ marginBottom: 6 }}>{(sugg.data?.suggestions || []).slice(0, 5).map((s) => <li key={s.theme + s.group_id}><Link to={`/investigations?subject=${s.group_id}`}>{s.name}<span className="sub">{s.question}</span></Link><Sev s={s.severity} /></li>)}</ul>
              <p className="panel-note" style={{ marginBottom: 18 }}>Suggested by rule. Nobody has opened an investigation yet.</p>
            </>
          )}
          {f?.watchlist?.length > 0 && <>
            <PanelHead title="Watchlist reviews" tools={<Link className="btn sm ghost" to="/portfolio?watch=1">All</Link>} />
            <ul className="mini">{f.watchlist.slice(0, 6).map((x: any) => <li key={x.id}><Link to={`/obligor/${x.group_id}`}>{x.name}<span className="sub">{x.reason}</span></Link><span className="num">{x.review_by || "—"}</span></li>)}</ul>
          </>}
          {f?.tasks?.length > 0 && <>
            <PanelHead title="Follow-up tasks" />
            <ul className="mini">{f.tasks.slice(0, 6).map((t: any) => <li key={t.id}><Link to={`/investigations/${t.investigation_id}`}>{t.title}<span className="sub">{t.assignee}</span></Link><span className="num">{t.due || "—"}</span></li>)}</ul>
          </>}
          {S && <p className="panel-note">{S.note}</p>}
        </aside>
      </div>
    </div>
  );
}

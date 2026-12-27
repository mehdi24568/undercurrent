import { useQuery } from "@tanstack/react-query";
import { Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { POSITIONING } from "../components/Brand";
import { startTour } from "../components/Tour";
import { Empty, ErrorBox, Fig, Loading, PanelHead, Sev } from "../components/ui";
import { money, pct, pdPct, periodLabel } from "../lib/format";
import { FeedItem } from "./Feed";
import { stage } from "./Investigations";

export function Overview() {
  const { user } = useAuth();
  const feed = useQuery({ queryKey: ["feed"], queryFn: () => api.get("/api/feed") });
  const book = useQuery({ queryKey: ["portfolio"], queryFn: () => api.get("/api/portfolio/summary") });
  const invs = useQuery({ queryKey: ["investigations"], queryFn: () => api.get("/api/investigations?active=true") });
  if (feed.isError) return <div className="page"><ErrorBox error={feed.error} retry={() => feed.refetch()} /></div>;
  const f = feed.data;
  const S = f?.summary;
  const B = book.data?.summary;
  const mc = book.data?.portfolio_mc;
  const large = (book.data?.large_exposures || []).filter((g: any) => g.pct_tier1 >= 0.1);
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Daily brief · {S ? `${periodLabel(S.previous)} → ${periodLabel(S.as_of)}` : "…"}</div>
          <h1 className="page-title">Good {new Date().getHours() < 12 ? "morning" : new Date().getHours() < 18 ? "afternoon" : "evening"}{user ? `, ${user.display_name.split(" ")[0]}` : ""}. <em>Here is what deserves attention.</em></h1>
          <p className="lede">{POSITIONING} {S?.note}</p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => startTour()}><Compass size={14} />Guided demo</button>
          <Link className="btn primary" to="/feed">Open the intelligence feed</Link>
        </div>
      </div>
      {!S ? <Loading lines={3} /> : (
        <div className="strip">
          <Fig label="New signals" value={S.new_signals.critical + S.new_signals.high + S.new_signals.watch}
            sub={<>{S.new_signals.critical} critical · {S.new_signals.high} high</>} alert={S.new_signals.critical > 0} />
          <Fig label="Obligors affected" value={S.obligors_with_new} sub={<>{money(S.exposure_with_new)} exposure</>} />
          <Fig label="Awaiting review" value={S.unreviewed} sub={`${S.reviewed} reviewed so far`} />
          <Fig label="Packages overdue" value={S.packages_overdue} sub={`not received by ${S.knowledge_date}`} />
          <Fig label="Open investigations" value={S.open_investigations} sub={`${S.open_tasks} open tasks`} />
          <Fig label="Watchlist" value={S.watchlist} sub={`${S.watch_reviews_due} reviews due in 30 days`} />
        </div>
      )}
      <div className="brief">
        <section className="panel" aria-labelledby="att">
          <PanelHead label="01" title={<span id="att">What changed, ranked</span>} tools={<Link className="btn sm ghost" to="/feed">All items →</Link>} />
          {!f ? <Loading /> : f.items.length === 0 ? <Empty title="Nothing changed">No signals in the latest period.</Empty> :
            f.items.slice(0, 6).map((it: any, i: number) => <FeedItem key={it.group_id} it={it} rank={i + 1} compact />)}
        </section>
        <aside className="siderail">
          <PanelHead label="02" title="The book at a glance" tools={<Link className="btn sm ghost" to="/portfolio">Portfolio →</Link>} />
          {!B ? <Loading lines={3} /> : (
            <ul className="mini">
              <li><span>Total exposure<span className="sub">direct {money(B.direct_ead)} · look-through {money(B.lt_ead)}</span></span><b className="num">{money(B.book_total_ead ?? B.total_ead)}</b></li>
              <li><span>Expected loss, 12 months<span className="sub">simulated, after fund cushions</span></span><b className="num">{money(mc?.with_contagion?.el)}</b></li>
              <li><span>ES 99% with contagion<span className="sub">{mc?.contagion_addon ? `+${pct(mc.contagion_addon.es_99_pct, 0)} from supplier contagion` : ""}</span></span><b className="num">{money(mc?.with_contagion?.es_99)}</b></li>
              <li><span>Large exposures<span className="sub">{large.filter((g: any) => g.hidden_by_direct_view).length} visible only with look-through</span></span><b className="num">{large.length}</b></li>
              <li><span>EAD-weighted PD<span className="sub">{B.pd_assumption?.obligors ? `${B.pd_assumption.obligors} obligors use the declared PD assumption` : "all obligors scored"}</span></span><b className="num">{pdPct(B.ewpd)}</b></li>
            </ul>
          )}
          <PanelHead label="03" title="Investigations in progress" tools={<Link className="btn sm ghost" to="/investigations">All →</Link>} />
          {!invs.data ? <Loading lines={2} /> : invs.data.investigations.length === 0 ? <p className="panel-note">None open. Open one from any signal.</p> : (
            <ul className="mini">{invs.data.investigations.slice(0, 5).map((i: any) => (
              <li key={i.id}><Link to={`/investigations/${i.id}`}>{i.subject_label}<span className="sub">{i.findings} findings · {i.open_questions} open questions</span></Link><span className="pill">{stage(i)}</span></li>
            ))}</ul>
          )}
          <PanelHead label="04" title="Watchlist reviews" tools={<Link className="btn sm ghost" to="/portfolio?watch=1">Watchlist →</Link>} />
          {!f ? <Loading lines={2} /> : f.watchlist.length === 0 ? <p className="panel-note">Nothing on the watchlist. Approved watchlist decisions appear here with a review date.</p> : (
            <ul className="mini">{f.watchlist.slice(0, 6).map((w: any) => (
              <li key={w.id}><Link to={`/obligor/${w.group_id}`}>{w.name}<span className="sub">{w.reason}</span></Link><span className="num">{w.review_by || "—"}</span></li>
            ))}</ul>
          )}
          {f?.tasks?.length ? (<>
            <PanelHead label="05" title="Follow-up tasks" />
            <ul className="mini">{f.tasks.slice(0, 6).map((t: any) => (
              <li key={t.id}><Link to={`/investigations/${t.investigation_id}`}>{t.title}<span className="sub">{t.assignee}</span></Link><span className="num">{t.due || "—"}</span></li>
            ))}</ul></>) : null}
          <p className="panel-note"><Sev s="watch" label="Decision support" /> Undercurrent recommends; people decide. All data are synthetic.</p>
        </aside>
      </div>
    </div>
  );
}

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Empty, ErrorBox, Loading, RiskDot, Sev } from "../components/ui";
import { FAMILY_LABELS, money, pdPct, periodLabel, stamp } from "../lib/format";
import { SignalAnswers } from "../components/SignalAnswers";
import { Signals } from "./Signals";

const SEV_RANK: Record<string, number> = { critical: 3, high: 2, watch: 1 };

export function FeedItem({ it }: { it: any }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { can } = useAuth();
  const [open, setOpen] = useState(false);
  const [why, setWhy] = useState<string | null>(null);
  const review = useMutation({
    mutationFn: async (b: { status: string; usefulness: string | null }) => {
      for (const s of it.signals.filter((x: any) => !x.review)) {
        await api.post("/api/signals/review", { group_id: it.group_id, code: s.code, period: s.period, status: b.status, usefulness: b.usefulness });
      }
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["feed"] }); qc.invalidateQueries({ queryKey: ["value"] }); },
  });
  const ackAll = (status: string, usefulness: string | null) => review.mutate({ status, usefulness });
  const openInv = useMutation({
    mutationFn: () => api.post("/api/investigations", { subject_type: "group", subject_id: String(it.group_id), signal_codes: it.signals.map((s: any) => s.code) }),
    onSuccess: (r: any) => { qc.invalidateQueries({ queryKey: ["feed"] }); nav(`/investigations/${r.id}`); },
  });
  const allReviewed = it.unreviewed === 0;
  return (
    <article className={`feeditem${allReviewed ? " reviewed" : ""}`}>
      <div>
        <h3>
          <Link to={`/obligor/${it.group_id}`}>{it.name}</Link>
          <Sev s={it.max_severity} />
          <span className="muted small">{[it.new > 0 && `${it.new} new`, it.continuing > 0 && `${it.continuing} continuing`].filter(Boolean).join(", ")}</span>
          {allReviewed && <span className="pill done">reviewed</span>}
          {it.watch && <span className="pill brass">watchlist</span>}
        </h3>
        <div className="why"><b>{it.headline}.</b> {it.why}</div>
        <div className="next">{it.next}</div>
        <div className="facts">
          <span><RiskDot pd={it.pd_12m} /> PD <b>{pdPct(it.pd_12m)}</b>{it.pd_prev_quarter != null && <> ({pdPct(it.pd_prev_quarter)} last quarter)</>}</span>
          <span>Exposure <b>{money(it.total_ead)}</b>{it.lt_ead > 0 && <>, {money(it.lt_ead)} through funds</>}</span>
          <span>{it.sector_name}</span>
        </div>
        {open ? (
          <ul className="siglines">
            {it.signals.map((s: any) => (
              <li key={s.code}>
                <Sev s={s.severity} /><button className="linkbtn" aria-expanded={why === s.code} onClick={() => setWhy(why === s.code ? null : s.code)}>{s.title}</button>
                {s.change === "new" ? <span className="pill new">new</span> : <span className="obs">since {periodLabel(s.first_seen)}</span>}
                <span className="obs">{FAMILY_LABELS[s.family] || s.family} · {s.basis} · dated {stamp(s.observed_at, false)}</span>
                {s.review && <span className="pill done">{s.review.status}{s.review.usefulness ? ` · ${s.review.usefulness.replace("_", " ")}` : ""}</span>}
                {why === s.code && <div style={{ flexBasis: "100%" }}><SignalAnswers s={s} gid={it.group_id} who={it.name} ead={it.total_ead} /></div>}
              </li>
            ))}
          </ul>
        ) : <button className="more-btn" aria-expanded={false} onClick={() => setOpen(true)}>{it.signals.length} alert{it.signals.length === 1 ? "" : "s"}, the last observed {stamp(it.last_observed, false)}</button>}
      </div>
      <div className="acts">
        {it.investigation_id ? <Link className="btn sm" to={`/investigations/${it.investigation_id}`}>Investigation #{it.investigation_id}</Link>
          : can("investigate") && <button className="btn sm" disabled={openInv.isPending} onClick={() => openInv.mutate()}>Investigate</button>}
        {!allReviewed && can("write_case") && <>
          <button className="btn sm ghost" onClick={() => ackAll("acknowledged", "useful")} disabled={review.isPending}>Useful</button>
          <button className="btn sm ghost" onClick={() => ackAll("dismissed", "not_useful")} disabled={review.isPending}>Dismiss</button>
        </>}
        {openInv.isError && <span className="muted" style={{ fontSize: 11 }}>{(openInv.error as Error).message}</span>}
      </div>
    </article>
  );
}

export function Feed() {
  const [sp, setSp] = useSearchParams();
  const view = sp.get("view") || "changes";
  const [filter, setFilter] = useState<"unreviewed" | "new" | "all">("unreviewed");
  const [sev, setSev] = useState<string>("");
  const feed = useQuery({ queryKey: ["feed"], queryFn: () => api.get("/api/feed"), enabled: view === "changes" });
  const items = useMemo(() => {
    const all = (feed.data?.items || []) as any[];
    return all.filter((it) => (filter === "unreviewed" ? it.unreviewed > 0 : filter === "new" ? it.new > 0 : true))
      .filter((it) => !sev || SEV_RANK[it.max_severity] >= SEV_RANK[sev]);
  }, [feed.data, filter, sev]);
  const S = feed.data?.summary;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1 className="page-title">What changed, and what to do about it</h1>
          <p className="lede">{S ? `${periodLabel(S.as_of)}, as known on ${stamp(S.knowledge_date, false)}. ` : ""}Open an alert for its evidence and its record in the backtest. Your rating is how the usefulness of alerts is measured.</p>
        </div>
        <div className="seg" role="tablist" aria-label="View">
          <button className={view === "changes" ? "on" : ""} onClick={() => setSp({ view: "changes" })}>What changed</button>
          <button className={view === "queue" ? "on" : ""} onClick={() => setSp({ view: "queue" })}>Priority queue</button>
        </div>
      </div>
      {view === "queue" ? <Signals embedded /> : (
        <>
          <div className="filters">
            {(["unreviewed", "new", "all"] as const).map((k) => (
              <button key={k} className={`tag${filter === k ? " on" : ""}`} onClick={() => setFilter(k)}>
                {k === "unreviewed" ? "Needs review" : k === "new" ? "New this quarter" : "All"}
              </button>
            ))}
            <select className="select" value={sev} onChange={(e) => setSev(e.target.value)} aria-label="Minimum severity">
              <option value="">Any severity</option><option value="watch">Watch and above</option><option value="high">High and above</option><option value="critical">Critical</option>
            </select>
            <span className="muted small push">{items.length} companies</span>
          </div>
          {feed.isError ? <ErrorBox error={feed.error} retry={() => feed.refetch()} /> : !feed.data ? <Loading /> :
            items.length === 0 ? <Empty title="Nothing to review">Every signal in this view has been reviewed. Switch to “All” to see them again.</Empty> :
              <section aria-label="Alerts by company">{items.map((it: any) => <FeedItem key={it.group_id} it={it} />)}</section>}
        </>
      )}
    </div>
  );
}

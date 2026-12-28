import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { NavLink, useLocation } from "react-router-dom";
import { api } from "../api";
import { useEntity } from "../lib/entity";
import { money, pct, pdPct } from "../lib/format";
import type { EntityContext } from "../types";
import { LimitTag } from "./evidence";
import { Sev } from "./ui";

/** The company in focus, with the same company in every other view one click away. */
export function EntityBar() {
  const { gid, clear } = useEntity();
  const loc = useLocation();
  const q = useQuery({ queryKey: ["entity-context", gid], queryFn: () => api.get<EntityContext>(`/api/groups/${gid}/context`), enabled: gid !== null, staleTime: 60_000 });
  if (gid === null || q.isError) return null;
  const d = q.data;
  const here = loc.pathname + loc.search;
  const tail = d?.tail && d.tail.rank !== null ? d.tail : null;
  const tabs: { to: string; label: string; on: boolean; sub?: string }[] = [
    { to: `/obligor/${gid}`, label: "Dossier", on: loc.pathname.startsWith("/obligor/") },
    { to: `/connected/${gid}`, label: "Exposure", on: loc.pathname.startsWith("/connected/") },
    { to: `/relationships?node=G${gid}`, label: "Relationships", on: here.startsWith("/relationships") },
    { to: `/timeline/${gid}`, label: "Timeline", on: loc.pathname.startsWith("/timeline") },
    { to: `/analysis/${gid}`, label: "Financials", on: loc.pathname.startsWith("/analysis") },
    { to: `/scenarios?${tail ? `key=${encodeURIComponent(tail.key)}&` : ""}focus=${gid}`, label: "Tail loss", on: loc.pathname === "/scenarios", sub: tail ? `no. ${tail.rank}` : undefined },
    d?.investigation ? { to: `/investigations/${d.investigation.id}`, label: "Investigation", on: loc.pathname.startsWith("/investigations"), sub: `#${d.investigation.id}` }
      : { to: `/investigations?subject=${gid}`, label: "Investigate", on: loc.pathname.startsWith("/investigations") },
  ];
  return (
    <section className="entitybar" aria-label="Company in focus">
      <div className="eb-id">
        <b>{d?.name || "Loading…"}</b>
        {d && <span className="eb-facts">
          <span className="opt" title="Direct claims and claims through funds, today"><i>Exposure</i> <b className="num">{money(d.exposure.total)}</b></span>
          {d.connected && d.connected.members.length > 1 && <span title={`${d.connected.members.map((m) => m.name).join(", ")}`}><i>Connected</i> <b className="num">{money(d.connected.total)}</b> <span className="num">{pct(d.connected.pct_tier1)}</span></span>}
          {d.connected && <LimitTag s={d.connected.status} />}
          <span title="Estimated 12-month default probability"><i>PD</i> <b className="num">{d.default ? "in default" : pdPct(d.pd)}</b></span>
          {d.severity && <Sev s={d.severity} label={`${d.signals} alert${d.signals === 1 ? "" : "s"}`} />}
        </span>}
      </div>
      <nav className="eb-tabs" aria-label="Views of this company">
        {tabs.map((t) => <NavLink key={t.label} to={t.to} className={t.on ? "on" : ""} aria-current={t.on ? "page" : undefined}>{t.label}{t.sub && <span className="n">{t.sub}</span>}</NavLink>)}
      </nav>
      <button className="iconbtn" onClick={clear} aria-label="Remove the company in focus" title="Remove the company in focus"><X size={14} /></button>
    </section>
  );
}

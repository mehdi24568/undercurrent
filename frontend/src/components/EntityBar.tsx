import { useQuery } from "@tanstack/react-query";
import { ChevronDown, X } from "lucide-react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { api } from "../api";
import { useEntity } from "../lib/entity";
import { money } from "../lib/format";
import type { EntityContext } from "../types";
import { LimitTag } from "./evidence";

/** The company in focus, with the same company in every other view one click away. */
export function EntityBar() {
  const { gid, clear } = useEntity();
  const loc = useLocation();
  const q = useQuery({ queryKey: ["entity-context", gid], queryFn: () => api.get<EntityContext>(`/api/groups/${gid}/context`), enabled: gid !== null, staleTime: 60_000 });
  if (gid === null || q.isError) return null;
  const d = q.data;
  const here = loc.pathname + loc.search;
  const tail = d?.tail && d.tail.rank !== null ? d.tail : null;
  type Tab = { to: string; label: string; on: boolean; sub?: string };
  const tabs: Tab[] = [
    { to: `/obligor/${gid}`, label: "Dossier", on: loc.pathname.startsWith("/obligor/") },
    { to: `/connected/${gid}`, label: "Exposure", on: loc.pathname.startsWith("/connected/") },
    { to: `/relationships?node=G${gid}`, label: "Relationships", on: here.startsWith("/relationships") },
    { to: `/timeline/${gid}`, label: "Timeline", on: loc.pathname.startsWith("/timeline") },
    { to: `/analysis/${gid}`, label: "Financials", on: loc.pathname.startsWith("/analysis") },
  ];
  const more: Tab[] = [
    { to: `/scenarios?${tail ? `key=${encodeURIComponent(tail.key)}&` : ""}focus=${gid}`, label: "Tail loss", on: loc.pathname === "/scenarios", sub: tail ? `no. ${tail.rank}` : undefined },
    d?.investigation ? { to: `/investigations/${d.investigation.id}`, label: "Investigation", on: loc.pathname.startsWith("/investigations"), sub: `#${d.investigation.id}` }
      : { to: `/investigations?subject=${gid}`, label: "Investigate", on: loc.pathname.startsWith("/investigations") },
  ];
  const link = (t: Tab) => <NavLink key={t.label} to={t.to} className={`${t.on ? "on" : ""}${t.label === "Dossier" ? " eb-home" : ""}`} aria-current={t.on ? "page" : undefined} onClick={(e) => e.currentTarget.closest("details")?.removeAttribute("open")}>{t.label}{t.sub && <span className="n">{t.sub}</span>}</NavLink>;
  const group = d?.connected && d.connected.members.length > 1 ? d.connected : null;
  return (
    <section className="entitybar" aria-label="Company in focus">
      <div className="eb-id">
        <b>{d ? <Link to={`/obligor/${gid}`}>{d.name}</Link> : "Loading…"}</b>
        {d && <span className="eb-facts" title={group ? `With ${group.members.map((m) => m.name).join(", ")}` : "Direct claims and claims through funds, today"}><span className="num">{money(group ? group.total : d.exposure.total)}</span> {group ? "connected exposure" : "exposure"}{d.connected && d.connected.status !== "within" && <LimitTag s={d.connected.status} />}</span>}
      </div>
      <nav className="eb-tabs" aria-label="Views of this company">
        {tabs.map(link)}
        <details className={`eb-more${more.some((t) => t.on) ? " on" : ""}`}><summary>{more.find((t) => t.on)?.label || "More"}<ChevronDown size={13} aria-hidden="true" /></summary><div>{more.map(link)}</div></details>
      </nav>
      <button className="iconbtn" onClick={clear} aria-label="Remove the company in focus" title="Remove the company in focus"><X size={14} /></button>
    </section>
  );
}

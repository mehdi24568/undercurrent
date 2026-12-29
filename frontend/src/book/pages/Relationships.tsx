// One company at a time, and how it is tied to the lender. Solid: stated in a record. Dashed: a possible match, not confirmed.
import { ChevronRight, List, Network, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useWidth } from "../../lib/hooks";
import { ErrorBox, Loading } from "../../components/ui";
import { CompanyPicker } from "../CompanyPicker";
import { useFocusCompany, useBook, useBookData } from "../context";
import { Outside } from "../evidence";
import { day, plural, shortName, money, type Filing } from "../model";
import { PageHead } from "../parts";

export interface RNode { id: string; kind: "filer" | "venture" | "issuer" | "register"; name: string; value?: number | null; industry?: string | null; both?: boolean; lei?: string; detail?: Record<string, unknown> | string | null; url?: string }
export interface RLink { id: string; source: string; target: string; kind: "owns" | "holds" | "maybe" | "registered"; label: string; basis: "stated" | "confirmed" | "candidate"; evidence: string; value: number | null; positions: number[]; since: string | null }
export interface RData { filing: Filing; focus: string; title: string; nodes: RNode[]; links: RLink[]; hidden: number; directory: { id: string; name: string; kind: string }[]; note: string }
type Family = "holds" | "registered" | "maybe";
const FAMILY: [Family, string][] = [["holds", "Holdings"], ["registered", "Registry entries"], ["maybe", "Possible matches"]];
const family = (l: RLink): Family => (l.kind === "owns" ? "holds" : l.kind);
const BASIS: Record<RLink["basis"], string> = { stated: "Stated in the source", confirmed: "Confirmed by matching identifiers", candidate: "Possible match, not confirmed" };
const ROW = 46, NODE_H = 38;

export interface Placed { node: RNode; col: number; y: number }

/** Owners to the left of the entity in view, what it leads to on the right. Within a column the larger amount comes first. */
export function place(d: RData, extra: RData | null): { placed: Map<string, Placed>; links: RLink[]; cols: number; height: number } {
  const col = new Map<string, number>([[d.focus, 1]]);
  for (const l of d.links) { if (l.source === d.focus) col.set(l.target, l.kind === "registered" && d.focus.startsWith("filer:") ? 1 : 2); }
  for (const l of d.links) if (l.target === d.focus) col.set(l.source, 0);
  for (const n of d.nodes) if (!col.has(n.id)) col.set(n.id, n.kind === "issuer" || n.kind === "register" ? 2 : 0);
  const nodes = [...d.nodes], links = [...d.links];
  if (extra) {
    for (const n of extra.nodes) if (!col.has(n.id)) { col.set(n.id, 3); nodes.push(n); }
    for (const l of extra.links) if (!links.some((x) => x.id === l.id)) links.push(l);
  }
  const used = [...new Set(col.values())].sort(), lanes = used.map((c) => nodes.filter((n) => col.get(n.id) === c));
  const order = (n: RNode) => (n.id === d.focus ? -3 : n.kind === "filer" ? -2 : n.kind === "venture" ? -1 : n.kind === "register" ? 1 : 0);
  lanes.forEach((l) => l.sort((a, b) => order(a) - order(b) || (b.value || 0) - (a.value || 0)));
  const height = Math.max(...lanes.map((l) => l.length), 5) * ROW, placed = new Map<string, Placed>();
  lanes.forEach((l, c) => { const top = (height - l.length * ROW) / 2; l.forEach((node, i) => placed.set(node.id, { node, col: c, y: top + i * ROW + ROW / 2 })); });
  return { placed, links, cols: lanes.length, height };
}

export function Relationships() {
  const { info, period, company, file, me: short, jv: venture } = useBook();
  const me = `filer:${info.filer.cik}`, jv = `venture:${info.filer.cik}`;
  const [params, setParams] = useSearchParams();
  const asked = params.get("focus"), focus = asked || company?.key || me;
  const [limit, setLimit] = useState(12);
  const [deep, setDeep] = useState(false);
  const [off, setOff] = useState<Family[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [list, setList] = useState(() => window.innerWidth < 700); // a phone is too narrow for both sides of the graph
  const q = useBookData<RData>("relationships", { focus, limit });
  const more = useBookData<RData>("relationships", { focus: jv, limit: 12 }, deep && focus === me && !!venture);
  const d = q.data;
  const focusNode = d?.nodes.find((n) => n.id === d.focus);
  useFocusCompany(d && focusNode?.kind === "issuer" ? { key: focusNode.id, name: focusNode.name } : null);
  const go = (id: string) => { setSel(null); setDeep(false); setLimit(12); setParams((o) => { const n = new URLSearchParams(o); n.set("focus", id); return n; }); };
  const seen = useMemo<RData | null>(() => {
    if (!d) return null;
    const links = d.links.filter((l) => !off.includes(family(l))), keep = new Set([d.focus, ...links.flatMap((l) => [l.source, l.target])]);
    return { ...d, links, nodes: d.nodes.filter((n) => keep.has(n.id)) };
  }, [d, off]);
  if (q.isError) return <div className="page"><PageHead title="Relationships" aside={<CompanyPicker onPick={(c) => go(c.key)} />} /><ErrorBox error={q.error} retry={() => (asked ? go(me) : q.refetch())} /></div>;
  if (!d || !seen) return <div className="page"><PageHead title="Relationships" /><Loading lines={8} height={20} /></div>;
  const have = new Set(d.links.map(family)), extra = deep && focus === me && more.data ? { ...more.data, links: more.data.links.filter((l) => !off.includes(family(l))) } : null;
  const everyone = [...seen.nodes, ...(extra?.nodes || [])], links = [...seen.links, ...(extra?.links || [])];
  return (
    <div className="page">
      <PageHead title={d.title} aside={<CompanyPicker onPick={(c) => go(c.key)} placeholder="Centre on a company" />}>
        {focus === me ? `Positions at ${day(period)}. Pick a company to see its own connections.` : focus === jv ? `The venture's loans at ${day(period)}. A line from ${short} marks a borrower that is held both ways.` : `Everything the stored records say, at ${day(period)}.`}
      </PageHead>
      <div className="bar-row">
        <nav className="seg" aria-label="Start from">
          <button type="button" className={focus === me ? "on" : ""} onClick={() => go(me)}>{short}</button>{venture && <button type="button" className={focus === jv ? "on" : ""} onClick={() => go(jv)}>Joint venture</button>}
          {focusNode?.kind === "issuer" && <button type="button" className="on">{shortName(focusNode.name)}</button>}
        </nav>
        {have.size > 1 && FAMILY.filter(([k]) => have.has(k)).map(([k, label]) => <button key={k} type="button" className={`tag${off.includes(k) ? "" : " on"}`} aria-pressed={!off.includes(k)} onClick={() => setOff((o) => (o.includes(k) ? o.filter((x) => x !== k) : [...o, k]))}>{label}</button>)}
        {focus === me && venture && <button type="button" className="tag" aria-pressed={deep} onClick={() => setDeep((v) => !v)}>{deep ? "Hide the venture's borrowers" : <><Plus size={12} aria-hidden="true" />The venture's borrowers</>}</button>}
        <button type="button" className="btn sm ghost push" onClick={() => setList((v) => !v)}>{list ? <><Network size={13} aria-hidden="true" />Graph</> : <><List size={13} aria-hidden="true" />List</>}</button>
      </div>
      <div className="relgrid">
        <div className="relview">
          {list ? <LinkList links={links} nodes={everyone} sel={sel} onSelect={setSel} /> : <Graph d={seen} extra={extra} sel={sel} onSelect={setSel} />}
          <p className="relkey">
            <span><svg width="28" height="8" aria-hidden="true"><path className="lk" d="M0 4H26" /></svg>stated in a record; the wider the line, the larger the amount</span>
            {have.has("maybe") || have.has("registered") ? <span><svg width="28" height="8" aria-hidden="true"><path className="lk maybe" d="M0 4H26" /></svg>possible match, not confirmed</span> : null}
            {d.hidden > 0 && <button type="button" className="linkbtn" onClick={() => setLimit((n) => Math.min(n + 16, 80))}>{plural(d.hidden, "smaller company", "smaller companies")} not drawn. Show more</button>}
          </p>
          <p className="panel-note">{d.note}</p>
        </div>
        <Evidence key={sel || d.focus} id={sel || d.focus} nodes={everyone} links={links} focus={d.focus} filing={d.filing} file={file} onFocus={go} onSelect={setSel} />
      </div>
    </div>
  );
}

function Graph({ d, extra, sel, onSelect }: { d: RData; extra: RData | null; sel: string | null; onSelect: (id: string) => void }) {
  const [ref, w] = useWidth<HTMLDivElement>(300);
  const [hover, setHover] = useState<string | null>(null);
  const { placed, links, cols, height } = useMemo(() => place(d, extra), [d, extra]);
  const gap = cols > 3 ? 62 : 84, nw = Math.max(148, Math.min(236, (w - gap * (cols - 1)) / cols)), step = cols > 1 ? Math.max((w - nw) / (cols - 1), nw + gap) : 0, full = nw + step * (cols - 1);
  const max = Math.max(...links.map((l) => l.value || 0), 1), hot = hover || sel;
  const touches = (l: RLink) => l.id === hot || l.source === hot || l.target === hot;
  const near = new Set(hot ? [hot, ...links.filter(touches).flatMap((l) => [l.source, l.target])] : []);
  const path = (l: RLink): string | null => {
    const a = placed.get(l.source), b = placed.get(l.target);
    if (!a || !b) return null;
    const xa = a.col * step, xb = b.col * step;
    if (a.col === b.col && l.kind === "registered") return `M${xa + 24} ${a.y + NODE_H / 2}V${b.y - NODE_H / 2 - 5}`;
    if (a.col === b.col) { const x = xa + nw, bow = Math.min(18 + Math.abs(b.y - a.y) * 0.08, 46); return `M${x} ${a.y}C${x + bow} ${a.y} ${x + bow} ${b.y} ${x + 5} ${b.y}`; }
    if (Math.abs(a.col - b.col) > 1 && a.col < b.col) { // goes around the entity in the middle, so it cannot be read as passing through it
      const g = step - nw, x1 = xa + nw, x2 = xb - 5, mid = placed.get(d.focus)?.y ?? a.y, yl = mid + (b.y > mid ? 1 : -1) * (NODE_H / 2 + 13);
      return `M${x1} ${a.y}C${x1 + g * 0.55} ${a.y} ${x1 + g * 0.35} ${yl} ${x1 + g} ${yl}H${x2 + 5 - g}C${x2 - g * 0.35} ${yl} ${x2 - g * 0.55} ${b.y} ${x2} ${b.y}`;
    }
    const [x1, x2] = a.col < b.col ? [xa + nw, xb - 5] : [xa, xb + nw + 5], mid = (x1 + x2) / 2;
    return `M${x1} ${a.y}C${mid} ${a.y} ${mid} ${b.y} ${x2} ${b.y}`;
  };
  return (
    <div className="relcanvas" ref={ref}>
      <div style={{ width: full, height }} className={hot ? "dim" : ""}>
        <svg width={full} height={height} aria-hidden="true">
          <defs><marker id="rel-arrow" viewBox="0 0 8 8" refX="6" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto"><path d="M0.5 0.8L7 4L0.5 7.2Z" /></marker></defs>
          {links.map((l) => { const p = path(l); return p && (
            <g key={l.id} className={`${l.basis}${hot && touches(l) ? " hot" : ""}${sel === l.id ? " sel" : ""}`} onClick={() => onSelect(l.id)} onPointerEnter={() => setHover(l.id)} onPointerLeave={() => setHover(null)}>
              <path className="hit" d={p} /><path className={`lk${l.basis === "candidate" ? " maybe" : ""}`} d={p} strokeWidth={l.value ? 1 + 5 * Math.sqrt(l.value / max) : 1.4} markerEnd="url(#rel-arrow)" />
            </g>); })}
        </svg>
        {[...placed.values()].map(({ node: n, col, y }) => (
          <button key={n.id} type="button" className={`rn ${n.kind}${n.id === d.focus ? " focus" : ""}${sel === n.id ? " sel" : ""}${near.has(n.id) ? " hot" : ""}`} style={{ left: col * step, top: y - NODE_H / 2, width: nw, height: NODE_H }} title={n.name}
            onClick={() => onSelect(n.id)} onPointerEnter={() => setHover(n.id)} onPointerLeave={() => setHover(null)}>
            <b>{shortName(n.name)}</b><small className="num">{n.kind === "register" ? "LEI register" : n.kind === "venture" ? `${money(n.value, { digits: 0 })} of loans` : n.value ? `${money(n.value)}${n.both ? ", both ways" : ""}` : "not held at this date"}</small>
          </button>
        ))}
      </div>
    </div>
  );
}

function LinkList({ links, nodes, sel, onSelect }: { links: RLink[]; nodes: RNode[]; sel: string | null; onSelect: (id: string) => void }) {
  const name = (id: string) => nodes.find((n) => n.id === id)?.name || id;
  return (
    <div className="scroll-x">
      <table className="t">
        <thead><tr><th>From</th><th className="wide-only">Connection</th><th>To</th><th className="r">Amount</th><th className="wide-only">How it is known</th></tr></thead>
        <tbody>{links.map((l) => <tr key={l.id} className={`click${sel === l.id ? " sel" : ""}`} onClick={() => onSelect(l.id)}><td>{shortName(name(l.source))}<span className="sub narrow-only">{l.label}</span></td><td className="ink2 wide-only">{l.label}</td><td><button type="button" className="rowname" onClick={(e) => { e.stopPropagation(); onSelect(l.id); }}>{shortName(name(l.target))}</button></td><td className="r num">{l.value === null ? "—" : money(l.value)}</td><td className="ink2 wide-only">{BASIS[l.basis]}</td></tr>)}</tbody>
      </table>
    </div>
  );
}

/** Why a line is there, or what an entity is. Always beside the graph, never on top of it. */
function Evidence({ id, nodes, links, focus, filing, file, onFocus, onSelect }: { id: string; nodes: RNode[]; links: RLink[]; focus: string; filing: Filing; file: boolean; onFocus: (id: string) => void; onSelect: (id: string) => void }) {
  const { to, showPosition } = useBook();
  const node = nodes.find((n) => n.id === id), link = links.find((l) => l.id === id), name = (x: string) => shortName(nodes.find((n) => n.id === x)?.name || x);
  if (link) {
    return (
      <aside className="relside" aria-label="Evidence for this connection">
        <p className="eyebrow">{BASIS[link.basis]}</p>
        <h2>{name(link.source)} <span className="muted">{link.label}</span> {name(link.target)}</h2>
        {link.value !== null && <p className="bignum num">{money(link.value)}<small>fair value at {day(filing.period)}</small></p>}
        <p>{link.evidence}</p>
        {link.since && <p className="muted small">Earliest position acquired {day(link.since)}.</p>}
        {link.basis === "candidate" && <p className="small">Nothing is added together because of this. A person has to decide whether the match is right.</p>}
        {link.positions.length > 0 && <ul className="lines">{link.positions.slice(0, 8).map((p, i) => <li key={p}><button type="button" onClick={() => showPosition(p)}><span>Line {i + 1} in the source</span><ChevronRight size={14} aria-hidden="true" /></button></li>)}</ul>}
        {link.positions.length > 0 && filing.url && <p className="small"><Outside href={filing.url}>Form {filing.form}, public since {day(filing.available)}</Outside></p>}
      </aside>
    );
  }
  if (!node) return <aside className="relside"><p className="muted">Select a company or a line.</p></aside>;
  const hub = node.kind === "filer" || node.kind === "venture", mine = links.filter((l) => l.source === node.id || l.target === node.id);
  return (
    <aside className="relside" aria-label="About this entity">
      <p className="eyebrow">{node.kind === "filer" ? (file ? "Your portfolio" : "The lender") : node.kind === "venture" ? "Joint venture" : node.kind === "register" ? "Entry in the LEI register" : node.industry || `Company in the ${file ? "file" : "filing"}`}</p>
      <h2>{node.name}</h2>
      {node.kind === "register" ? <><p className="mono small">{node.lei}</p>{node.url && <p className="small"><Outside href={node.url}>Open the entry at GLEIF</Outside></p>}</>
        : <p className="bignum num">{node.value ? money(node.value) : "Not held"}<small>{node.kind === "issuer" ? "connected exposure" : node.kind === "venture" ? "loans at fair value" : "investments at fair value"}</small></p>}
      {node.kind !== "register" && (
        <div className="row">
          {node.id !== focus && <button type="button" className="btn sm" onClick={() => onFocus(node.id)}>Centre here</button>}
          {node.kind === "issuer" ? <><Link className="btn sm" to={to(`exposure/${encodeURIComponent(node.id)}`)}>Exposure</Link><Link className="btn sm" to={to("timeline", { company: node.id })}>Timeline</Link></>
            : <Link className="btn sm" to={to(node.kind === "venture" ? "positions?book=venture" : "positions")}>Positions</Link>}
        </div>
      )}
      {hub && <p className="small mt16">Select a line to see the positions behind it, or a company to follow it.</p>}
      {!hub && mine.length > 0 && <><h3>{plural(mine.length, "connection")} in view</h3>
        <ul className="lines">{mine.slice(0, 9).map((l) => <li key={l.id}><button type="button" onClick={() => onSelect(l.id)}><span><b>{l.source === node.id ? name(l.target) : name(l.source)}</b><small>{l.source === node.id ? l.label : `${l.label} this ${node.kind === "issuer" ? "company" : "entity"}`}{l.basis === "candidate" && ", not confirmed"}</small></span>{l.value !== null && <span className="num">{money(l.value)}</span>}<ChevronRight size={14} aria-hidden="true" /></button></li>)}</ul></>}
    </aside>
  );
}

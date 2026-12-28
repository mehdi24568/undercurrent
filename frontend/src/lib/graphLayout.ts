// Places a company and its relationships on two sides, like a family tree lying down. Pure geometry: no figures are derived.
import type { GraphBranch, GraphLink, GraphPayload, NodeCard } from "../types";

export const NODE_W = 280, NODE_H = 38, ROW = 44, HEAD = 26, GAP = 12, GUTTER = 72, ROOT_W = 238, ROOT_H = 76, MAX_DEPTH = 3, MAX_NODES = 120;

export interface PlacedNode { path: string; x: number; y: number; w: number; h: number; dir: -1 | 0 | 1; depth: number; node: NodeCard; link?: GraphLink; branch?: GraphBranch; parentPath?: string; expandable: boolean; expanded: boolean; loading: boolean }
export interface PlacedHead { path: string; x: number; y: number; dir: -1 | 1; branch: GraphBranch; depth: number; closed: boolean; ownerId: string; ownerPath: string; shown: number; left: number }
export interface PlacedMore { path: string; x: number; y: number; dir: -1 | 1; branch: GraphBranch; ownerId: string; ownerPath: string; left: number }
export interface PlacedEdge { path: string; from: [number, number]; to: [number, number]; family: string; claim: string; amount: number | null; ended: boolean; closed: boolean; count: number }
export interface Layout { nodes: PlacedNode[]; heads: PlacedHead[]; more: PlacedMore[]; edges: PlacedEdge[]; box: { x0: number; y0: number; x1: number; y1: number } }

export interface TreeState {
  /** Paths of nodes whose own relationships are open. The root is always open. */
  open: Record<string, boolean>;
  /** Paths of branches that are folded. */
  closed: Record<string, boolean>;
  /** Links loaded after the first page, by branch path. */
  extra: Record<string, GraphLink[]>;
}
export const emptyTree = (): TreeState => ({ open: {}, closed: {}, extra: {} });

/** Links of a branch as they stand on screen: first page plus pages loaded later, without the node we came from. */
function linksOf(b: GraphBranch, path: string, tree: TreeState, from?: string): GraphLink[] {
  const seen = new Set<string>();
  return [...b.links, ...(tree.extra[path] || [])].filter((l) => l.node.id !== from && !seen.has(l.id) && seen.add(l.id));
}

export function layout(root: GraphPayload, get: (id: string) => GraphPayload | undefined, tree: TreeState, families: Set<string> | null): Layout {
  const out: Layout = { nodes: [], heads: [], more: [], edges: [], box: { x0: 0, y0: 0, x1: 0, y1: 0 } };
  const wanted = (b: GraphBranch) => (!families || families.has(b.family)) && b.count > 0;

  /** Stacks branches downward from y and returns where they end and the middle of what they hold. */
  const stack = (branches: GraphBranch[], dir: -1 | 1, depth: number, owner: PlacedNode, y: number, from?: string): { end: number; mid: number } => {
    const inner = owner.x + dir * (owner.w / 2 + GUTTER);
    const x = inner + dir * (NODE_W / 2);
    const start = y;
    const mids: number[] = [];
    for (const b of branches.filter(wanted)) {
      const path = `${owner.path}/${b.key}`;
      const links = linksOf(b, path, tree, from);
      const cameFrom = b.links.some((l) => l.node.id === from) ? 1 : 0;
      const total = b.count - cameFrom;
      if (total <= 0) continue;
      const closed = !!tree.closed[path];
      const left = total - links.length;
      const headY = y + HEAD / 2;
      out.heads.push({ path, x, y: headY, dir, branch: b, depth, closed, ownerId: owner.node.id, ownerPath: owner.path, shown: closed ? 0 : links.length, left });
      y += HEAD;
      if (closed) {
        out.edges.push({ path, from: [owner.x + dir * (owner.w / 2), owner.y], to: [inner, headY], family: b.family, claim: "", amount: b.our_amount, ended: false, closed: true, count: total });
        mids.push(headY);
      } else {
        for (const l of links) {
          const p = `${path}/${l.node.id}`;
          const expanded = !!tree.open[p] && depth < MAX_DEPTH;
          const pay = expanded ? get(l.node.id) : undefined;
          const n: PlacedNode = { path: p, x, y: 0, w: NODE_W, h: NODE_H, dir, depth, node: l.node, link: l, branch: b, parentPath: owner.path, expandable: l.node.links > 1 && depth < MAX_DEPTH, expanded, loading: expanded && !pay };
          let used = ROW;
          if (pay) {
            const sub = stack(pay.branches, dir, depth + 1, n, y, owner.node.id);
            n.y = Math.max(y + ROW / 2, Math.min(sub.mid, sub.end - ROW / 2));
            used = Math.max(ROW, sub.end - y);
          } else n.y = y + ROW / 2;
          out.nodes.push(n);
          out.edges.push({ path: p, from: [owner.x + dir * (owner.w / 2), owner.y], to: [inner, n.y], family: l.family, claim: l.claim_class, amount: l.our_amount, ended: l.ended, closed: false, count: 1 });
          mids.push(n.y);
          y += used;
        }
        if (left > 0) { out.more.push({ path, x, y: y + 11, dir, branch: b, ownerId: owner.node.id, ownerPath: owner.path, left }); y += 24; }
      }
      y += GAP;
    }
    const end = Math.max(y - GAP, start);
    return { end, mid: mids.length ? (mids[0] + mids[mids.length - 1]) / 2 : start + ROW / 2 };
  };

  const r: PlacedNode = { path: root.node.id, x: 0, y: 0, w: ROOT_W, h: ROOT_H, dir: 0, depth: 0, node: root.node, expandable: false, expanded: true, loading: false };
  const marks = { n: 0, h: 0, m: 0 };
  for (const [side, dir] of [["left", -1], ["right", 1]] as const) {
    const s = stack(root.branches.filter((b) => b.side === side), dir, 1, r, 0);
    // Centre each side on the company in the middle.
    const shift = -s.end / 2;
    for (const n of out.nodes.slice(marks.n)) n.y += shift;
    for (const h of out.heads.slice(marks.h)) h.y += shift;
    for (const m of out.more.slice(marks.m)) m.y += shift;
    marks.n = out.nodes.length; marks.h = out.heads.length; marks.m = out.more.length;
  }
  // Edges were made before the shift, so take their ends from the placed boxes.
  const at = new Map<string, { x: number; y: number; w: number; dir: number }>([[r.path, r], ...out.nodes.map((n) => [n.path, n] as const)]);
  const heads = new Map(out.heads.map((h) => [h.path, h]));
  out.edges = out.edges.map((e) => {
    const h = e.closed ? heads.get(e.path)! : null;
    const t = h ? { x: h.x, y: h.y, w: NODE_W, dir: h.dir } : at.get(e.path)!;
    const owner = at.get(h ? h.ownerPath : out.nodes.find((n) => n.path === e.path)!.parentPath!)!;
    return { ...e, from: [owner.x + t.dir * (owner.w / 2), owner.y], to: [t.x - t.dir * (t.w / 2), t.y] };
  });
  out.nodes.unshift(r);
  for (const n of out.nodes) { out.box.x0 = Math.min(out.box.x0, n.x - n.w / 2); out.box.x1 = Math.max(out.box.x1, n.x + n.w / 2); out.box.y0 = Math.min(out.box.y0, n.y - n.h / 2); out.box.y1 = Math.max(out.box.y1, n.y + n.h / 2); }
  for (const h of out.heads) { out.box.x0 = Math.min(out.box.x0, h.x - NODE_W / 2); out.box.x1 = Math.max(out.box.x1, h.x + NODE_W / 2); out.box.y0 = Math.min(out.box.y0, h.y - HEAD / 2); out.box.y1 = Math.max(out.box.y1, h.y + HEAD / 2); }
  for (const m of out.more) out.box.y1 = Math.max(out.box.y1, m.y + 12);
  return out;
}

/** Rows a branch shows when it opens, and rows added by each "Show more". */
export const FIRST = 5, NEXT = 10;
/** Below this zoom the names can no longer be read. */
const READABLE = 0.7;

/** Opening view: the whole drawing where it can still be read, otherwise as much as fits around the party in focus. */
export function frame(box: Layout["box"], w: number, h: number, focus: { x: number; y: number }, pad = 28): { k: number; x: number; y: number } {
  const all = fit(box, w, h, pad);
  if (all.k >= READABLE) return all;
  const k = READABLE;
  const place = (lo: number, hi: number, at: number, size: number) => {
    if ((hi - lo) * k <= size - 2 * pad) return size / 2 - ((lo + hi) / 2) * k;
    return Math.min(pad - lo * k, Math.max(size - pad - hi * k, size / 2 - at * k));
  };
  return { k, x: place(box.x0, box.x1, focus.x, w), y: place(box.y0, box.y1, focus.y, h) };
}

/** Zoom and offset that show the whole drawing, never larger than life. */
export function fit(box: Layout["box"], w: number, h: number, pad = 28): { k: number; x: number; y: number } {
  const bw = box.x1 - box.x0 || 1, bh = box.y1 - box.y0 || 1;
  const k = Math.max(0.35, Math.min(1, (w - 2 * pad) / bw, (h - 2 * pad) / bh));
  return { k, x: w / 2 - ((box.x0 + box.x1) / 2) * k, y: h / 2 - ((box.y0 + box.y1) / 2) * k };
}

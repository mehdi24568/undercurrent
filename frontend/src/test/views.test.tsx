// The four connected views: exposure waterfall, relationship graph, credit timeline and stress. Replies are recorded from the real API.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { outline } from "../components/LossShift";
import { dodge } from "../components/TimelineChart";
import { money } from "../lib/format";
import { emptyTree, fit, frame, layout, MAX_DEPTH, type Layout } from "../lib/graphLayout";
import type { GraphPayload, Timeline, Waterfall } from "../types";
import { calls, fixture, open, serve, where } from "./server";

beforeEach(() => window.sessionStorage.clear());
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const COMPANY = "/api/exposure/waterfall?group_id=1";
const GRAPH = "/api/graph?node=G1&limit=5";
const TIMELINE = "/api/groups/1/timeline?quarters=12";
const LATEST = "/api/scenarios/severe_global/latest";

describe("exposure waterfall", () => {
  it("draws every step where the last one ended and shows the figures it received", async () => {
    serve("analyst");
    open("/connected/1");
    const w: Waterfall = fixture(COMPANY);
    const surface = await screen.findByRole("region", { name: "Exposure waterfall" });
    let end = 0;
    for (const s of w.steps) {
      const flat = s.kind === "subtotal" || s.kind === "total";
      if (!flat) expect(s.start).toBeCloseTo(end, 4);
      expect(s.end).toBeCloseTo(flat ? end : end + s.amount, 4);
      end = s.end;
      expect(within(surface).getByRole("img", { name: new RegExp(`^${s.label.replace(/[()]/g, ".")}: ${money(s.amount)}`) })).toBeInTheDocument();
    }
    expect(end).toBeCloseTo(w.headline.total, 4);
    expect(screen.getAllByText(money(w.headline.total)).length).toBeGreaterThan(0);
    expect(screen.getByText(new RegExp(`${w.check.unique_records} records, none twice`))).toBeInTheDocument();
  });

  it("opens a step into its components, and a component into its records", async () => {
    serve("analyst");
    open("/connected/1");
    const w: Waterfall = fixture(COMPANY);
    const step = w.steps.find((s) => s.components.some((c) => c.type === "fund"))!;
    const fund = step.components.find((c) => c.type === "fund")!;
    fireEvent.click(await screen.findByRole("button", { name: `Show what makes up ${step.label}` }));
    fireEvent.click(screen.getAllByRole("button", { name: fund.label })[0]);
    await waitFor(() => expect(where.current).toContain(`part=${encodeURIComponent(fund.key).replace(/%20/g, "+")}`));
    expect(await screen.findByRole("link", { name: "Fund and its holdings" })).toHaveAttribute("href", `/fund/${fund.fund_entity_id}`);
    const rows = w.records.filter((r) => fund.line_ids.includes(r.line_id));
    expect(rows.reduce((a, r) => a + r.ead, 0)).toBeCloseTo(fund.amount, 3);
    const records = screen.getByRole("table", { name: "Records behind the amount" });
    expect(within(records).getAllByRole("row")).toHaveLength(1 + rows.length);
    fireEvent.click(within(records).getAllByRole("button", { name: rows[0].reference })[0]);
    await screen.findByRole("dialog", { name: "Exposure record" });
  });

  it("does not hide a record that was counted twice", async () => {
    serve("analyst", (u) => (u.pathname + u.search === COMPANY ? { body: { ...fixture(COMPANY), check: { ...fixture(COMPANY).check, ok: false, counted_twice: 2 } } } : undefined));
    open("/connected/1");
    await screen.findByText("✗ 2 counted twice");
    expect(screen.queryByText(/none twice/)).toBeNull();
  });

  it("names what the records cannot tell and calls the figure a calculation", async () => {
    serve("viewer");
    open("/connected/1");
    const w: Waterfall = fixture(COMPANY);
    for (const m of w.missing) expect(await screen.findByText(m.item)).toBeInTheDocument();
    expect(screen.getByText(/not a confirmed legal liability of anyone/)).toBeInTheDocument();
    expect(screen.getAllByText("inferred").length).toBeGreaterThan(0);
  });

  it("keeps the company in view from one page to the next", async () => {
    serve("analyst");
    open("/connected/1");
    const bar = await screen.findByRole("navigation", { name: "Views of this company" });
    for (const [name, href] of [["Dossier", "/obligor/1"], ["Relationships", "/relationships?node=G1"], ["Timeline", "/timeline/1"], ["Financials", "/analysis/1"]] as const) {
      expect(within(bar).getByRole("link", { name })).toHaveAttribute("href", href);
    }
    fireEvent.click(within(bar).getByRole("link", { name: "Timeline" }));
    await screen.findByRole("heading", { level: 1, name: /What changed at Varrow/ });
  });
});

describe("relationship graph", () => {
  const root: GraphPayload = fixture(GRAPH);
  const supplier = root.branches.find((b) => b.key === "suppliers")!.links[0].node.id;
  const other: GraphPayload = fixture(`/api/graph?node=${supplier}&limit=5`);
  const get = (id: string) => (id === supplier ? other : undefined);
  const apart = (l: Layout) => {
    for (const a of l.nodes) for (const b of l.nodes) {
      if (a.path < b.path) expect(Math.abs(a.x - b.x) >= (a.w + b.w) / 2 || Math.abs(a.y - b.y) >= (a.h + b.h) / 2, `${a.path} covers ${b.path}`).toBe(true);
    }
  };

  it("places every party once, without one covering another", () => {
    const l = layout(root, get, emptyTree(), null);
    expect(l.nodes).toHaveLength(1 + root.branches.reduce((a, b) => a + b.links.length, 0));
    expect(l.edges).toHaveLength(l.nodes.length - 1);
    apart(l);
    for (const n of l.nodes.slice(1)) expect(n.dir).toBe(n.branch!.side === "left" ? -1 : 1);
  });

  it("opens a party in place, leaves out the way back and folds again", () => {
    const path = `G1/suppliers/${supplier}`;
    const shut = layout(root, get, emptyTree(), null);
    const wide = layout(root, get, { ...emptyTree(), open: { [path]: true } }, null);
    const children = wide.nodes.filter((n) => n.parentPath === path);
    expect(children.length).toBeGreaterThan(0);
    expect(children.map((n) => n.node.id)).not.toContain("G1");
    expect(wide.nodes).toHaveLength(shut.nodes.length + children.length);
    apart(wide);
    expect(layout(root, get, { ...emptyTree(), open: { [path]: false } }, null).nodes).toHaveLength(shut.nodes.length);
  });

  it("folds a branch into one line and stops at the depth limit", () => {
    const l = layout(root, get, { ...emptyTree(), closed: { "G1/creditors": true } }, null);
    expect(l.nodes.some((n) => n.branch?.key === "creditors")).toBe(false);
    expect(l.edges.filter((e) => e.closed)).toHaveLength(1);
    expect(l.heads.find((h) => h.branch.key === "creditors")!.closed).toBe(true);
    for (const n of l.nodes) if (n.depth >= MAX_DEPTH) expect(n.expandable).toBe(false);
  });

  it("shows only the chosen kinds of relationship", () => {
    const l = layout(root, get, emptyTree(), new Set(["trade"]));
    expect(new Set(l.edges.map((e) => e.family))).toEqual(new Set(["trade"]));
  });

  it("never opens a large picture at a size nobody can read", () => {
    const box = { x0: -700, x1: 700, y0: -1500, y1: 1500 };
    expect(fit(box, 1000, 700).k).toBeLessThan(0.4);
    const v = frame(box, 1000, 700, { x: 0, y: 0 });
    expect(v.k).toBe(0.7);
    expect(v.y).toBeCloseTo(350);
    // At the edge of the drawing the view stops instead of showing empty space.
    expect(frame(box, 1000, 700, { x: 0, y: 1500 }).y).toBeCloseTo(700 - 28 - 1500 * 0.7);
  });

  it("names each kind of link, sends filters to the server and offers the same data as a table", async () => {
    serve("analyst");
    open("/relationships?node=G1");
    for (const b of root.branches) expect((await screen.findAllByText(b.label)).length).toBeGreaterThan(0);
    fireEvent.change(screen.getByLabelText("Evidence"), { target: { value: "recorded" } });
    await waitFor(() => expect(calls.some((c) => c.url.pathname === "/api/graph" && c.url.searchParams.get("evidence") === "recorded")).toBe(true));
    expect(where.current).toContain("evidence=recorded");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const table = await screen.findByRole("table", { name: "Relationships shown" });
    expect(within(table).getAllByRole("row")).toHaveLength(1 + root.branches.reduce((a, b) => a + b.links.length, 0));
  });

  it("explains the selected company with its exposure, risks and next steps", async () => {
    serve("analyst");
    open("/relationships?node=G1");
    const d = fixture("/api/graph/detail?node=G1");
    const panel = await screen.findByRole("complementary", { name: "Details" });
    await within(panel).findByText("With its connected group");
    expect(within(panel).getByText(money(d.node.exposure.direct))).toBeInTheDocument();
    expect(within(panel).getAllByText(money(d.connected.total)).length).toBeGreaterThan(0);
    expect(within(panel).getByRole("link", { name: "Timeline" })).toHaveAttribute("href", "/timeline/1");
  });
});

describe("credit timeline", () => {
  const t: Timeline = fixture(TIMELINE);

  it("keeps when it happened, when it was reported and when we knew apart", async () => {
    serve("analyst");
    const late = t.events.find((e) => e.reported_on && e.known_on > e.happened_on)!;
    open(`/timeline/1?event=${encodeURIComponent(late.id)}`);
    const chart = await screen.findByRole("region", { name: "Timeline" });
    const marks = within(chart).getAllByRole("button", { name: /Happened .* known / });
    expect(marks).toHaveLength(t.events.length);
    for (const [label, date] of [["Happened", late.happened_on], ["We knew", late.known_on]]) {
      const [y, , d] = date.split("-");
      const cell = screen.getAllByText(label).map((n) => n.parentElement!).find((n) => n.tagName === "DIV")!;
      expect(cell.textContent).toContain(y);
      expect(cell.textContent).toContain(String(Number(d)));
    }
    for (const e of t.events) expect(e.known_on >= e.happened_on).toBe(true);
  });

  it("labels every event as observed, calculated or model, and a forecast as an estimate", async () => {
    serve("analyst");
    open("/timeline/1?kind=model");
    const rows = within((await screen.findByRole("heading", { name: /Every event, in order/ })).closest("section")!).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(t.counts.model);
    for (const r of rows) expect(within(r).getAllByRole("cell")[2]).toHaveTextContent(/^Model$/i);
    expect(screen.getByText(/The outcome is not known/)).toBeInTheDocument();
    expect(screen.getByText(/an estimate$/)).toBeInTheDocument();
  });

  it("moves between the two readings of time", async () => {
    serve("analyst");
    open("/timeline/1");
    fireEvent.click(await screen.findByRole("button", { name: "When we knew" }));
    await waitFor(() => expect(where.current).toContain("basis=known"));
    const table = within(screen.getByRole("heading", { name: /Every event, in order/ }).closest("section")!).getAllByRole("row").slice(1);
    const known = table.map((r) => Date.parse(within(r).getAllByRole("cell")[1].textContent!));
    expect(known.length).toBeGreaterThan(1);
    expect(known.every(Number.isFinite)).toBe(true);
    expect(known).toEqual([...known].sort((a, b) => b - a));
  });

  it("puts marks that share a date on separate lines", () => {
    const rows = dodge([{ x: 10 }, { x: 10 }, { x: 12 }, { x: 60 }], 10);
    expect(rows.map((r) => r.row)).toEqual([0, 1, 2, 0]);
  });
});

describe("stress view", () => {
  const r = fixture(LATEST);

  it("ranks who the worst years are made of, and the list adds up to expected shortfall", async () => {
    const people = r.contributors as { name: string; contribution: number; group_id: number }[];
    expect(people.reduce((a, p) => a + p.contribution, 0)).toBeCloseTo(r.portfolio_stressed.with_contagion.es_99, 0);
    serve("analyst");
    open("/scenarios?key=severe_global&focus=1");
    const list = await screen.findByRole("table", { name: /Largest contributors/ });
    const rows = within(list).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent(people[0].name);
    expect(rows).toHaveLength(10);
    fireEvent.click(rows[0]);
    const drawer = await screen.findByRole("dialog");
    expect(within(drawer).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(expect.arrayContaining([`/obligor/${people[0].group_id}`, `/relationships?node=G${people[0].group_id}`]));
  });

  it("shows the whole distribution: shares of years add up to one", () => {
    const d = r.distribution;
    for (const k of ["baseline", "stressed", "stressed_without_contagion"]) expect(d[k].reduce((a: number, b: number) => a + b, 0) + d.beyond[k]).toBeCloseTo(1, 3);
    expect(d.edges).toHaveLength(d.baseline.length + 1);
  });

  it("draws a histogram outline that starts and ends on the axis", () => {
    expect(outline([0, 1, 2], [3, 1], (v) => v * 10, (v) => 100 - v * 10, true)).toBe("M0.0 100.0V70.0H10.0V90.0H20.0V100.0Z");
    expect(outline([0, 1, 2], [3, 1], (v) => v * 10, (v) => 100 - v * 10, true, 1.5)).toBe("M15.0 100.0V90.0H20.0V100.0Z");
  });

  it("never shows one scenario's figures under another's name", async () => {
    const list = fixture("/api/scenarios").scenarios;
    const next = list.find((s: any) => s.state === "never_run");
    serve("analyst", (u) => (u.pathname === `/api/scenarios/${next.key}/latest` ? { body: { key: next.key, stress: null } } : undefined));
    open("/scenarios?key=severe_global");
    const es = money(r.portfolio_stressed.with_contagion.es_99);
    expect((await screen.findAllByText(es)).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: next.name }));
    await screen.findByText("Not run yet");
    expect(screen.getByRole("heading", { level: 2, name: next.name })).toBeInTheDocument();
    expect(screen.queryByText(es)).toBeNull();
  });

  it("says so when a result belongs to earlier settings", async () => {
    const list = fixture("/api/scenarios");
    list.scenarios = list.scenarios.map((s: any) => (s.key === "severe_global" ? { ...s, state: "settings_changed" } : s));
    serve("analyst", (u) => (u.pathname === "/api/scenarios" ? { body: list } : undefined));
    open("/scenarios?key=severe_global");
    await screen.findByText(/belongs to the earlier settings/);
  });

  it("shows the effect of each shock and keeps the joint effect apart", async () => {
    const drivers = { run_id: r.run_id, n_sims: 20000, method: "One at a time.", baseline: { el: 100, var_99: 300, es_99: 400 }, stressed: { el: 200, var_99: 600, es_99: 900 }, combined: { el: 10, var_99: 40, es_99: 80 },
      shocks: [{ key: "lgd", label: "Lower recoveries", params: {}, el: 60, var_99: 160, es_99: 300 }, { key: "rates", label: "Interest rates", params: {}, el: 30, var_99: 100, es_99: 120 }] };
    serve("analyst", (u) => (u.pathname.endsWith("/drivers") ? { body: drivers } : undefined));
    open("/scenarios?key=severe_global");
    fireEvent.click(await screen.findByRole("button", { name: "Work it out" }));
    const t = await screen.findByRole("table", { name: "Effect of each shock" });
    expect(within(t).getAllByRole("row").map((x) => x.textContent)).toEqual(["Today's book400.0m", "Lower recoveries, alone+300.0m", "Interest rates, alone+120.0m", "Acting together+80.0m", "Full scenario900.0m"]);
  });
});

describe("starting points and honest claims", () => {
  it("offers questions without claiming that anyone has opened them", async () => {
    const s = fixture("/api/investigations/suggestions");
    serve("analyst", (u, init) => (u.pathname === "/api/investigations" ? { body: init?.method === "POST" ? { id: 7 } : { investigations: [] } } : undefined));
    open("/investigations");
    await screen.findByText(/Nobody has opened an investigation/);
    for (const x of s.suggestions) expect((await screen.findAllByRole("heading", { name: x.question })).length).toBeGreaterThan(0);
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    fireEvent.click(screen.getAllByRole("button", { name: "Open investigation" })[0]);
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url.pathname === "/api/investigations")?.body).toMatchObject({ subject_type: "group", subject_id: String(s.suggestions[0].group_id), signal_codes: s.suggestions[0].signal_codes }));
  });

  it("does not offer to open one to a reader", async () => {
    serve("viewer");
    open("/investigations");
    await screen.findByText(/Questions the alerts raise/);
    expect(screen.queryByRole("button", { name: "Open investigation" })).toBeNull();
  });

  it("keeps five reconciliation questions apart and leaves the open one open", async () => {
    serve("analyst");
    open("/analysis/1");
    const rec = fixture("/api/groups/1/analysis").reconciliation;
    const section = (await screen.findByRole("heading", { name: /Do the records agree/ })).closest("section")!;
    expect(within(section).getAllByRole("row")).toHaveLength(1 + rec.items.length);
    expect(within(section).getByText(/Whether this is debt the borrower left out is not established/)).toBeInTheDocument();
    expect(within(section).getByText(/not a confirmed liability/)).toBeInTheDocument();
  });

  it("opens the tail loss of the scenario its rank comes from, and shows no rank without one", async () => {
    const context = fixture("/api/groups/1/context");
    const reply = (tail: object) => (url: URL) => (url.pathname === "/api/groups/1/context" ? { body: { ...context, tail: { ...context.tail, ...tail } } } : undefined);
    serve("analyst", reply({ key: "rates_higher", rank: 7 }));
    open("/connected/1");
    const link = () => screen.findByRole("link", { name: /^Tail loss/ });
    await waitFor(async () => expect(await link()).toHaveTextContent("no. 7"));
    expect(await link()).toHaveAttribute("href", "/scenarios?key=rates_higher&focus=1");
    cleanup();
    serve("analyst", reply({ rank: null, contribution: null, share: null }));
    open("/connected/1");
    await screen.findAllByText(context.name);
    expect((await link()).textContent).toBe("Tail loss");
    expect(await link()).toHaveAttribute("href", "/scenarios?focus=1");
  });

  it("does not claim that relationships improve the default model", async () => {
    serve("viewer");
    open("/models");
    const [lo, hi] = fixture("/api/models").evaluation.bootstrap_ci.delta_auc_network.ci;
    expect(lo < 0 && hi > 0).toBe(true);
    await screen.findByText("Not measurably.");
    expect(screen.getByText("No claim of better prediction.")).toBeInTheDocument();
  });
});

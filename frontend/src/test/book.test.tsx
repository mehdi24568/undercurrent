// The pages of a portfolio, against recorded answers of the real API. The records are public SEC filings.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { day, exact, instrumentOf, money, pct, setCurrency, type PositionRow } from "../book/model";
import { sortRows } from "../book/pages/Positions";
import { place, type RData } from "../book/pages/Relationships";
import { body, NONE } from "../book/pages/Scenarios";
import { byFiling, merge, prose, type Event } from "../book/pages/Timeline";
import { BOOK, calls, fixture, open, PATHS, serve, where } from "./server";

beforeEach(() => { window.localStorage.clear(); setCurrency("USD"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const heading = (name: RegExp | string) => screen.findByRole("heading", { name, level: 1 });
const nav = () => within(screen.getByRole("navigation", { name: "Primary" }));
const asked = () => calls.map((c) => c.url.pathname);
const recorded = (part: string) => PATHS.filter((p) => p.startsWith(`${BOOK}/${part}?`));
const issuers = recorded("exposure").map((p) => fixture(p));
const state = fixture("/api/state"), mine = state.portfolios.find((p: { kind: string }) => p.kind === "file");
const both = issuers[0], uncertain = issuers[1];
const at = (key: string) => encodeURIComponent(key);

describe("one portfolio among many", () => {
  it("opens on real records without signing in, and says where they come from", async () => {
    serve((u) => (u.pathname === "/api/state" ? { body: { ...state, portfolios: state.portfolios.filter((p: { kind: string }) => p.kind === "sec") } } : undefined));
    open("/");
    await heading("Where to look first");
    expect(where.current).toBe("/p/1552198/overview");
    expect(screen.getByRole("button", { name: "Portfolio: WhiteHorse. Change portfolio" })).toBeInTheDocument();
    const foot = nav().getByText(/not live/);
    expect(foot).toHaveTextContent(`SEC records retrieved ${day(fixture(`${BOOK}/context`).retrieved_at)}`);
    expect(document.body.textContent).not.toMatch(/synthetic|sandbox|demo/i);
  });

  it("asks only for this portfolio and for markets, on every page", async () => {
    serve();
    open("/p/1552198/overview");
    await heading("Where to look first");
    for (const [area, page, title] of [["Portfolio", "Positions", "Positions"], ["Exposure", null, "Exposure by company"], ["Relationships", null, /WhiteHorse/], ["Monitoring", "Changes", /What changed since/], ["Monitoring", "Timeline", /When was it known/],
      ["Analysis", null, "What if values fell?"], ["Sources", "Filings and checks", "Filings and checks"], ["Sources", "Data sets", "Data sets"]] as const) {
      fireEvent.click(nav().getByRole("link", { name: area }));
      if (page) fireEvent.click(await nav().findByRole("link", { name: page }));
      await heading(title);
    }
    expect(asked().length).toBeGreaterThan(8);
    expect(asked().filter((x) => !x.startsWith(`${BOOK}/`) && !["/api/state", "/api/markets/since"].includes(x))).toEqual([]);
  });

  it("keeps the view when another portfolio is chosen, and shows nothing of the former one", async () => {
    serve();
    open("/p/1552198/exposure");
    await heading("Exposure by company");
    fireEvent.click(screen.getByRole("button", { name: /Change portfolio/ }));
    fireEvent.click(screen.getByRole("button", { name: /^Example loans/ }));
    expect(where.current).toBe(`/p/${mine.id}/exposure`);
    expect(await screen.findByRole("link", { name: /Alder Tools LLC/ })).toBeInTheDocument();
    const rows = fixture(`${BOOK}/exposures`).rows as { name: string }[];
    expect(screen.queryByText(rows[0].name)).toBeNull();
    expect(asked().filter((x) => x.startsWith(`/api/portfolios/${mine.id}/`)).length).toBeGreaterThan(1);
  });

  it("writes an imported portfolio in its own currency and names the file, not a filing", async () => {
    serve();
    open(`/p/${mine.id}/overview`);
    await heading("Where to look first");
    expect(screen.getByText(/from the file you imported/)).toBeInTheDocument();
    const main = within(screen.getByRole("main")), f = fixture(`/api/portfolios/${mine.id}/portfolio`).figures.investments;
    expect(main.getByRole("button", { name: new RegExp(`^${f.label}: €1\\.7m`) })).toBeInTheDocument();
    expect(main.queryByText(/\$\d/)).toBeNull();
    expect(screen.getByRole("link", { name: /totals agree with the file/ })).toBeInTheDocument();
    expect(screen.queryByText(/joint venture|SEC|filing/i, { selector: "main *" })).toBeNull();
  });

  it("says that a portfolio is gone instead of showing another", async () => {
    serve((u) => (u.pathname === "/api/portfolios/999/context" ? { status: 404, body: { detail: "There is no such portfolio" } } : undefined));
    open("/p/999/overview");
    await heading("This portfolio is not here");
    expect(within(screen.getByRole("main")).queryByText(/\$\d/)).toBeNull();
  });
});

describe("no silent fallback", () => {
  it("shows the error and no figure when a view cannot be read", async () => {
    serve((u) => (u.pathname === `${BOOK}/portfolio` ? { status: 502, body: { detail: "The stored records could not be read" } } : undefined));
    open("/p/1552198/overview");
    expect(await screen.findByText(/The stored records could not be read/)).toBeInTheDocument();
    expect(within(screen.getByRole("main")).queryByText(/\$\d/)).toBeNull();
    expect(asked().filter((x) => x.startsWith("/api/portfolios/") && !x.startsWith(`${BOOK}/`))).toEqual([]);
  });

  it("opens no page at all without the portfolio's context", async () => {
    serve((u) => (u.pathname === `${BOOK}/context` ? { status: 500, body: { detail: "No stored records" } } : undefined));
    open("/p/1552198/positions");
    await heading("The records cannot be shown");
    expect(screen.getByText("No other figures are shown in their place.")).toBeInTheDocument();
    expect(asked()).not.toContain(`${BOOK}/positions`);
  });

  it("says so when a refresh fails, and keeps the date of the stored copy", async () => {
    const context = { ...fixture(`${BOOK}/context`), can_refresh: true, refresh_note: null };
    serve((u) => (u.pathname === `${BOOK}/refresh` ? { status: 502, body: { detail: "The SEC did not answer. The stored records are unchanged." } } : u.pathname === `${BOOK}/context` ? { body: context } : undefined));
    open("/p/1552198/sources/datasets");
    fireEvent.click(await screen.findByRole("button", { name: /Look for new data/ }));
    expect(await screen.findByText(/The SEC did not answer/)).toBeInTheDocument();
    expect(screen.getAllByText(new RegExp(day(context.retrieved_at))).length).toBeGreaterThan(0);
  });

  it("does not offer a refresh that cannot work", async () => {
    serve();
    open("/p/1552198/sources/datasets");
    expect(await screen.findByRole("button", { name: /Look for new data/ })).toBeDisabled();
    expect(screen.getByText(fixture(`${BOOK}/context`).refresh_note)).toBeInTheDocument();
  });
});

describe("evidence", () => {
  it("opens the origin of a headline figure, to the last digit and to the filing", async () => {
    serve();
    open("/p/1552198/overview");
    const f = fixture(`${BOOK}/portfolio`).figures.investments;
    fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${f.label}: ${money(f.value).replace(/[$.]/g, "\\$&")}\\. Reported`) }));
    const panel = within(await screen.findByRole("dialog"));
    expect(panel.getAllByText(exact(f.value, "money")).length).toBeGreaterThan(0);
    expect(panel.getByText(/Stated by the company in its filing/)).toBeInTheDocument();
    expect(panel.getByRole("link", { name: /Open the filing on sec.gov/ })).toHaveAttribute("href", expect.stringMatching(/^https:\/\/www\.sec\.gov\/(ix\?doc=\/)?Archives\/edgar\/data\/1552198\//));
  });

  it("lists what went into a calculated figure", async () => {
    serve();
    open("/p/1552198/overview");
    const f = fixture(`${BOOK}/portfolio`).figures.leverage;
    fireEvent.click(await screen.findByRole("button", { name: new RegExp(`^${f.label}: .* Calculated`) }));
    const panel = within(await screen.findByRole("dialog"));
    expect(panel.getByRole("heading", { name: "What went into it" })).toBeInTheDocument();
    for (const [label] of f.inputs) expect(panel.getByText(label)).toBeInTheDocument();
  });

  it("claims agreement with the filing only when every total agrees", async () => {
    serve();
    open("/p/1552198/overview");
    expect(await screen.findByRole("link", { name: /All 4 totals agree with the filing/ })).toBeInTheDocument();
    cleanup();
    const off = fixture(`${BOOK}/portfolio`);
    off.reconciled = { ...off.reconciled, ok: false, agree: 3, of: 4 };
    serve((u) => (u.pathname === `${BOOK}/portfolio` ? { body: off } : undefined));
    open("/p/1552198/overview");
    expect(await screen.findByRole("link", { name: /3 of 4 totals agree with the filing/ })).toBeInTheDocument();
    expect(screen.queryByText(/All 4 totals/)).toBeNull();
  });

  it("does not claim a comparison with the original documents that was not made", async () => {
    serve();
    open("/p/1552198/sources");
    expect(await screen.findByText(/None of these filings has been compared line by line with its original document yet/)).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole("button", { name: /^\d+ \w+ \d{4}$/ })[0]);
    expect(await screen.findByText(/not done yet/)).toBeInTheDocument();
  });
});

describe("positions", () => {
  const data = fixture(`${BOOK}/positions`), own = data.rows.filter((r: PositionRow) => r.schedule === "own");

  it("shows a missing value as missing, never as zero", async () => {
    serve();
    open("/p/1552198/positions");
    const blank = own.filter((r: PositionRow) => r.fair_value === null);
    expect(blank.length).toBeGreaterThan(0);
    const rows = (await screen.findAllByRole("row")).slice(1);
    expect(rows).toHaveLength(own.length);
    const last = rows.slice(-blank.length);
    for (const r of last) expect(within(r).getAllByRole("cell")[2]).toHaveTextContent("not stated");
    expect(screen.queryByText("$0")).toBeNull();
    expect(screen.getByText(new RegExp(`${blank.length} without a stated value`))).toBeInTheDocument();
  });

  it("keeps the joint venture's loans apart from the lender's own", async () => {
    serve();
    open("/p/1552198/positions");
    fireEvent.click(await screen.findByRole("button", { name: "Joint venture" }));
    expect(screen.getByText(/They are not WhiteHorse's own loans/)).toBeInTheDocument();
    expect(screen.getAllByRole("row").slice(1)).toHaveLength(data.rows.length - own.length);
    expect(where.current).toContain("book=venture");
  });

  it("opens the line as the source states it, with file, line and checksum", async () => {
    serve();
    const path = PATHS.find((p) => /\/1552198\/positions\/\d+$/.test(p))!, record = fixture(path);
    open("/p/1552198/positions");
    const row = own.find((r: PositionRow) => r.id === record.position.id);
    fireEvent.click((await screen.findAllByRole("button", { name: row.name }))[own.filter((r: PositionRow) => r.name === row.name).indexOf(row)]);
    const panel = within(await screen.findByRole("dialog"));
    await panel.findByRole("heading", { name: "What the source says" });
    const cell = record.fields.find((c: { field: string }) => c.field === "fair_value");
    expect(panel.getAllByText(cell.original).length).toBeGreaterThan(0);
    const [s] = record.sources;
    expect(panel.getAllByText(new RegExp(s.dataset)).length).toBeGreaterThan(0);
    expect(panel.getAllByText(new RegExp(s.lines[0].line.toLocaleString("en-US"))).length).toBeGreaterThan(0);
    expect(panel.getByText(new RegExp(s.checksum))).toBeInTheDocument();
  });

  it("puts unknown values last in either direction", () => {
    const row = (id: number, fair_value: number | null) => ({ id, name: `N${id}`, fair_value }) as PositionRow;
    const rows = [row(1, null), row(2, 5), row(3, 9), row(4, null)];
    expect(sortRows(rows, "fair_value", true).map((r) => r.id)).toEqual([3, 2, 1, 4]);
    expect(sortRows(rows, "fair_value", false).map((r) => r.id)).toEqual([2, 3, 1, 4]);
  });
});

describe("exposure", () => {
  it("counts every dollar once", () => {
    const d = fixture(`${BOOK}/exposures`), sum = (k: string) => d.rows.reduce((s: number, r: Record<string, number>) => s + r[k], 0);
    expect(Math.abs(sum("total") - d.total)).toBeLessThan(1);
    expect(Math.abs(sum("direct") + sum("through") - d.total)).toBeLessThan(1);
    expect(d.total).toBe(fixture(`${BOOK}/portfolio`).figures.investments.value);
  });

  it("builds a company's exposure from steps that add up, with the records of each", async () => {
    serve();
    open(`/p/1552198/exposure/${at(both.key)}`);
    await heading(both.name);
    expect(both.steps.length).toBeGreaterThan(1);
    expect(Math.abs(both.steps.reduce((s: number, x: { value: { value: number } }) => s + x.value.value, 0) - both.total.value)).toBeLessThan(1);
    const records = within(screen.getByRole("region", { name: "Records behind the exposure" }));
    expect(records.getAllByRole("listitem")).toHaveLength(both.positions.length);
    fireEvent.click(within(screen.getByRole("region", { name: /step by step/ })).getByRole("button", { name: /Through the joint venture/, pressed: false }));
    const step = both.steps.find((s: { code: string }) => s.code === "venture");
    expect(records.getAllByRole("listitem")).toHaveLength(step.positions.length);
    expect(records.getByText(`${step.certainty}.`)).toBeInTheDocument();
  });

  it("lists a possible match without adding it", async () => {
    serve();
    open(`/p/1552198/exposure/${at(uncertain.key)}`);
    expect(await screen.findByRole("heading", { name: "Not included: possible matches to review" })).toBeInTheDocument();
    const other = uncertain.candidates.issuers[0];
    expect(screen.getByRole("link", { name: other.name })).toBeInTheDocument();
    expect(screen.getAllByText(other.basis).length).toBeGreaterThan(0);
    const own = uncertain.positions.reduce((s: number, p: PositionRow) => s + (p.through ?? p.fair_value ?? 0), 0);
    expect(Math.abs(own - uncertain.total.value)).toBeLessThan(2);
  });
});

describe("relationships", () => {
  const data = (key: string): RData => fixture(PATHS.find((p) => p.startsWith(`${BOOK}/relationships?`) && p.includes(at(key)))!);

  it("draws a possible match differently from a stated holding, and says which is which", async () => {
    serve();
    const { container } = open(`/p/1552198/relationships?focus=${at(uncertain.key)}`);
    await heading(/How is .* connected to WhiteHorse/);
    const links = data(uncertain.key).links, maybe = links.filter((l) => l.basis === "candidate").length;
    expect(maybe).toBeGreaterThan(0);
    expect(container.querySelectorAll(".relcanvas .lk.maybe")).toHaveLength(maybe);
    expect(container.querySelectorAll(".relcanvas .lk:not(.maybe)")).toHaveLength(links.length - maybe);
    fireEvent.click(screen.getByRole("button", { name: "List" }));
    expect(screen.getAllByText("Possible match, not confirmed")).toHaveLength(maybe);
  });

  it("gives the reason for a link beside the graph", async () => {
    serve();
    open(`/p/1552198/relationships?focus=${at(uncertain.key)}`);
    fireEvent.click(await screen.findByRole("button", { name: "List" }));
    fireEvent.click(screen.getAllByText("Possible match, not confirmed")[0]);
    const side = within(screen.getByRole("complementary", { name: "Evidence for this connection" }));
    expect(side.getByText(/Nothing is added together because of this/)).toBeInTheDocument();
    expect(side.getByText(data(uncertain.key).links.find((l) => l.basis === "candidate")!.evidence)).toBeInTheDocument();
  });

  it("puts owners before the entity in view and what it leads to after it", () => {
    const d = data(both.key), { placed } = place(d, null);
    const me = placed.get(d.focus)!;
    for (const l of d.links) {
      if (l.target === d.focus) expect(placed.get(l.source)!.col).toBeLessThan(me.col);
      if (l.source === d.focus) expect(placed.get(l.target)!.col).toBeGreaterThan(me.col);
    }
    const ys = [...placed.values()].map((p) => `${p.col}:${p.y}`);
    expect(new Set(ys).size).toBe(ys.length); // no two boxes on the same spot
  });
});

describe("two dates for everything", () => {
  const all = fixture(`${BOOK}/timeline`);

  it("never shows an event as known before the filing that states it", () => {
    for (const p of recorded("timeline").concat(`${BOOK}/timeline`)) for (const e of fixture(p).events as Event[]) {
      expect(e.available).toBeTruthy();
      if (e.occurred) expect(Date.parse(e.available)).toBeGreaterThanOrEqual(Date.parse(e.occurred));
    }
  });

  it("writes both dates on every row and links the filing", async () => {
    serve();
    open("/p/1552198/timeline?company=all");
    await heading("When was it known?");
    expect((await screen.findAllByText("became public")).length).toBeGreaterThan(1);
    expect(screen.getAllByRole("link", { name: /10-[QK]/ })[0]).toHaveAttribute("href", expect.stringMatching(/^https:\/\/www\.sec\.gov\//));
    expect(screen.getByText(new RegExp(`${all.lag.median} days after it ends`))).toBeInTheDocument();
  });

  it("says when a date is not stated instead of guessing one", async () => {
    serve();
    open(`/p/1552198/timeline?company=${at(both.key)}`);
    await heading(both.name);
    const open_dates = (fixture(recorded("timeline").find((p) => p.includes(at(both.key)))!).events as Event[]).filter((e) => !e.occurred);
    if (open_dates.length) expect((await screen.findAllByText("Date not stated")).length).toBeGreaterThan(0);
  });

  it("asks for everything as it was known on the chosen day", async () => {
    serve();
    open("/p/1552198/overview?period=2026-06-30");
    await heading("Where to look first");
    fireEvent.click(screen.getByRole("button", { name: /As known today/ }));
    fireEvent.change(screen.getByLabelText("Date"), { target: { value: "2025-06-01" } });
    calls.length = 0;
    fireEvent.click(screen.getByRole("button", { name: "Show that day" }));
    expect(await screen.findByText(/You see only what had been published by/)).toHaveTextContent("1 Jun 2025");
    await waitFor(() => expect(asked()).toContain(`${BOOK}/portfolio`));
    for (const c of calls.filter((x) => x.url.pathname.startsWith(`${BOOK}/`))) expect(c.url.searchParams.get("known")).toBe("2025-06-01");
    expect(where.current).not.toContain("period="); // that period may not have been public yet
  });

  it("explains a day before the first filing", async () => {
    serve((u) => (u.pathname === `${BOOK}/context` ? { status: 404, body: { detail: "Nothing about this company had been published by 2020-01-01" } } : undefined));
    open("/p/1552198/overview?known=2020-01-01");
    await heading("Nothing was public yet");
    expect(screen.getByRole("button", { name: "Show what is known today" })).toBeInTheDocument();
  });

  it("carries the chosen period from page to page", async () => {
    serve();
    open("/p/1552198/overview");
    await heading("Where to look first");
    fireEvent.click(screen.getByRole("button", { name: /Reporting period/ }));
    const second = fixture(`${BOOK}/context`).periods[1].period;
    fireEvent.click(screen.getByRole("option", { name: new RegExp(day(second)) }));
    expect(where.current).toBe(`/p/1552198/overview?period=${second}`);
    fireEvent.click(nav().getByRole("link", { name: "Exposure" }));
    await heading("Exposure by company");
    expect(where.current).toBe(`/p/1552198/exposure?period=${second}`);
    expect(calls[calls.length - 1].url.searchParams.get("period")).toBe(second);
  });

  it("joins the same change on several lines of one filing", () => {
    const e = (positions: number[], text: string, accession = "a"): Event => ({ kind: "terms", title: "Spread changed", occurred: null, occurred_label: "Between", available: "2026-01-02", basis: "", accession, url: "", text, positions });
    const out = merge([e([1], "Acme First Lien Loan"), e([2], "Acme Revolver"), e([3], "Acme Term Loan", "b")], "Acme");
    expect(out.map((x) => x.positions)).toEqual([[1, 2], [3]]);
    expect(out[0].text).toBe("First Lien Loan, Revolver");
    expect(byFiling(out).map((g) => g.accession)).toEqual(["a", "b"]);
    expect(prose("from 2026-01-02 on")).toBe("from 2 Jan 2026 on");
  });
});

describe("what if", () => {
  const period = fixture(`${BOOK}/context`).latest.period;

  it("starts from the reported record and assumes nothing", async () => {
    serve();
    open("/p/1552198/scenarios");
    expect(await screen.findByText(/Nothing is assumed yet/)).toBeInTheDocument();
    const sent = calls.filter((c) => c.url.pathname === `${BOOK}/scenario`);
    expect(sent[sent.length - 1].body).toEqual({ period, markdown: {}, venture: true, rate_shift: 0 });
  });

  it("sends the chosen assumptions and marks the answer as modelled", async () => {
    serve();
    open("/p/1552198/scenarios");
    await screen.findByText(/Nothing is assumed yet/);
    fireEvent.click(screen.getByRole("button", { name: "Every loan 5% lower" }));
    const d = fixture(`${BOOK}/scenario#loans`);
    const change = await screen.findByRole("button", { name: new RegExp(`${money(d.result.change.value, { sign: true }).replace(/[$.]/g, "\\$&")}\\. Modelled`) });
    expect(calls.filter((c) => c.url.pathname === `${BOOK}/scenario`).pop()!.body.markdown).toEqual({ first_lien: 0.05, second_lien: 0.05, junior: 0.05 });
    fireEvent.click(change);
    expect(within(await screen.findByRole("dialog")).getByText(/Follows from assumptions you chose; not an observation/)).toBeInTheDocument();
    const baseline = d.baseline.net_assets;
    expect(baseline.kind).toBe("reported");
    expect(Math.abs(baseline.value + d.result.change.value - d.result.net_assets.value)).toBeLessThan(1);
  });

  it("claims no probability and no expected loss", async () => {
    serve();
    open("/p/1552198/scenarios");
    await screen.findByText(/It is not a forecast and carries no probability/);
    expect(document.body.textContent).not.toMatch(/probability of default|expected loss|\bPD\b|\bLGD\b/i);
  });

  it("sends only what is assumed", () => {
    expect(body({ ...NONE, kinds: { first_lien: 0.1, equity: 0 }, industry: "Software", industryCut: 0, dueCut: 0.2, due: "2027-09-30" }, "2026-09-30"))
      .toEqual({ period: "2026-09-30", markdown: { first_lien: 0.1 }, venture: true, rate_shift: 0, due_before: "2027-09-30", due_markdown: 0.2 });
  });
});

describe("how values are written", () => {
  it("writes dollars, shares and gaps", () => {
    expect(money(569_073_000)).toBe("$569.1m");
    expect(money(-31_400_000)).toBe("−$31.4m");
    expect(money(999_600)).toBe("$1.0m");
    expect(money(0)).toBe("$0");
    expect(money(null)).toBe("not stated");
    expect(pct(null)).toBe("not stated");
    expect(pct(-0.123)).toBe("−12.3%");
    expect(exact(569_073_000, "money")).toBe("$569,073,000");
  });

  it("separates the instrument from the company", () => {
    const p = (identifier: string, name: string) => instrumentOf({ identifier, name, instrument: null });
    expect(p("Acme, LLC First Lien Secured Term Loan", "Acme, LLC")).toBe("First Lien Secured Term Loan");
    expect(p("Acme, LLC", "Acme, LLC")).toBe("Acme, LLC");
  });
});

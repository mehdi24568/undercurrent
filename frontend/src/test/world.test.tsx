// Everything around the portfolios: markets, lenders, borrowers, imports, tables and settings, against recorded answers.
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { money, pct, setCurrency } from "../book/model";
import { typed } from "../imports/Import";
import { cell } from "../imports/Tables";
import { level, rebase, startOf } from "../markets/Markets";
import { calls, fixture, open, serve, where } from "./server";

beforeEach(() => { window.localStorage.clear(); setCurrency("USD"); });
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const title = (name: RegExp | string) => screen.findByRole("heading", { name, level: 1 });
const sent = (method: string, path: string) => calls.filter((c) => c.method === method && c.url.pathname === path);
const last = (method: string, path: string) => { const all = sent(method, path); return all[all.length - 1]; };
const names = () => [...document.querySelectorAll("tbody .rowname")].map((x) => x.textContent);
const done = (kind: string, result = {}) => ({ id: "j1", kind, title: kind, status: "done", step: "", done: 1, of: 1, result, error: "" });

describe("markets", () => {
  const data = fixture("/api/markets"), of = (id: string) => data.series.find((s: { id: string }) => s.id === id);

  it("shows the last published value, its day and its publisher", async () => {
    serve();
    open("/markets");
    const main = within(await screen.findByRole("region", { name: of("spy").label }));
    expect(main.getByText(level(of("spy").value, "USD"), { selector: "b" })).toBeInTheDocument();
    expect(main.getByText(/Net asset value/)).toHaveTextContent(/Not the index level/);
    expect(main.getByRole("link", { name: /State Street/ })).toHaveAttribute("href", expect.stringMatching(/^https:\/\/www\.ssga\.com\//));
    for (const g of data.groups) expect(screen.getByRole("columnheader", { name: g.label })).toBeInTheDocument();
  });

  it("puts the choice into the address, and compares two prices from a common day", async () => {
    serve();
    open("/markets");
    await screen.findByRole("region", { name: of("spy").label });
    fireEvent.change(screen.getByLabelText("Compare with"), { target: { value: "dia" } });
    expect(where.current).toBe("/markets?vs=dia");
    expect(await screen.findByRole("img", { name: /change since the first day/ })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: of("sofr").label }));
    expect(where.current).toBe("/markets?s=sofr");
    expect(screen.queryByLabelText("Compare with")).toBeNull(); // a rate is not compared with a price
  });

  it("offers to read the sources when nothing is stored, and tells which one failed", async () => {
    const empty = { ...data, series: data.series.map((s: object) => ({ ...s, value: undefined, at: undefined })), checked: null };
    serve((u, i) => (u.pathname === "/api/markets" ? { body: empty } : i?.method === "POST" ? { body: done("markets") } : undefined));
    open("/markets");
    fireEvent.click(await screen.findByRole("button", { name: "Read the markets now" }));
    await waitFor(() => expect(sent("POST", "/api/markets/refresh")).toHaveLength(1));
    expect(sent("POST", "/api/markets/refresh")[0].headers.get("X-Undercurrent")).toBe("1");
    cleanup();
    serve((u) => (u.pathname === "/api/markets" ? { body: { ...data, failed: [{ id: "spy", message: "No answer", checked: null, read: "2026-12-24T00:00:00Z" }] } } : undefined));
    open("/markets");
    expect(await screen.findByText(/Not read last time/)).toBeInTheDocument();
    expect(document.body).toHaveTextContent("No answer; the values of 24 Dec 2026 are kept");
  });

  it("counts ranges back from the last published day and rebases on the first common one", () => {
    expect([startOf("1m", "2026-03-31"), startOf("ytd", "2026-12-24"), startOf("1y", "2028-02-29"), startOf("max", "2026-12-24")]).toEqual(["2026-02-28", "2025-12-31", "2027-02-28", ""]);
    expect(rebase([["2026-01-01", 90], ["2026-01-02", 100], ["2026-01-03", 110]], [["2026-01-02", 50], ["2026-01-03", 40]]).map((l) => l.map((p) => Number(p[1].toFixed(6))))).toEqual([[0, 0.1], [0, -0.2]]);
    expect([level(739.85, "USD"), level(4.356, "%"), level(1.0677, "rate"), level(null, "USD")]).toEqual(["$739.85", "4.36%", "1.0677", "—"]);
  });

  it("lists the companies of the S&P 500, by weight, by sector and by name", async () => {
    const m = fixture("/api/markets/members");
    serve();
    open("/markets/companies");
    await title("S&P 500 companies");
    await waitFor(() => expect(names()[0]).toBe(m.rows[0].name));
    fireEvent.change(screen.getByLabelText("Filter companies"), { target: { value: "msft" } });
    expect(names()).toEqual(["MICROSOFT CORP"]);
    fireEvent.change(screen.getByLabelText("Filter companies"), { target: { value: "" } });
    const sector = m.sectors[1].sector;
    fireEvent.click(within(screen.getByRole("region", { name: "Weight of each sector" })).getByRole("button", { name: new RegExp(`^${sector}`) }));
    expect(names()).toEqual(m.rows.filter((r: { sector: string }) => r.sector === sector).map((r: { name: string }) => r.name).slice(0, 50));
    expect(document.body).toHaveTextContent("calculated, not quoted");
  });

  it("asks for live trades, stops when paused, and adds only shares that are traded there", async () => {
    const live = fixture("/api/markets/live"), free = fixture("/api/markets/live/listed").tickers.find((t: string) => !live.rows.some((r: { ticker: string }) => r.ticker === t));
    serve((_, i) => (i?.method === "PUT" ? { body: {} } : undefined));
    open("/markets/live");
    await title("Live prices");
    await waitFor(() => expect(names()).toEqual(live.rows.map((r: { label: string }) => r.label)));
    expect(document.body).toHaveTextContent("are not its price there");
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    expect(screen.getByRole("button", { name: "Continue" })).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(screen.getByRole("button", { name: "Add a share" }));
    const box = await screen.findByLabelText("Ticker"), add = screen.getByRole("button", { name: "Add" });
    await screen.findByText(/to choose from/);
    fireEvent.change(box, { target: { value: "zzzz" } });
    expect(screen.getByText("ZZZZ is not traded as a token on Kraken")).toBeInTheDocument();
    expect(add).toBeDisabled();
    fireEvent.change(box, { target: { value: free.toLowerCase() } });
    fireEvent.click(add);
    await waitFor(() => expect(sent("PUT", "/api/markets/live/watch")).toHaveLength(1));
    expect(sent("PUT", "/api/markets/live/watch")[0].body.tickers).toEqual([...live.rows.filter((r: { added: boolean }) => r.added).map((r: { ticker: string }) => r.ticker), free]);
  });

  it("shows the token contracts at their block, with what is not known", async () => {
    const d = fixture("/api/markets/onchain");
    serve((_, i) => (i?.method === "POST" ? { body: { ...d, recorded: false, block: { ...d.block, number: d.block.number + 5 } } } : undefined));
    open("/markets/onchain");
    await title("Funds on a blockchain");
    expect((await screen.findAllByRole("heading", { level: 2 })).map((h) => h.textContent)).toEqual(d.tokens.map((t: { name: string }) => t.name));
    fireEvent.click(screen.getByRole("button", { name: "Read now" }));
    expect(await screen.findByText(new RegExp(`block ${(d.block.number + 5).toLocaleString("en-US")}`))).toBeInTheDocument();
  });
});

describe("lenders and borrowers", () => {
  const lenders = fixture("/api/lenders").rows as { cik: string; short: string; status: string; fair_value: number }[];

  it("lists every lender with the result of its check, and opens one as a portfolio", async () => {
    const pick = lenders.find((r) => r.status === "agrees")!;
    serve((u, i) => (i?.method === "POST" && u.pathname === "/api/portfolios" ? { body: { ...fixture("/api/state").portfolios[0] } } : undefined));
    open("/lenders");
    await title("Lenders");
    await waitFor(() => expect(names()).toEqual([...lenders].sort((a, b) => (b.fair_value || 0) - (a.fair_value || 0)).map((r) => r.short)));
    expect(screen.getAllByText("Agrees with the stated total")).toHaveLength(lenders.filter((r) => r.status === "agrees").length);
    fireEvent.change(screen.getByLabelText("Filter lenders"), { target: { value: pick.short } });
    fireEvent.click(within(screen.getByRole("row", { name: new RegExp(pick.short) })).getByRole("button", { name: "Open" }));
    await title("Where to look first");
    expect(sent("POST", "/api/portfolios")[0].body).toEqual({ cik: pick.cik });
    expect(where.current).toBe("/p/1552198/overview");
  });

  it("leads to the settings when a newer month needs a contact", async () => {
    serve((_, i) => (i?.method === "POST" ? { status: 409, body: { detail: "The SEC asks for a contact. Enter one in Settings." } } : undefined));
    open("/lenders");
    await title("Lenders");
    fireEvent.click(await screen.findByRole("button", { name: "Look for a newer month" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("The SEC asks for a contact");
    expect(screen.getByRole("link", { name: "Open Settings" })).toHaveAttribute("href", "/settings");
  });

  it("compares what several lenders say about one company", async () => {
    const list = fixture("/api/borrowers?q=&sort=lenders&limit=80"), top = list.rows[0], one = fixture(`/api/borrowers/${top.key}`);
    serve((u) => (u.search.includes("sort=spread") ? { body: { total: 1, rows: [list.rows[1]] } } : undefined));
    open("/borrowers");
    fireEvent.click(await screen.findByRole("link", { name: top.name }));
    await title(top.name);
    const lines = screen.getAllByRole("row").slice(1);
    expect(lines).toHaveLength(one.held.length);
    expect(lines[0]).toHaveTextContent(money(one.held[0].fair_value));
    expect(lines[0]).toHaveTextContent(pct(one.held[0].mark));
    expect(document.body).toHaveTextContent("Matched by printed name only");
    fireEvent.click(screen.getByRole("link", { name: "All borrowers" }));
    fireEvent.click(await screen.findByRole("button", { name: "Widest disagreement" }));
    await waitFor(() => expect(names()).toEqual([list.rows[1].name]));
    expect(where.current).toBe("/borrowers?sort=spread");
  });
});

describe("importing", () => {
  const give = (name: string) => fireEvent.change(screen.getByLabelText("File to import"), { target: { files: [new File(["x"], name)] } });
  const button = (name: string) => screen.getByRole("button", { name });

  it("shows a loan book as it was understood and stores it only with a date", async () => {
    const look = fixture("/api/files/look#loans.csv"), report = fixture("/api/files/commit#loans.csv");
    serve();
    open("/import");
    await title("Import your data");
    give("loans.csv");
    await title("loans.csv");
    await waitFor(() => expect((screen.getByLabelText(/Company or borrower/) as HTMLSelectElement).selectedOptions[0].text).toBe("Borrower"));
    expect((within(screen.getByRole("region", { name: "Which column is what" })).getByLabelText(/^Value/) as HTMLSelectElement).selectedOptions[0].text).toBe("Fair value");
    expect(screen.getByRole("region", { name: "How the table was read" })).toHaveTextContent(/"Maturity": read as day\/month\/year, the first is \d+ \w+ \d{4}\. "Cost", "Fair value": decimal comma\./);
    expect(button("Import as a portfolio")).toBeDisabled();
    expect(screen.getByText("Give the date of this balance.")).toBeInTheDocument();
    expect(sent("POST", "/api/files/commit")).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("Balance date"), { target: { value: "2026-09-30" } });
    expect(screen.getByText("Give the currency of the amounts.")).toBeInTheDocument(); // the file names none, so none is assumed
    fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "eur" } });
    fireEvent.click(button("Import as a portfolio"));
    await title("Example loans is ready");
    expect(sent("POST", "/api/files/commit")[0].body).toMatchObject({ destination: "portfolio", roles: look.roles, as_of: "2026-09-30", currency: "EUR", scale: 1, into: null, stated_total: null });
    expect(screen.getAllByText(/agrees with the total in the file/)).toHaveLength(report.checks.length);
    expect(document.body).toHaveTextContent("1 line left out: totals and subtotals");
    expect(screen.getByRole("link", { name: "Open the portfolio" })).toHaveAttribute("href", `/p/${report.portfolio.id}/overview`);
  });

  it("does not call a total different when the file states none", async () => {
    const report = fixture("/api/files/commit#loans.csv"), none = { ...report, checks: report.checks.map((c: object) => ({ ...c, status: "not_reported", reported: null, against: "" })) };
    serve((u) => (u.pathname === "/api/files/commit" ? { body: none } : undefined));
    open("/import");
    await title("Import your data");
    give("loans.csv");
    fireEvent.change(await screen.findByLabelText("Balance date"), { target: { value: "2026-09-30" } });
    fireEvent.change(screen.getByLabelText("Currency"), { target: { value: "eur" } });
    fireEvent.click(button("Import as a portfolio"));
    await title("Example loans is ready");
    expect(screen.getAllByText(/could not be checked/)).toHaveLength(2);
    expect(document.body).toHaveTextContent("The file states no total.");
    expect(document.body).not.toHaveTextContent("differs");
  });

  it("asks when a column can be read in two ways, and reads again with the answer", async () => {
    const look = { ...fixture("/api/files/look#prices.csv"), ask: [{ column: "Day", what: "date", text: "03/04/2026 can be 3 April or 4 March." }] };
    serve((u, i) => (u.pathname === "/api/files/look" && JSON.parse(String(i?.body)).reading.day_first === null ? { body: look } : undefined));
    open("/import");
    await title("Import your data");
    give("prices.csv");
    fireEvent.click(await screen.findByRole("button", { name: "Day first" }));
    await waitFor(() => expect(screen.queryByText(/can be 3 April/)).toBeNull());
    expect(last("POST", "/api/files/look").body.reading).toMatchObject({ day_first: true });
    fireEvent.click(button("Import the table"));
    await title("Example prices is ready");
    expect(document.body).toHaveTextContent("4 lines stored");
    expect(screen.getByRole("link", { name: "Open the table" })).toHaveAttribute("href", "/tables/example-prices");
  });

  it("takes a web address or a copied table, and repeats the server's reason when it cannot", async () => {
    serve((u) => (u.pathname === "/api/files/link" ? { status: 422, body: { detail: "The address answered with status 404." } } : u.pathname === "/api/files" ? { body: fixture("/api/files#prices.csv") } : undefined));
    open("/import");
    await title("Import your data");
    fireEvent.click(button("Holdings of the S&P 500 fund"));
    fireEvent.click(button("Fetch"));
    expect(await screen.findByRole("alert")).toHaveTextContent("The address answered with status 404.");
    expect(sent("POST", "/api/files/link")[0].body.url).toMatch(/^https:\/\/www\.ssga\.com\/.*spy\.xlsx$/);
    fireEvent.change(screen.getByLabelText("Copied table"), { target: { value: "Day\tClose\n2026-09-28\t101.5" } });
    fireEvent.click(button("Use this table"));
    await title("prices.csv");
    expect((sent("POST", "/api/files")[0].form!.get("file") as File).name).toBe("pasted.txt");
  });

  it("adds another date to a portfolio that was imported, in its currency", async () => {
    serve();
    open("/import?into=f-example-loans");
    await title("Another date for Example loans");
    give("loans.csv");
    fireEvent.change(await screen.findByLabelText("Balance date"), { target: { value: "2026-06-30" } });
    expect(screen.getByLabelText("Currency")).toBeDisabled();
    expect(screen.queryByRole("radio")).toBeNull();
    fireEvent.click(button("Add to Example loans"));
    await waitFor(() => expect(sent("POST", "/api/files/commit")[0]?.body).toMatchObject({ into: "f-example-loans", currency: "EUR", as_of: "2026-06-30" }));
  });

  it("understands typed amounts in either notation", () => {
    expect(["1,250,000.5", "1.250.000,50", "1 250 000,50", "1,250", "12,5", "1.5", "€ 3.400.000", "", "none"].map(typed)).toEqual([1250000.5, 1250000.5, 1250000.5, 1250, 12.5, 1.5, 3400000, null, null]);
  });
});

describe("tables", () => {
  it("draws, sorts and filters an imported table on the server, and removes it only after asking", async () => {
    serve((_, i) => (i?.method === "DELETE" ? { body: {} } : undefined));
    open("/tables");
    fireEvent.click(await screen.findByRole("link", { name: "Example prices" }));
    await title("Example prices");
    expect(await screen.findByRole("img", { name: /Example prices over time/ })).toBeInTheDocument();
    const lines = within(screen.getByRole("region", { name: "Lines" }));
    expect((await lines.findAllByRole("row"))[1]).toHaveTextContent("28 Sep 2026101.52,000");
    fireEvent.click(lines.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(last("POST", "/api/tables/example-prices/rows").body).toMatchObject({ sort: "c1", down: true }));
    fireEvent.click(lines.getByRole("button", { name: "Filter" }));
    fireEvent.change(lines.getByLabelText("Column"), { target: { value: "c1" } });
    fireEvent.change(lines.getByLabelText("Value"), { target: { value: "100" } });
    fireEvent.click(lines.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(last("POST", "/api/tables/example-prices/rows").body.filters).toEqual([{ column: "c1", op: "ge", value: "100" }]));
    fireEvent.click(screen.getByRole("button", { name: "Remove" }));
    const ask = within(screen.getByRole("dialog", { name: "Remove Example prices?" }));
    expect(sent("DELETE", "/api/tables/example-prices")).toHaveLength(0);
    fireEvent.click(ask.getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(where.current).toBe("/tables"));
    expect(sent("DELETE", "/api/tables/example-prices")).toHaveLength(1);
  });

  it("writes cells the way their column means them", () => {
    expect([cell(2026, { type: "number", name: "Year" }), cell(2000, { type: "number", name: "Volume", low: 1800, high: 2600 }), cell(1999, { type: "number", name: "Jahrgang", low: 1950, high: 2026 }), cell(1234567.891, { type: "number", name: "Volume" }), cell(0.0425, { type: "number", name: "Rate", percent: true }), cell("2026-09-30", { type: "date", name: "Day" }), cell(null, { type: "text", name: "x" })])
      .toEqual(["2026", "2,000", "1999", "1,234,567.891", "4.25%", "30 Sep 2026", ""]);
  });
});

describe("settings", () => {
  it("saves the contact for the SEC and says who receives it", async () => {
    serve((_, i) => (i?.method === "PUT" ? { body: { ...fixture("/api/settings"), ...JSON.parse(String(i.body)) } } : undefined));
    open("/settings");
    await title("Settings");
    expect(await screen.findByText(/to nobody else/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Contact for the SEC"), { target: { value: "Example desk@example.org" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Saved");
    expect(sent("PUT", "/api/settings")[0].body).toEqual({ sec_contact: "Example desk@example.org" });
    fireEvent.click(screen.getByLabelText("Read by itself"));
    await waitFor(() => expect(last("PUT", "/api/settings").body).toEqual({ markets_auto: false }));
  });

  it("removes a portfolio only after asking, and offers the data folder only in the desktop application", async () => {
    serve((_, i) => (i?.method === "DELETE" ? { body: {} } : undefined));
    open("/settings");
    fireEvent.click(await screen.findByRole("button", { name: "Remove Example loans" }));
    const ask = within(screen.getByRole("dialog"));
    expect(ask.getByText(/This cannot be undone/)).toBeInTheDocument();
    fireEvent.click(ask.getByRole("button", { name: "Keep it" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    expect(screen.queryByRole("button", { name: "Open" })).toBeNull();
  });
});

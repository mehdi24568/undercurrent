import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { money } from "../lib/format";
import { calls, fixture, open, serve, where } from "./server";

beforeEach(() => {
  window.sessionStorage.clear();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const heading = (name: RegExp) => screen.findByRole("heading", { level: 1, name });
const lastCall = (path: string) => calls.filter((c) => c.url.pathname === path).slice(-1)[0];

describe("signing in and moving around", () => {
  it("signs in with a persona and lands on the overview", async () => {
    serve("analyst");
    open("/overview", null);
    fireEvent.click(await screen.findByRole("button", { name: /Rowan Ellery/ }));
    await heading(/where to look first/i);
    expect(calls.find((c) => c.url.pathname === "/api/auth/login")!.body).toMatchObject({ username: "analyst" });
  });

  it("opens each area from the side menu", async () => {
    serve("analyst");
    open("/overview");
    await heading(/where to look first/i);
    const nav = screen.getByRole("navigation", { name: "Primary" });
    // The pages of an area appear once the area is open.
    expect(within(nav).queryByRole("link", { name: "Ledger" })).toBeNull();
    for (const [area, link, title, path] of [["Exposure", "Ledger", /Every exposure/, "/exposure"], ["Analysis", "Models", /How good are the models/, "/models"], ["Exposure", "Cross-market", /Tokenised assets/, "/cross-market"], ["Analysis", "Scenario studio", /What a bad year does/, "/scenarios"]] as const) {
      fireEvent.click(within(nav).getByRole("link", { name: area }));
      fireEvent.click(await within(nav).findByRole("link", { name: link }));
      await heading(title);
      expect(where.current).toBe(path);
    }
  });

  it("keeps old addresses working and says when a page does not exist", async () => {
    serve("analyst");
    open("/chart?node=G1");
    await screen.findByText("If it failed");
    expect(where.current).toBe("/network?node=G1");
    cleanup();
    open("/nowhere");
    await heading(/Not found/);
  });

  it("keeps the menu usable when one page fails to draw", async () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => undefined);
    serve("analyst", (u) => (u.pathname === "/api/cross-market" ? { body: { book: null } } : undefined));
    open("/cross-market");
    await heading(/This page could not be drawn/);
    fireEvent.click(within(screen.getByRole("navigation", { name: "Primary" })).getByRole("link", { name: "Ledger" }));
    await heading(/Every exposure/);
    quiet.mockRestore();
  });

  it("returns to the sign-in page when the session has ended", async () => {
    serve("analyst", (u) => (u.pathname === "/api/ledger" ? { status: 401, body: { detail: "Session expired" } } : undefined));
    open("/exposure");
    await screen.findByRole("button", { name: /Rowan Ellery/ });
  });
});

describe("exposure ledger", () => {
  it("shows the totals and records it received", async () => {
    serve("viewer");
    open("/exposure");
    const d = fixture("/api/ledger");
    for (const r of d.rows.slice(0, 3)) expect((await screen.findAllByRole("button", { name: r.reference })).length).toBeGreaterThan(0);
    expect(screen.getAllByText(money(d.totals.ead)).length).toBeGreaterThan(0);
    expect(screen.getByText("✓ source + adjustments")).toBeInTheDocument();
  });

  it("says so when the records do not add up", async () => {
    serve("viewer", (u) => {
      if (u.pathname !== "/api/ledger") return undefined;
      const body = fixture("/api/ledger");
      body.totals.difference = 12.5;
      return { body };
    });
    open("/exposure");
    await screen.findByText("✗ off by 12.5m");
    expect(screen.queryByText("✓ source + adjustments")).toBeNull();
  });

  it("sends the chosen filters to the server, keeps them in the address and clears them", async () => {
    serve("analyst");
    open("/exposure");
    const status = await screen.findByLabelText("Any status");
    await waitFor(() => expect(within(status).getAllByRole("option").length).toBeGreaterThan(1));
    fireEvent.change(status, { target: { value: "break" } });
    await waitFor(() => expect(lastCall("/api/ledger").url.searchParams.get("status")).toBe("break"));
    expect(where.current).toContain("status=break");
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    await waitFor(() => expect(where.current).toBe("/exposure"));
  });

  it("exports exactly the filtered view", async () => {
    serve("analyst", (u) => (u.searchParams.get("fmt") === "csv" ? { body: "reference,ead\nFAC-1,1.0\n" } : undefined));
    const files: string[] = [];
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:test", revokeObjectURL: () => undefined }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { files.push(this.download); });
    open("/exposure?status=break&currency=EUR");
    await screen.findByText("✓ source + adjustments");
    fireEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
    await waitFor(() => expect(files).toEqual([`exposure-ledger-${fixture("/api/ledger").period}.csv`]));
    const p = lastCall("/api/ledger").url.searchParams;
    expect([p.get("fmt"), p.get("status"), p.get("currency")]).toEqual(["csv", "break", "EUR"]);
    click.mockRestore();
  });

  it("reports a failed export instead of saving a broken file", async () => {
    serve("analyst", (u) => (u.searchParams.get("fmt") === "csv" ? { status: 500, body: { detail: "boom" } } : undefined));
    open("/exposure");
    await screen.findByText("✓ source + adjustments");
    fireEvent.click(screen.getByRole("button", { name: /Export CSV/ }));
    await screen.findByText(/Export failed \(500/);
  });

  it("opens a record and shows its source file and checksum", async () => {
    serve("viewer");
    open("/exposure");
    const row = fixture("/api/ledger").rows[0];
    fireEvent.click((await screen.findAllByRole("button", { name: row.reference }))[0]);
    const drawer = await screen.findByRole("dialog");
    const doc = fixture("/api/ledger/line").steps.find((s: any) => s.key === "record").document;
    await within(drawer).findByText(doc.path);
    expect(within(drawer).getByText(/SHA-256/)).toBeInTheDocument();
  });

  it("explains an error and recovers when tried again", async () => {
    let down = true;
    serve("viewer", (u) => (u.pathname === "/api/ledger" && down ? { status: 503, body: { detail: "The analytics are being rebuilt" } } : undefined));
    open("/exposure");
    await screen.findByText(/The analytics are being rebuilt/);
    down = false;
    fireEvent.click(screen.getByRole("button", { name: /again|retry/i }));
    await screen.findByText("✓ source + adjustments");
  });

  it("has an empty state", async () => {
    serve("viewer", (u) => (u.pathname === "/api/ledger" ? { body: { ...fixture("/api/ledger"), rows: [] } } : undefined));
    open("/exposure?q=nothing");
    await screen.findByText("No records match");
  });
});

describe("network", () => {
  it("finds a company, shows its links and points to the evidence", async () => {
    serve("analyst");
    open("/network");
    const book = fixture("/api/network/book");
    const me = book.nodes.find((n: any) => n.id === "G1");
    fireEvent.change(await screen.findByLabelText("Find on the map"), { target: { value: me.label.slice(0, 6) } });
    fireEvent.click(await screen.findByRole("button", { name: me.label }));
    await screen.findByText("If it failed");
    expect(where.current).toBe("/network?node=G1");
    expect(screen.getByRole("link", { name: "Evidence" })).toHaveAttribute("href", "/entities?node=G1");
    expect(screen.getAllByText(money(me.total_ead)).length).toBeGreaterThan(0);
  });
});

describe("scenario studio", () => {
  it("shows simulated losses with their sampling error and the assumptions", async () => {
    serve("analyst");
    open("/scenarios?key=severe_global");
    const r = fixture("/api/scenarios/severe_global/latest");
    const x = r.portfolio_stressed.with_contagion;
    expect((await screen.findAllByText(money(x.es_99))).length).toBeGreaterThan(0);
    expect(screen.getAllByText(new RegExp(`± ${money(1.96 * x.es_99_se)}`)).length).toBeGreaterThan(0);
    expect(screen.getByText(/They do not cover errors in PDs/)).toBeInTheDocument();
    for (const a of r.stress.assumptions) expect(screen.getByText(a)).toBeInTheDocument();
  });

  it("repeats a run and reports whether the results are identical", async () => {
    serve("analyst", (u) => (u.pathname.endsWith("/reproduce") ? { body: { identical: false, same_data: true, checks: [{ measure: "Expected loss", stored: 10, rerun: 11, difference: 1 }] } } : undefined));
    open("/scenarios?key=severe_global");
    fireEvent.click(await screen.findByRole("button", { name: "Run it again and compare" }));
    await screen.findByText("The results differ.");
  });

  it("does not offer to run anything to a read-only user", async () => {
    serve("viewer");
    open("/scenarios?key=severe_global");
    await screen.findByText(/They do not cover errors in PDs/);
    expect(screen.queryByRole("button", { name: /Design a scenario|Run again|Run scenario/ })).toBeNull();
  });
});

describe("models", () => {
  it("states that a simpler model ranks better on the test", async () => {
    serve("viewer");
    open("/models");
    const m = fixture("/api/models").evaluation.models;
    expect(m.lr_full.auc).toBeGreaterThan(m.hazard_gbm_full.auc);
    await screen.findByText("The champion is not the best ranker on this test.");
    expect(screen.getAllByText(m.hazard_gbm_full.auc.toFixed(3)).length).toBeGreaterThan(0);
  });

  it("does not present results of an earlier version as current", async () => {
    serve("viewer", (u) => (u.pathname === "/api/models" ? { body: { ...fixture("/api/models"), outdated: true, evaluation: { version: "old" } } } : undefined));
    open("/models");
    await heading(/needs to run again/);
    expect(screen.queryByText("Test AUC (champion)")).toBeNull();
  });

  it("recomputes nothing: the confusion matrix is the recorded one", async () => {
    serve("viewer");
    open("/models");
    const c = fixture("/api/models").evaluation.operational.confusion;
    const table = await screen.findByRole("table", { name: "Confusion matrix" });
    expect(within(table).getByText("caught").parentElement).toHaveTextContent(String(c.pd_ge_5pct.tp));
    fireEvent.click(screen.getByRole("button", { name: "PD ≥ 20%" }));
    expect(within(table).getByText("caught").parentElement).toHaveTextContent(String(c.pd_ge_20pct.tp));
  });
});

describe("settings", () => {
  const diagnostics = { version: "0.3.0", python: "3.12", database: "sqlite", schema_version: 3, model_version: "m1", analytics_at: "2026-11-20T10:00:00", analytics_stale: true, as_of: "2026Q3", knowledge_date: "2026-11-20", generator_version: "2.0.0" };
  const ai = { config: { provider: "none" }, ollama: { running: false, models: [], setup: [] }, status: { mode: "deterministic", note: "" }, principles: [] };

  it("lets an administrator run outdated analytics again and reports when it is done", async () => {
    let status = "idle";
    serve("admin", (u, init) => {
      if (u.pathname === "/api/admin/diagnostics") return { body: { ...diagnostics, analytics_stale: status !== "done" } };
      if (u.pathname === "/api/settings/ai") return { body: ai };
      if (u.pathname === "/api/admin/backups") return { body: { backups: [], directory: "data" } };
      if (u.pathname === "/api/admin/reanalyze") {
        if (init?.method === "POST") { status = "running"; return { body: { status: "started" } }; }
        const body = { status };
        if (status === "running") status = "done";
        return { body };
      }
      return undefined;
    });
    open("/settings");
    await screen.findByText(/Exposure is current/);
    fireEvent.click(screen.getByRole("button", { name: "Re-run analytics" }));
    await screen.findByText(/calculated again/);
    await screen.findByText(/All pages show the new results/, {}, { timeout: 8000 });
    await waitFor(() => expect(screen.queryByText(/Exposure is current/)).toBeNull());
  }, 15000);

  it("shows neither the button nor file locations to other users", async () => {
    serve("viewer", (u) => (u.pathname === "/api/admin/diagnostics" ? { body: diagnostics } : u.pathname === "/api/settings/ai" ? { body: ai } : u.pathname === "/api/admin/reanalyze" ? { body: { status: "idle" } } : undefined));
    open("/settings");
    await screen.findByText(/until an administrator runs the analytics again/);
    expect(screen.queryByRole("button", { name: "Re-run analytics" })).toBeNull();
    expect(screen.getByText("shown to administrators")).toBeInTheDocument();
  });
});

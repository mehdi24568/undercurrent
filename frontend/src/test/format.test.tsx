import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { exact, money, setCurrency, symbol } from "../book/model";
import { moved } from "../book/parts";
import { T, thin, ticks, TimeChart, timeTicks, type Point } from "../components/plot";
import { Confirm, Progress } from "../components/ui";
import { cell } from "../imports/Tables";
import { typed } from "../imports/Import";
import { level, rebase, startOf } from "../markets/Markets";

describe("amounts and values", () => {
  it("writes an amount in the currency of its portfolio", () => {
    setCurrency("EUR");
    expect(money(1_695_250)).toBe("€1.7m");
    expect(exact(-1_695_250.4, "money")).toBe("−€1,695,250");
    setCurrency("CHF");
    expect(money(2_000)).toBe("CHF 2k");
    setCurrency("USD");
    expect(money(12e9)).toBe("$12.00bn");
    expect(money(5e6, { currency: "GBP" })).toBe("£5.0m");
    expect(symbol()).toBe("$");
  });
  it("writes market levels the way each is quoted", () => {
    expect(level(739.8512, "USD")).toBe("$739.85");
    expect(level(1.0743, "USD")).toBe("$1.0743"); // an exchange rate needs its last digits
    expect(level(4.361, "%")).toBe("4.36%");
    expect(level(0.8354, "GBP")).toBe("0.8354");
    expect(level(undefined, "USD")).toBe("—");
  });
  it("says a change in points for a rate and in percent for a price", () => {
    expect(moved(0.0072, "USD")).toBe("+0.72%");
    expect(moved(-0.02, "%")).toBe("−0.02 pts");
    expect(moved(null, "USD")).toBe("—");
  });
  it("leaves years and codes without separators", () => {
    expect(cell(2026, { type: "number", name: "Period" })).toBe("2026");
    expect(cell(1552198, { type: "number", name: "CIK" })).toBe("1552198");
    expect(cell(1552198, { type: "number", name: "Shares" })).toBe("1,552,198");
    expect(cell(0.085, { type: "number", name: "Coupon", percent: true })).toBe("8.5%");
    expect(cell("2026-09-30", { type: "date", name: "Day" })).toBe("30 Sep 2026");
    expect(cell("2026-09-30T14:05:00", { type: "date", name: "Time" })).toBe("30 Sep 2026, 14:05");
    expect(cell("2026-09-30T14:05:09", { type: "date", name: "Time" })).toBe("30 Sep 2026, 14:05:09");
    expect(T("2026-09-30T14:00:00")).toBe(T("2026-09-30T14:00:00Z"));
    expect(T("2026-09-30T14:00:00+02:00")).toBe(T("2026-09-30T12:00:00Z"));
    expect(cell(null, { type: "number", name: "x" })).toBe("");
  });
  it.each([["1,250,000.50", 1250000.5], ["1.250.000,50", 1250000.5], ["1 250 000", 1250000], ["1,250", 1250], ["12,5", 12.5], ["$ 3.75", 3.75], ["-4", -4], ["", null], ["unknown", null]])("reads the typed amount %s", (text, value) => {
    expect(typed(text)).toBe(value);
  });
});

describe("charts", () => {
  it("marks round values inside the range", () => {
    expect(ticks(632, 781, 5)).toEqual([650, 700, 750]);
    expect(ticks(0, 1, 4)).toEqual([0, 0.25, 0.5, 0.75, 1]);
    expect(ticks(3, 3)).toEqual([3]);
  });
  it("labels time by what fits: hours, days, months or years", () => {
    const at = (a: string, b: string, room: number) => timeTicks(Date.parse(a), Date.parse(b), room).map((t) => t.text);
    expect(at("2026-09-01", "2026-09-02", 4)).toEqual(["00:00", "06:00", "12:00", "18:00", "00:00"]);
    expect(at("2026-01-10", "2026-05-10", 6)).toEqual(["Feb", "Mar", "Apr", "May"]);
    expect(at("2006-03-01", "2026-03-01", 5)).toEqual(["2010", "2015", "2020", "2025"]);
  });
  it("draws fewer points without losing a high or a low", () => {
    const p = Array.from({ length: 9000 }, (_, i): Point => [new Date(864e5 * i).toISOString().slice(0, 10), i === 4321 ? 99 : i === 777 ? -99 : Math.sin(i)]);
    const q = thin(p, 400);
    expect(q.length).toBeLessThanOrEqual(402);
    expect(Math.max(...q.map((x) => x[1]))).toBe(99);
    expect(Math.min(...q.map((x) => x[1]))).toBe(-99);
    expect(q[q.length - 1]).toEqual(p[p.length - 1]);
  });
  it("writes the latest value beside the line and in words for a screen reader", () => {
    render(<TimeChart label="S&P 500" format={(v) => `$${v}`} lines={[{ id: "a", label: "S&P 500", points: [["2026-09-28", 1], ["2026-09-30", 3]] }]} />);
    expect(screen.getByText("$3", { selector: "b" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: "S&P 500, from 28 Sep 2026 to 30 Sep 2026. Latest $3" })).toBeInTheDocument();
  });
  it("compares two prices by their change since the first day both have", () => {
    const [a, b] = rebase([["2026-01-01", 50], ["2026-01-02", 100], ["2026-01-03", 110]], [["2026-01-02", 4], ["2026-01-03", 3]]);
    expect(a.map((x) => x[0])).toEqual(["2026-01-02", "2026-01-03"]);
    expect(a[1][1]).toBeCloseTo(0.1);
    expect(b[1][1]).toBeCloseTo(-0.25);
  });
  it("counts a period back from the last published day", () => {
    expect(startOf("1m", "2026-03-31")).toBe("2026-02-28");
    expect(startOf("1y", "2026-12-24")).toBe("2025-12-24");
    expect(startOf("ytd", "2026-12-24")).toBe("2025-12-31");
    expect(startOf("max", "2026-12-24")).toBe("");
  });
});

describe("work and questions", () => {
  it("shows a step while it runs and nothing after", () => {
    const job = { id: "1", kind: "markets", title: "Reading", status: "running" as const, step: "Reading S&P 500", done: 3, of: 39, result: {}, error: "" };
    const { rerender } = render(<Progress job={job} />);
    expect(screen.getByRole("status")).toHaveTextContent("Reading S&P 500 3 of 39");
    rerender(<Progress job={{ ...job, status: "done" }} />);
    expect(screen.queryByRole("status")).toBeNull();
  });
  it("asks before removing, and keeps on Escape", () => {
    const yes = vi.fn(), no = vi.fn();
    render(<Confirm title="Remove it?" action="Remove" onYes={yes} onNo={no}><p>Gone for good.</p></Confirm>);
    expect(screen.getByRole("button", { name: "Keep it" })).toHaveFocus();
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    expect(no).toHaveBeenCalled();
    expect(yes).not.toHaveBeenCalled();
  });
});

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BarList, LineChart } from "../components/charts";
import { Kind, Sev } from "../components/ui";
import { bucketOf, money, mult, pct, pdPct, periodEnd, periodLabel, riskColor } from "../lib/format";

describe("formatters", () => {
  it("formats money in USD millions and billions", () => {
    expect(money(351.104)).toBe("351.1m");
    expect(money(19657.5)).toBe("19.7bn");
    expect(money(2450)).toBe("2.45bn");
    expect(money(null)).toBe("—");
  });
  it("formats percentages, PDs and multiples", () => {
    expect(pct(0.2879)).toBe("28.8%");
    expect(pdPct(0.0042)).toBe("0.42%");
    expect(pdPct(0.511)).toBe("51.1%");
    expect(mult(3.4312)).toBe("3.43x");
  });
  it("labels periods", () => {
    expect(periodLabel("2026Q3")).toBe("Q3 2026");
    expect(periodEnd("2026Q3")).toBe("30 SEP 2026");
  });
  it("buckets PDs into the ordinal risk ramp", () => {
    expect(bucketOf(0.001)).toBe(0);
    expect(bucketOf(0.03)).toBe(2);
    expect(bucketOf(0.5)).toBe(5);
    expect(riskColor(0.15)).toBe("var(--risk-4)");
    expect(riskColor(null)).toBe("var(--rule-2)");
  });
});

describe("components", () => {
  it("never encodes severity by colour alone", () => {
    render(<Sev s="critical" />);
    expect(screen.getByText("Critical")).toBeInTheDocument();
  });
  it("shows claim type labels", () => {
    render(<Kind k="hypothesis" />);
    expect(screen.getByText("hypothesis")).toBeInTheDocument();
  });
  it("renders a line chart with legend and a table-view toggle", () => {
    render(<LineChart series={[
      { key: "a", label: "Adjusted", color: "red", points: [{ x: "2026Q1", y: 1 }, { x: "2026Q2", y: 2 }] },
      { key: "b", label: "Reported", color: "blue", points: [{ x: "2026Q1", y: 2 }, { x: "2026Q2", y: 3 }] },
    ]} />);
    expect(screen.getByText("Adjusted")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Table view" })).toBeInTheDocument();
  });
  it("renders bar list rows with formatted totals", () => {
    render(<BarList rows={[{ key: "x", label: "Varrow", a: 0.06, b: 0.08 }]} aLabel="Direct" bLabel="Look-through" format={(v) => pct(v, 1)} />);
    expect(screen.getByText("14.0%")).toBeInTheDocument();
  });
});

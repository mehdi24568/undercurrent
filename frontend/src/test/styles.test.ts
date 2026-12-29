/// <reference types="vite/client" />
// A button without a style rule falls back to the browser's grey box, and no other test would notice.
import { describe, expect, it } from "vitest";

const text = (found: Record<string, unknown>) => Object.entries(found).filter(([name]) => !name.startsWith("./")).map(([, v]) => v as string).join("\n");
const css = text(import.meta.glob("../styles/*.css", { query: "?raw", import: "default", eager: true })).replace(/\/\*[\s\S]*?\*\//g, "");
const pages = text(import.meta.glob("../**/*.tsx", { query: "?raw", import: "default", eager: true }));

describe("styles", () => {
  it("has a rule for every class a button carries", () => {
    const styled = new Set([...css.matchAll(/\.([A-Za-z][\w-]*)/g)].map((m) => m[1]));
    const used = new Set([...pages.matchAll(/<button\b[^>]*?className=(?:"([^"]+)"|\{`([^`]+)`\})/g)].flatMap((m) => (m[1] || m[2]).replace(/\$\{[^}]*\}/g, " ").split(/\s+/)).filter((c) => /^[a-z][\w-]*$/.test(c)));
    expect(used.size).toBeGreaterThan(20);
    expect([...used].filter((c) => !styled.has(c))).toEqual([]);
  });

  it("has a rule for every other class, apart from names that only mark a place", () => {
    const marks = ["assume", "changes", "exposures", "positions", "wide"];
    const styled = new Set([...css.matchAll(/\.([A-Za-z][\w-]*)/g)].map((m) => m[1]));
    const used = new Set([...pages.matchAll(/className="([^"]+)"/g)].flatMap((m) => m[1].split(/\s+/)));
    expect([...used].filter((c) => !styled.has(c) && !marks.includes(c))).toEqual([]);
  });

  it("opens and closes every block", () => {
    expect(css.length).toBeGreaterThan(50_000);
    expect((css.match(/\{/g) || []).length).toBe((css.match(/\}/g) || []).length);
    expect(css).not.toMatch(/\}\s*,|,\s*\{/);
  });

  it("defines every custom property it uses", () => {
    const defined = new Set([...css.matchAll(/(--[\w-]+)\s*:/g), ...pages.matchAll(/"(--[\w-]+)"/g)].map((m) => m[1]));
    const missing = [...css.matchAll(/var\((--[\w-]+)\s*\)/g)].map((m) => m[1]).filter((v) => !defined.has(v));
    expect([...new Set(missing)]).toEqual([]);
  });
});

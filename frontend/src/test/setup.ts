import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";

// Pages load on demand. On a busy machine the first one can need more than the usual second.
configure({ asyncUtilTimeout: 10_000 });

class RO {
  observe() {}
  unobserve() {}
  disconnect() {}
}
(globalThis as any).ResizeObserver = (globalThis as any).ResizeObserver || RO;

// Node 25 and later has a localStorage of its own, which is empty without a file and hides the one of the test browser
for (const name of ["localStorage", "sessionStorage"] as const) {
  if (!window[name]) Object.defineProperty(window, name, { value: (globalThis as any).jsdom.window[name], configurable: true });
}

// jsdom has neither media queries nor a canvas; the pages only need them to pick colours and to paint
window.matchMedia = window.matchMedia || ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList);
HTMLCanvasElement.prototype.getContext = (() => null) as unknown as typeof HTMLCanvasElement.prototype.getContext;

// It lays nothing out either, so it cannot scroll
Element.prototype.scrollIntoView = Element.prototype.scrollIntoView || (() => {});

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

// jsdom has neither media queries nor a canvas; the map only needs them to pick colours and to paint
window.matchMedia = window.matchMedia || ((query: string) => ({ matches: false, media: query, addEventListener() {}, removeEventListener() {} }) as unknown as MediaQueryList);
HTMLCanvasElement.prototype.getContext = (() => null) as unknown as typeof HTMLCanvasElement.prototype.getContext;

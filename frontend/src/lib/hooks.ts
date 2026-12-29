import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";

/** A value that follows another after a short pause, so typing does not send a request for every letter. */
export function useSettled<T>(v: T, ms = 140): T {
  const [s, set] = useState(v);
  useEffect(() => { const t = setTimeout(() => set(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return s;
}

/** The width a drawing may use, kept up to date while the window changes. */
export function useWidth<T extends HTMLElement>(min = 200): [RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(640);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => { const n = el.clientWidth; if (n) setW(Math.max(min, n)); };
    read();
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [min]);
  return [ref, w];
}

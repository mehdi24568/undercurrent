import { useEffect } from "react";
import { useLocation } from "react-router-dom";

/** Brings the section named in the address into view once its data has arrived. */
export function useHashScroll(ready: boolean) {
  const { hash } = useLocation();
  useEffect(() => {
    if (ready && hash) document.getElementById(hash.slice(1))?.scrollIntoView?.({ block: "start" });
  }, [ready, hash]);
}

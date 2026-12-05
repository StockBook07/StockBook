import { useEffect, useRef } from "react";
import { api } from "./api";

/**
 * Keeps a screen up to date without reloading: every few seconds it asks the server a tiny question
 * ("has anything been saved since?") and calls refresh() only when something changed — a change made on
 * another phone or page shows here within seconds. Checks right away when the app comes back on screen.
 * paused() (optional): return true while the user is in the middle of something (e.g. dragging).
 */
export function useLiveRefresh(refresh, { every = 1500, paused } = {}) {
  const fn = useRef(refresh);
  const hold = useRef(paused);
  fn.current = refresh;
  hold.current = paused;
  useEffect(() => {
    let last = null, stop = false, busy = false;
    const check = async () => {
      if (stop || busy || document.hidden) return;
      busy = true;
      try {
        const { data } = await api.get("/changes");
        if (last !== null && data.stamp !== last && !(hold.current && hold.current())) fn.current();
        if (!(hold.current && hold.current())) last = data.stamp; // paused: try again next time
      } catch { /* offline for a moment: next time */ }
      finally { busy = false; }
    };
    check();
    const t = setInterval(check, every);
    const onVisible = () => { if (!document.hidden) check(); };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onVisible);
    return () => { stop = true; clearInterval(t); document.removeEventListener("visibilitychange", onVisible); window.removeEventListener("focus", onVisible); };
  }, [every]);
}

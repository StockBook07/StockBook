import { useEffect, useState } from "react";
import { api } from "./api";

// Features the admin can turn on / off in Settings (shared by every screen, fetched once).
let current = { urgent: true };
let loaded = null;
const listeners = new Set();
const set = (f) => { current = { ...current, ...f }; listeners.forEach((fn) => fn(current)); };

export function refreshFeatures() {
  loaded = api.get("/features").then(({ data }) => set(data)).catch(() => {});
  return loaded;
}

/** Update everywhere at once after the admin flips a switch. */
export function setFeatures(f) { set(f); }

/** { urgent: bool } — re-checked when the app comes back on screen. */
export function useFeatures() {
  const [f, setF] = useState(current);
  useEffect(() => {
    listeners.add(setF);
    if (!loaded) refreshFeatures();
    const onVisible = () => { if (!document.hidden) refreshFeatures(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { listeners.delete(setF); document.removeEventListener("visibilitychange", onVisible); };
  }, []);
  return f;
}

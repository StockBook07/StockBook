// The shop's name from the server (GET /daily), cached on the phone so it shows straight away (and offline).
import { useEffect, useState } from "react";
import { api } from "./api";

const KEY = "stockbook-daily";
const read = () => { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; } };
let current = read() || { shop_name: "" };
let loadedAt = 0;
const listeners = new Set();

const publish = (data) => {
  current = data;
  try { localStorage.setItem(KEY, JSON.stringify(data)); } catch { /* private mode */ }
  listeners.forEach((fn) => fn(data));
};

let inFlight = null;
export function refreshDaily(force = false) {
  if (inFlight) return inFlight;
  if (!force && Date.now() - loadedAt < 10 * 60 * 1000) return Promise.resolve(current);
  loadedAt = Date.now();
  inFlight = api.get("/daily").then((r) => { publish(r.data); return r.data; }).catch(() => current).finally(() => { inFlight = null; });
  return inFlight;
}
export const setDaily = (data) => publish(data);
export const dailyNow = () => current;

export function useDaily() {
  const [d, setD] = useState(current);
  useEffect(() => {
    listeners.add(setD);
    refreshDaily();
    return () => listeners.delete(setD);
  }, []);
  return d;
}

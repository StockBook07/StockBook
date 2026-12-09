// Shop-wide daily settings from the server: shop name, shloka line under messages, festival list.
// Cached on the phone so the cards work straight away (and offline).
import { useEffect, useState } from "react";
import { api } from "./api";
import { DEFAULT_FESTIVALS, quoteLine } from "./shlokas";

const KEY = "stockbook-daily";
const read = () => { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; } };
let current = read() || { shop_name: "", shloka_in_messages: true, festivals: null, quote_style: "gita" };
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
export const festivalsOf = (d) => (d && Array.isArray(d.festivals) ? d.festivals
  : quoteStyleOf(d) === "gita" ? DEFAULT_FESTIVALS : DEFAULT_FESTIVALS.filter((f) => !/gita/i.test(f.name)));

export function useDaily() {
  const [d, setD] = useState(current);
  useEffect(() => {
    listeners.add(setD);
    refreshDaily();
    return () => listeners.delete(setD);
  }, []);
  return d;
}

/** The shop's daily quote: "gita", "thoughts" or "off". */
export const quoteStyleOf = (d) => (d && ["gita", "thoughts", "off"].includes(d.quote_style) ? d.quote_style : "gita");

/** Text + today's quote line (when the shop has it switched on). */
export function withShloka(text) {
  if (current.shloka_in_messages === false) return text;
  const line = quoteLine(quoteStyleOf(current));
  return line ? `${text.trimEnd()}\n\n${line}` : text;
}

// What a voice keyboard wrote -> the medicine the person then chose for it. The next time the same is heard,
// that medicine stands first under "Sounds like". Kept on this device only; the latest choice counts, so a wrong
// tap is put right by choosing the right one next time. Forgotten on log in / log out, like the medicine list.
import { soundOf } from "./soundMatch";

const KEY = "sb-heard", MAX = 1000;
let heard = null; // Map: the sound of the words -> name

function load() {
  if (heard) return heard;
  heard = new Map();
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) || "[]");
    if (Array.isArray(saved)) for (const [k, n] of saved) if (typeof k === "string" && typeof n === "string") heard.set(k, n);
  } catch { /* nothing kept, or not readable: start afresh */ }
  return heard;
}
const keyOf = (text) => soundOf(text).w.join(""); // without the strength: "Zethrin 250" gains from "Zethrin 500"

/** The name chosen the last time this was heard, or null. */
export function heardAs(text) { return load().get(keyOf(text)) || null; }

/** A name was chosen from "Sounds like" for this text. */
export function rememberHeard(text, name) {
  const k = keyOf(text || "");
  if (k.length < 2 || !name) return;
  const all = load();
  all.delete(k); // the newest go last
  all.set(k, name);
  while (all.size > MAX) all.delete(all.keys().next().value);
  try { localStorage.setItem(KEY, JSON.stringify([...all])); } catch { /* full: kept until the app is closed */ }
}

export function forgetHeard() {
  heard = null;
  try { localStorage.removeItem(KEY); } catch { /* ignore */ }
}
if (typeof window !== "undefined") window.addEventListener("stockbook-forget", forgetHeard);

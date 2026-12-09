// Morning notification on the phone (Stockbook Android app): today's shloka + health tip at 8 AM,
// or the festival greeting on festival days. The app hands the phone the next 45 days at once,
// so it works even when Stockbook isn't opened for a while.
import { shlokaFor, thoughtFor, tipFor, festivalFor, localIso } from "./shlokas";
import { dailyNow, festivalsOf, quoteStyleOf } from "./daily";

const ON_KEY = "stockbook-morning";
const SENT_KEY = "stockbook-morning-sent";
export const MORNING_HOUR = 8;

const android = () => window.StockbookAndroid;
export const morningAvailable = () => { try { return typeof android()?.setMorningNotes === "function"; } catch { return false; } };
export const morningOn = () => { try { return localStorage.getItem(ON_KEY) !== "0"; } catch { return true; } };

function notes(days = 45) {
  let lang = "en";
  try { lang = localStorage.getItem("stockbook-shloka-lang") || "en"; } catch { /* default */ }
  const fests = festivalsOf(dailyNow());
  const style = quoteStyleOf(dailyNow());
  if (style === "thoughts") lang = "en";
  const out = [];
  const d = new Date();
  for (let i = 0; i < days; i++) {
    const day = new Date(d.getFullYear(), d.getMonth(), d.getDate() + i, 12);
    const s = shlokaFor(day), t = tipFor(day), f = festivalFor(day, fests);
    const meaning = lang === "hi" ? s.hi : s.en;
    const tip = lang === "hi" ? t.hi : t.en;
    const th = thoughtFor(day);
    const head = style === "thoughts" ? "Thought of the day" : `Shloka of the day · Gita ${s.ref}`;
    const title = f ? (/^happy/i.test(f.name) ? f.name : `Happy ${f.name}!`) : head;
    const quote = style === "thoughts" ? `“${th.en}”` : `${s.sa[0]}\n“${meaning}” — Gita ${s.ref}`;
    const text = (f && f.greeting ? `${f.greeting}\n\n` : "") + `${quote}\n\nHealth tip: ${tip}`;
    out.push({ date: localIso(day), title, text });
  }
  return out;
}

/** Give the phone the coming days' notes (at most once a day unless forced). */
export function scheduleMorning(force = false) {
  if (!morningAvailable()) return;
  try {
    if (!morningOn() || quoteStyleOf(dailyNow()) === "off") { android().setMorningNotes("[]", MORNING_HOUR, 0); return; }
    const stamp = `${localIso(new Date())}|${quoteStyleOf(dailyNow())}|${JSON.stringify(dailyNow().festivals || "").length}|${localStorage.getItem("stockbook-shloka-lang") || "en"}`;
    if (!force && localStorage.getItem(SENT_KEY) === stamp) return;
    android().setMorningNotes(JSON.stringify(notes()), MORNING_HOUR, 0);
    localStorage.setItem(SENT_KEY, stamp);
  } catch { /* old app */ }
}

export function setMorningOn(on) {
  try { localStorage.setItem(ON_KEY, on ? "1" : "0"); } catch { /* private mode */ }
  if (on) { try { android().requestNotifications?.(); } catch { /* old app */ } }
  scheduleMorning(true);
}

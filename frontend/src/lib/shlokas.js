// Daily content: Bhagavad Gita shlokas, health tips and festival greetings.
// The words live in dailyContent.json (the server reads the same file for the line under messages and PDFs).
import CONTENT from "./dailyContent.json";

export const SHLOKAS = CONTENT.shlokas; // { ref, sa: [line1, line2], en, hi }
export const TIPS = CONTENT.tips; // { en, hi }
export const THOUGHTS = CONTENT.thoughts || []; // { en } good thoughts for everyone (no religion)
export const DEFAULT_FESTIVALS = CONTENT.festivals; // { date: "YYYY-MM-DD" or "MM-DD" (every year), name, greeting, theme }

// Same number on every phone for the same day (and on the server)
export const dayNumber = (date = new Date()) => {
  const start = new Date(date.getFullYear(), 0, 0);
  return Math.floor((date - start) / 86400000) + date.getFullYear() * 366;
};
const mod = (a, n) => ((a % n) + n) % n;

/** Today's shloka (same for everyone on a given day), plus an offset for ‹ › browsing. */
export function shlokaIndexFor(date = new Date(), offset = 0) {
  return mod(dayNumber(date) + offset, SHLOKAS.length);
}
export const shlokaFor = (date = new Date(), offset = 0) => SHLOKAS[shlokaIndexFor(date, offset)];
export const thoughtFor = (date = new Date(), offset = 0) => THOUGHTS[mod(dayNumber(date) + offset, THOUGHTS.length)];
export const tipFor = (date = new Date(), offset = 0) => TIPS[mod(dayNumber(date) + offset, TIPS.length)];

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const localIso = iso;

/** The festival on this day, if any (dated ones first, then the every-year ones). */
export function festivalFor(date = new Date(), list = DEFAULT_FESTIVALS) {
  const day = iso(date);
  return (list || []).find((f) => f.date === day) || (list || []).find((f) => f.date === day.slice(5)) || null;
}

/** One short line for the bottom of messages and PDFs. */
export const shlokaLine = (date = new Date()) => {
  const s = shlokaFor(date);
  return `🙏 “${s.en}” — Bhagavad Gita ${s.ref}`;
};

/** The shop's daily quote choice: "gita" (Bhagavad Gita), "thoughts" (a good thought for everyone) or "off". */
export const QUOTE_STYLES = [
  { id: "gita", label: "Bhagavad Gita shloka" },
  { id: "thoughts", label: "Thought of the day (for everyone)" },
  { id: "off", label: "Off" },
];
export const quoteLine = (style = "gita", date = new Date()) => {
  if (style === "off") return "";
  if (style === "thoughts") { const t = thoughtFor(date); return t ? `🌿 “${t.en}”` : ""; }
  return shlokaLine(date);
};

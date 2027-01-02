/**
 * Money is added up in whole paise, never in fractions (rules: docs/MONEY_AND_DATES.md). Exactly half a paisa goes up: 1.005 -> 101.
 * 15 digits are what a number holds for sure: the rest is the tiny error of fractions.
 */
export function paise(n) {
  const x = Number(n);
  if (!Number.isFinite(x)) return 0;
  const p = Math.round(Number((Math.abs(x) * 100).toPrecision(15)));
  return x < 0 && p ? -p : p;
}

/** The sum of amounts, each rounded to the paisa first. */
export const addMoney = (amounts) => amounts.reduce((sum, a) => sum + paise(a), 0) / 100;

// Typed numbers. The server reads them by the same rules (backend/money.py); backend/tests/typed_numbers.json holds both to it.
const NUM = "((?:\\d{1,2}(?:,\\d{2})*,\\d{3}|\\d{1,3}(?:,\\d{3})+|\\d{1,9})(?:\\.\\d{0,6})?|\\.\\d{1,6})"; // 20, .5, 1,250.50, 1,23,456
const PRICE = new RegExp(`^(?:₹|rs\\.?|inr)?\\s*${NUM}\\s*(?:/-)?$`, "i");
const COUNT = new RegExp(`^${NUM}\\s*[^\\d+/&×*,-]*$`, "i"); // "2", "2.5 strips"
const PACKED = new RegExp(`^${NUM}\\s*(?:x\\s*\\d|[^\\d+/&×*,-]*\\sx\\s*\\d|[^\\d+/&×*,-]*[×*]\\s*[^\\s+,&×*])[^+,&×*]*$`, "i"); // "2×10", "2 strips × 10"
const MEASURE = new RegExp(`^${NUM}\\s*(?:ml|mg|gm?|gms|kg|l|ltr|litres?)\\.?$`, "i"); // "100 ml" doesn't say how many
const TIMES = /[×*]|(?:^|[^a-z])x\s*(?=\d)/gi; // "2×10×10" can be read in two ways
const plain = (m) => (m ? m[1].replace(/,/g, "").replace(/^\./, "0.").replace(/\.$/, "") : null);

/** A typed price as plain digits ("₹1,250.5" -> "1250.5", ".5" -> "0.5"), or null when it is missing or can be read in more than one way. */
export const typedPrice = (text) => plain(String(text ?? "").trim().match(PRICE));

/** How many: "2.5 strips" is 2.5, "2×10" is 2 (packs of 10), nothing typed is 1. null when unclear ("10+1", "1/2", "strip"). */
export function typedCount(text) {
  const t = String(text ?? "").trim();
  if (!t) return "1";
  if (MEASURE.test(t) || (t.match(TIMES) || []).length > 1) return null;
  return plain(t.match(COUNT) || t.match(PACKED));
}

const MICRO = 6; // digits kept after the point
const scaled = (s) => { const [w, f = ""] = s.split("."); return window.BigInt(w + f.padEnd(MICRO, "0")); };
/** Price x quantity in whole paise, worked out with whole numbers only. null when either can't be read or there is no price. */
export function linePaise(price, quantity) {
  const p = typedPrice(price), q = typedCount(quantity);
  if (p === null || q === null || !Number(p)) return null;
  const B = window.BigInt, unit = B("10000000000"); // 10^12 (two numbers of 6 digits) / 100 paise
  return Number((scaled(p) * scaled(q) + unit / B(2)) / unit);
}

/** What a list of { mrp, quantity } comes to, and how many of its lines could not be counted. */
export function lineTotal(items) {
  const lines = items.map((r) => linePaise(r.mrp, r.quantity));
  return { amount: lines.reduce((sum, p) => sum + (p || 0), 0) / 100, notCounted: lines.filter((p) => p === null).length };
}

/** Why a line isn't counted, in words for the screen ("" when it is). */
export function lineProblem({ mrp, quantity }) {
  if (linePaise(mrp, quantity) !== null) return "";
  if (!String(mrp ?? "").trim()) return "No MRP";
  return Number(typedPrice(mrp)) ? "Check quantity" : "Check MRP";
}

/** An amount typed for the credit book or a rate: a number, or null with the message to show. */
export const AMOUNT_UNCLEAR = "Type the amount as a number, e.g. 1250.50";
export function typedAmount(text) {
  const t = typedPrice(text);
  return t === null || !Number(t) ? null : Number(t);
}

/** 12345.5 -> "12,345.50", 500 -> "500" (Indian grouping, paise only when there are some). */
export function rupees(n) {
  const x = paise(n) / 100;
  return x.toLocaleString("en-IN", { minimumFractionDigits: x % 1 ? 2 : 0, maximumFractionDigits: 2 });
}

/** Copy text: the Android app's own copy, else the browser's. */
export async function copyText(text) {
  if (window.StockbookAndroid?.copyText) { window.StockbookAndroid.copyText(text); return; }
  await navigator.clipboard.writeText(text);
}

export const shortDate = (d) => {
  if (!d) return "";
  const t = new Date(d.length === 10 ? `${d}T00:00:00` : d);
  return Number.isNaN(t.getTime()) ? d : t.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
};

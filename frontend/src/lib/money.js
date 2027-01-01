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

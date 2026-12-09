/** 12345.5 -> "12,345.50", 500 -> "500" (Indian grouping, paise only when there are some). */
export function rupees(n) {
  const x = Math.round((Number(n) || 0) * 100) / 100;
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

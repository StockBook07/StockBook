/** QTY and Packing boxes -> one quantity: 2 and 10 -> "2×10"; no packing -> as typed ("2pc"). */
export function joinQty(qty, pack) {
  const q = (qty || "").trim(), p = (pack || "").trim().replace(/^[x×*]\s*/i, "");
  if (!p) return q;
  return `${q || "1"}×${p}`;
}
/** "2×10" -> ["2", "10"]; "2pc" -> ["2pc", ""]. */
export function splitQty(quantity) {
  const m = (quantity || "").match(/^\s*(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+)\s*$/i);
  return m ? [m[1], m[2]] : [quantity || "", ""];
}

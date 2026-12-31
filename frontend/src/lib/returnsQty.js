/** QTY and Packing boxes -> one quantity: 2 and 10 -> "2×10"; no packing -> as typed ("2pc"). */
export function joinQty(qty, pack) {
  const q = (qty || "").trim(), p = (pack || "").trim().replace(/^[x×*]\s*/i, "");
  if (!p) return q;
  return `${q || "1"}×${p}`;
}
/** "2×10" -> ["2", "10"]; "2 strips×10" -> ["2 strips", "10"]; "2pc" -> ["2pc", ""]. */
export function splitQty(quantity) {
  const m = (quantity || "").match(/^\s*(\d+(?:\.\d+)?)\s*[x×*]\s*(\d+)\s*$/i);
  const said = m ? null : (quantity || "").match(/^\s*(\d+(?:\.\d+)?\s*[a-z]+)\s*×\s*(\S.*?)\s*$/i); // "2 strips" with a packing
  if (said) return [said[1], said[2]];
  return m ? [m[1], m[2]] : [quantity || "", ""];
}

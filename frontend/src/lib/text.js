/** First letter capital, as you type: "lumacip" -> "Lumacip" (the rest stays as typed). */
export function capFirst(v) {
  const s = String(v ?? "");
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : s;
}

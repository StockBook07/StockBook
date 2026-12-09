// Text size for this phone / computer: everything in the app grows or shrinks together.
const KEY = "stockbook-text";
export const TEXT_SIZES = [
  { id: "s", label: "Small", pct: 90 },
  { id: "m", label: "Normal", pct: 100 },
  { id: "l", label: "Large", pct: 112.5 },
  { id: "xl", label: "Extra large", pct: 125 },
];

export function getTextSize() {
  try { const v = localStorage.getItem(KEY); return TEXT_SIZES.some((t) => t.id === v) ? v : "m"; } catch { return "m"; }
}

export function applyTextSize(id = getTextSize()) {
  const t = TEXT_SIZES.find((x) => x.id === id) || TEXT_SIZES[1];
  document.documentElement.style.fontSize = t.pct === 100 ? "" : `${t.pct}%`;
}

export function setTextSize(id) {
  try { localStorage.setItem(KEY, id); } catch { /* private mode */ }
  applyTextSize(id);
  window.dispatchEvent(new Event("stockbook-text-size"));
}

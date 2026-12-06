// Lists in "number-wise" alphabetical order: numbers first and by their value (2 before 10),
// then A to Z. Capitals, spaces, dashes and brackets don't matter (same order as the server).
const parts = (text) => (text || "").toLowerCase().match(/\d+|[^\W\d_]+/g) || [];
export function naturalCompare(a, b) {
  const x = parts(a), y = parts(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const p = x[i], q = y[i];
    const pn = /^\d/.test(p), qn = /^\d/.test(q);
    if (pn !== qn) return pn ? -1 : 1; // numbers before letters
    if (pn) { const d = Number(p) - Number(q); if (d) return d; }
    else if (p !== q) return p < q ? -1 : 1;
  }
  return x.length - y.length || (a || "").localeCompare(b || "");
}
export const byName = (a, b) => naturalCompare(a.name, b.name);
export const sortNatural = (list) => [...list].sort(naturalCompare);
export const sortByName = (list) => [...list].sort(byName);

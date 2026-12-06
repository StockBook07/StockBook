// Lists in "number-wise" alphabetical order: numbers first and by their value (2 before 10),
// then A to Z. Capitals, spaces, dashes and brackets don't matter (same order as the server).
const parts = (text) => (text || "").toLowerCase().match(/\d+|[^\W\d_]+/g) || [];

function compareParts(x, y) {
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const p = x[i], q = y[i];
    const pn = p.charCodeAt(0) <= 57, qn = q.charCodeAt(0) <= 57; // starts with a digit
    if (pn !== qn) return pn ? -1 : 1; // numbers before letters
    if (pn) { const d = Number(p) - Number(q); if (d) return d; }
    else if (p !== q) return p < q ? -1 : 1;
  }
  return x.length - y.length;
}

export function naturalCompare(a, b) {
  return compareParts(parts(a), parts(b)) || (a || "").localeCompare(b || "");
}
export const byName = (a, b) => naturalCompare(a.name, b.name);

// Sorting a long list: each text is split once, not on every comparison
function sortWith(list, text) {
  return list
    .map((item) => [parts(text(item)), text(item) || "", item])
    .sort((x, y) => compareParts(x[0], y[0]) || x[1].localeCompare(y[1]))
    .map((x) => x[2]);
}
export const sortNatural = (list) => sortWith(list, (t) => t);
export const sortByName = (list) => sortWith(list, (s) => s.name);

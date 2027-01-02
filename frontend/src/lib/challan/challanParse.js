/* The pieces of text read from a challan or bill photo (see textReader.js) -> supplier and medicines.
 * Every supplier's paper looks different, so nothing here knows any of them: the row of headings
 * (Item name, Pack, M.R.P. …) tells what each column is, and every row with an MRP is one medicine. */

const HEADS = [
  ["oldmrp", /^OLDMRP/], ["mrp", /^MRP/], ["name", /^(ITEM|PRODUCT|PARTICULAR|DESCRIPTION|MEDICINE|NAMEOF)/],
  ["pack", /^(PACK|PKG|PACKING)/], ["company", /^(MFD|MFR|MFG|MANUF|COMPANY|COMP$|MKT|MAKE)/],
  ["batch", /^(BATCH|BNO)/], ["expiry", /^EXP/], ["qty", /^(QTY|QUANTITY|QNTY)/], ["free", /^(FREE|SCH)/],
  ["hsn", /^HSN/], ["rate", /^(RATE|PTR|PRATE)/], ["sn", /^(SN|SNO|SR|SRNO|S)$/], ["other", /^(DIS|DISC|CD|TAX|SGST|CGST|IGST|GST|AMOUNT|NETAMOUNT|VALUE|TOTAL)/],
];
const headKind = (t) => {
  const k = t.toUpperCase().replace(/[^A-Z]/g, "");
  return (HEADS.find(([, re]) => re.test(k)) || [])[0] || null;
};
const WIDE = 3.6; // letter widths: more than a space, so a letter may have been missed there ("HYPONAT O 15")
const MONEY = /^\d{1,6}[.,]\d{1,2}$/;

/** Paper in a photo is bent and a little tilted. Finds how far down each place of the paper has slipped, from
 *  the slope of the long pieces of text and from neighbours in the same row, and gives every word a straight `row`. */
function straighten(words) {
  const X = (w) => w.x / 1000, Y = (w) => w.y / 1000;
  const basis = (x, y) => [x, x * x, x * y, x * x * x, x * x * y];
  const slopes = words.filter((w) => w.w > w.h * 2.5).map((w) => {
    const dx = (w.ux * w.w) / 2000, dy = (w.uy * w.w) / 2000;
    const a = basis(X(w) + dx, Y(w)), b = basis(X(w) - dx, Y(w));
    return { v: a.map((k, i) => k - b[i]), d: 2 * dy, weight: Math.min(4, w.w / w.h / 3) };
  });
  let c = fit(slopes);
  const place = () => words.forEach((w) => { w.row = w.y - 1000 * basis(X(w), Y(w)).reduce((s, k, i) => s + k * c[i], 0); });
  place();
  for (let round = 0; round < 3; round++) {
    const pairs = [];
    for (const w of words) {
      const next = words.filter((o) => o.x - o.w / 2 > w.x + w.w / 2 - w.h && Math.abs(o.row - w.row) < 0.45 * Math.min(w.h, o.h) && o.h < w.h * 1.6 && w.h < o.h * 1.6)
        .sort((a, b) => a.x - b.x)[0];
      if (!next) continue;
      const a = basis(X(next), Y(next)), b = basis(X(w), Y(w));
      pairs.push({ v: a.map((k, i) => k - b[i]), d: Y(next) - Y(w), weight: 3 });
    }
    c = fit([...slopes, ...pairs]);
    place();
  }
}

/** Least squares, leaving out the ones that fit badly (e.g. text of another paper in the photo). */
function fit(eqs) {
  let use = eqs, c = [0, 0, 0, 0, 0];
  for (let round = 0; round < 3; round++) {
    const n = 5, A = Array.from({ length: n }, (_, i) => Array.from({ length: n + 1 }, (__, j) => (i === j ? 0.002 : 0)));
    for (const e of use) for (let i = 0; i < n; i++) { for (let j = 0; j < n; j++) A[i][j] += e.weight * e.v[i] * e.v[j]; A[i][n] += e.weight * e.v[i] * e.d; }
    for (let i = 0; i < n; i++) {
      let p = i;
      for (let k = i + 1; k < n; k++) if (Math.abs(A[k][i]) > Math.abs(A[p][i])) p = k;
      [A[i], A[p]] = [A[p], A[i]];
      for (let k = 0; k < n; k++) if (k !== i) { const f = A[k][i] / A[i][i]; for (let j = i; j <= n; j++) A[k][j] -= f * A[i][j]; }
    }
    c = A.map((r, i) => r[n] / r[i]);
    const off = (e) => Math.abs(e.v.reduce((s, k, i) => s + k * c[i], 0) - e.d);
    const mid = eqs.map(off).sort((a, b) => a - b)[Math.floor(eqs.length / 2)] || 0;
    const next = eqs.filter((e) => off(e) <= Math.max(0.004, mid * 4));
    if (next.length < 6) break;
    use = next;
  }
  return c;
}

/** Cells printed so close that they were read as one piece ("30049GERMAN", "2.00 1X14 TAB", "10+11*10"). */
function parted(w) {
  const cut = (at, skip = 0) => {
    const len = w.text.length, l = w.x - w.w / 2;
    const part = (a, b) => ({ ...w, text: w.text.slice(a, b).trim(), x: l + (w.w * (a + b)) / 2 / len, w: (w.w * (b - a)) / len });
    return [part(0, at), part(at + skip, len)];
  };
  let m;
  if ((m = /^([\dIl]{1,3}\s*[xX*×]\s*\d{1,4}\s*[A-Za-z]{0,3}?)\s*(\d{6,8}\s*[A-Z][A-Z .&-]+)$/.exec(w.text))) { // pack + HSN + company
    const [pack, rest] = cut(m[1].length);
    return [pack, ...parted(rest)];
  }
  if ((m = /^(\d{4,8})\s*([A-Z][A-Z .&-]{2,})$/.exec(w.text))) return cut(m[1].length);                    // HSN + company
  if ((m = /^(\d+\+\d)\s*(\d{1,3}\s*[xX*]\s*\d+.*)$/.exec(w.text))) return cut(m[1].length);                    // 10+1 | 1*10
  if ((m = /^(\d+(?:\.\d+)?)\s+([\dI]{1,3}\s*[xX*]\s*\d+.*|[\dIO]+\s*(?:TAB|CAP|ML|GM|S)\S*)$/i.exec(w.text))) return cut(m[1].length); // qty | pack
  if ((m = /^(\d+\.\d\d)\s*(\d+\.\d\d)$/.exec(w.text))) return cut(m[1].length);                                 // two amounts
  return [w];
}

// Marks some suppliers print around an item ("##LASIX TAB", "*DOLO 650"). What belongs to a name stays: . - / + % & ( ) =
const plainName = (t) => t.replace(/[^\p{L}\p{M}\p{N}\s.\-/+%&()=,]/gu, " ").replace(/\s+/g, " ").replace(/^(?!\([^)]*\))[^\p{L}\p{N}]+/u, "").replace(/[^\p{L}\p{M}\p{N})%+]+$/u, "").trim();
/** "HIMALAY", "SUN PHARMA"; letters printed apart are one word: "G S K" -> "GSK". */
const plainCompany = (t) => {
  const c = t.replace(/[^A-Za-z .&-]/g, "").replace(/\s+/g, " ").replace(/^[^A-Za-z]+|[^A-Za-z.]+$/g, "");
  return /^[A-Z]{1,2}( [A-Z]{1,2})+$/.test(c) ? c.replace(/ /g, "") : c;
};

const digits = (t) => t.replace(/[Oo]/g, "0").replace(/[Il|]/g, "1");

/** "1X15" / "IX15" / "1X14 TAB" -> "15"; "10TAB" -> "10"; "15ML" stays as printed. */
export function packOf(text) {
  const t = (text || "").replace(/(\d)\s*['’`´]\s*(?=S\b)/gi, "$1").replace(/^[^\dA-Za-z|]+|[^\dA-Za-z|]+$/g, "");
  const m = /^[\dIl|]{1,3}\s*[xX*×]\s*([\dOIl]+)\s*(.*)$/.exec(t);
  if (m) return (digits(m[1]) + (/^(ML|GM|G|MG|L)\b/i.test(m[2]) ? ` ${m[2].toUpperCase()}` : /^M$/i.test(m[2]) ? " ML" : "")).trim();
  const k = /^(?:\d+ )?[1Il]\s*[NHK]\s*(\d+)$/.exec(t); // a blurred X: "6 IN15"
  if (k) return k[1];
  const n = /^([\dOIl]+)\s*([A-Za-z]*)$/.exec(t);
  return n ? (digits(n[1]) + n[2].toUpperCase().replace(/^(TABS?|CAPS?|S)$/, "")).replace(/^0+(?=\d)/, "") : t;
}

const cleanPack = (p) => /^\d+ ?[A-Z]{0,4}$/.test(p);
const PACK_WORD = /^(TAB|CAP|STRIP|BOT|BOX|PACK|PKT|VIAL|AMP|TUBE|JAR|SYP|SYR|INJ|PCS?|KIT|NOS?|QTY|EA|ML|GM|MG|MDI|UNIT|ROLL|SACHET|RESP|SYRUP|SUSP|DROP|PIECE|DOZEN|PAIR|PEN|CARTRIDGE|INHALER|SPRAY|CREAM|CRM|OINT|GEL|LOTION|SOAP|POWDER|PDR|LIQUID|LIQ|SOLUTION|SOL|RESPULE|ROTACAP|AMPULE|PATCH|COMBI|SET|TIN|CAN|CASE|CARTON|BAG|LARGE|SMALL|MEDIUM|ONE|PER|OF)(S|LETS?|SULES?|TLES?|ES|OULES?|ICAPS)?(?![A-Z])/i;
const isCompany = (c, least) => !PACK_WORD.test(c) && c.replace(/[^A-Za-z]/g, "").length >= least;
const NUMBER = "(?:[1-9Il|][\\dIl|]?\\s*[xX*×]\\s*)?(?:[Il|]0|[Il|]O(?=[\\s'’]*S\\b)|[1-9][\\dOIl|]{0,3})";
const MARKS = "[\\s.,:;'’`´\"|*_-]*";
const COMPANY_PACK = new RegExp(`^([A-Z][A-Z .,&'’/()-]*?)${MARKS}(${NUMBER})${MARKS}(?:S[\\s.]+(?=TAB|CAP))?([S5$]|TABS?|TA|CAPS?|CA|ML?|GMS?|G|MG|LT?|MDI?|PCS?|NOS?|N|VIAL|KIT|AMP)?\\.?$`, "i");
const PACK_COMPANY = new RegExp(`^(${NUMBER})\\s*['’\`´"]*\\s*(?:(S|TABS?|CAPS?|ML|GMS?|G|MG|MDI?)\\b)?[\\s.,|]+([A-Z][A-Z .,&-]+)$`, "i");
/** Company and packing printed so close that they were read as one: "SUN PH10 S" -> SUN PH and 10, also the other way
 *  round, and a company alone in the packing column. sure = the packing needs no second look. null = not such a cell. */
export function companyAndPack(text) {
  const t = (text || "").trim();
  let m = PACK_COMPANY.exec(t), company, number, unit;
  if (m && isCompany(m[3], 3)) [, number, unit, company] = m;
  else if (cleanPack(packOf(t))) return null;
  else if ((m = COMPANY_PACK.exec(t)) && isCompany(m[1], 2)) [, company, number, unit] = m;
  else return !/\d/.test(t) && isCompany(t, 3) ? { company: plainCompany(t), pack: "", sure: false } : null;
  const size = /^M$/i.test(unit || "") ? "ML" : /^(ML|GMS?|G|MG|LT?)$/i.test(unit || "") ? unit.toUpperCase() : "";
  const pack = packOf(number) + size;
  return { company: plainCompany(company), pack, sure: /\d/.test(t) && cleanPack(pack) && (!!size || Number(pack) < 100) }; // "105" may be 10'S
}

/** Letters that are easily mixed up standing where a number belongs: "IOMG", "S0MG", "4O". */
const oddNumber = (name) => name.split(/[\s/-]+/).some((p) => /^(?=.*[OIlSB])[\dOIlSB]+(MG|ML|MCG|GM)?$/.test(p) && /[\dOIl]{2}|MG|ML|MCG|GM/.test(p) && !/^\d+(MG|ML|MCG|GM)?$/.test(p) && !/^(OD|SOS|OS|IL|IO|II|III|OIL)$/.test(p));

/** words: [{ text, sure, low, box }] -> { supplier, items: [{ name, pack, mrp, company, check: [what to look at] , y }], found: headings seen } */
export function parseChallan(read) {
  const words = read.map((r) => ({ text: r.text, sure: r.sure, low: r.low, gap: r.gap || 0, x: r.box.cx, y: r.box.cy, w: r.box.w, h: r.box.h, ux: r.box.ux, uy: r.box.uy }));
  const none = { supplier: "", otherNames: [], items: [], found: false };
  if (words.length < 5) return none;
  straighten(words);

  // The row of headings: the most different headings side by side
  let head = null;
  for (const w of words) {
    if (!headKind(w.text)) continue;
    // (a fold can push one end of the row down by more than a line: up to 2.2 lines still counts, nearest first)
    const near = words.filter((o) => Math.abs(o.row - w.row) < 2.2 * w.h && headKind(o.text)).sort((a, b) => Math.abs(a.row - w.row) - Math.abs(b.row - w.row));
    const row = near.filter((o, i) => (headKind(o.text) === "other"
      ? Math.abs(o.row - w.row) < 0.8 * w.h : near.findIndex((q) => headKind(q.text) === headKind(o.text)) === i));
    const kinds = new Set(row.map((o) => headKind(o.text)));
    if (kinds.has("name") && kinds.size >= 4 && (!head || kinds.size > head.kinds.size || (kinds.size === head.kinds.size && row.length > head.row.length))) head = { kinds, row, y: w.row, h: w.h };
  }
  if (head) { // the middle one of the headings is where the row is
    const ys = head.row.map((o) => o.row).sort((a, b) => a - b);
    head.y = ys[Math.floor(ys.length / 2)];
  }
  if (!head || !head.kinds.has("mrp")) return { ...none, ...supplierOf(words, head) };
  const cols = [];
  for (const o of head.row) {
    const parts = o.text.trim().split(/\s+/);
    if (parts.length === 2 && headKind(parts[0]) && headKind(parts[1]) && !/^OLD|^NET|^ITEM|^PRODUCT/i.test(o.text)) { // "FREE BATCH", "SGST CGST"
      const at = (o.w * (parts[0].length + 0.5)) / o.text.length, l = o.x - o.w / 2;
      cols.push({ kind: headKind(parts[0]), l, r: l + at, at: o.row }, { kind: headKind(parts[1]), l: l + at, r: l + o.w, at: o.row });
    } else cols.push({ kind: headKind(o.text), l: o.x - o.w / 2, r: o.x + o.w / 2, at: o.row });
  }
  // Where a fold moved a column up or down, its heading moved with it
  cols.forEach((k) => { k.off = Math.abs(k.at - head.y) > 0.7 * head.h ? k.at - head.y : 0; });
  const nameCol = cols.find((k) => k.kind === "name");
  const far = (w, k) => {
    const l = w.x - w.w / 2, r = w.x + w.w / 2;
    return Math.min(Math.abs(l - k.l), Math.abs(r - k.r), Math.abs(w.x - (k.l + k.r) / 2)) - (Math.min(r, k.r) - Math.max(l, k.l) > 0 ? head.h : 0);
  };
  const colOf = (w) => cols.reduce((a, b) => (far(w, b) < far(w, a) ? b : a));

  // Under the headings, until the totals
  let body = words.filter((w) => !head.row.includes(w)).flatMap(parted)
    .map((w) => { const k = colOf(w); return { ...w, col: k.kind, row: w.row - k.off }; }).filter((w) => w.row > head.y + 0.6 * head.h);
  const end = body.filter((w) => /^(SUB\s*)?TOTAL|^GRAND|^CLASS$|^GST\s*\d|^IRN|^Rs\.?\s*[:.]|^NET AM|^ROUND/i.test(w.text)).reduce((m, w) => Math.min(m, w.row - w.h * 0.6), Infinity);
  body = body.filter((w) => w.row < end);

  const money = (t) => digits(t.replace(/^[^\dOoIl|]+|[^\dOoIl|]+$/g, "")).replace(/\s/g, "");
  const mrpCol = cols.find((k) => k.kind === "mrp");
  // One MRP in a line: where the amount next to it was taken for one too, the one under the heading is it
  const rows = body.filter((w) => w.col === "mrp" && MONEY.test(money(w.text))).sort((a, b) => far(a, mrpCol) - far(b, mrpCol))
    .reduce((kept, w) => (kept.some((k) => Math.abs(k.row - w.row) < 0.5 * Math.min(k.h, w.h)) ? kept : [...kept, w]), []);
  // A line whose MRP couldn't be read must not go missing: it is shown with an empty MRP
  for (const w of body) {
    if (!["expiry", "batch", "rate"].includes(w.col) || !/\d/.test(w.text)) continue;
    if (!rows.some((r) => Math.abs(r.row - w.row) < 0.7 * w.h)) rows.push({ ...w, text: "", low: 0, col: "gap" });
  }
  rows.sort((a, b) => a.row - b.row);
  const near = (w) => rows.reduce((a, b) => (!a || Math.abs(b.row - w.row) < Math.abs(a.row - w.row) ? b : a), null);
  const items = rows.map((r) => {
    const mine = body.filter((w) => w !== r && near(w) === r && Math.abs(w.row - r.row) < 1.7 * Math.max(r.h, w.h));
    const straight = mine.filter((w) => Math.abs(w.row - r.row) < 0.75 * r.h);
    const get = (kind) => straight.filter((w) => w.col === kind).sort((a, b) => a.x - b.x);
    const names = mine.filter((w) => w.col === "name" && w.x + w.w / 2 > nameCol.l - head.h && /[A-Za-z0-9]/.test(w.text));
    const lines = [];
    for (const w of names.sort((a, b) => a.row - b.row)) {
      const last = lines[lines.length - 1];
      if (last && Math.abs(last[0].row - w.row) < 0.6 * w.h) last.push(w); else lines.push([w]);
    }
    const printed = lines.map((l) => l.sort((a, b) => a.x - b.x).map((w) => w.text).join(" ")).join(" ");
    const name = plainName(printed);
    const mrp = money(r.text).replace(",", ".");
    const rate = get("rate").map((w) => Number(digits(w.text))).find((n) => n > 0);
    const check = [];
    // The reader was in doubt, a number has letters in it, or something between two words was not read at all
    const gap = names.some((w) => w.gap > WIDE) || lines.some((l) => l.some((w, i) => i > 0 && w.x - w.w / 2 - (l[i - 1].x + l[i - 1].w / 2) > 1.2 * w.h));
    if (gap || /(^| )[0O]( |$)/.test(name) || /\b0\.\d{4,}\b(?!%)/.test(name) || !name || name.replace(/[^A-Za-z]/g, "").length < 3 || Math.min(1, ...names.map((w) => w.low)) < 0.6 || oddNumber(name)) check.push("name");
    if (!mrp || r.low < 0.8 || (rate && rate > Number(mrp))) check.push("mrp");
    const packText = get("pack").map((w) => w.text).join(" "), companyText = get("company").map((w) => w.text).join(" ");
    const both = companyAndPack(packText) || (!packText && /\d/.test(companyText) && companyAndPack(companyText)) || null;
    const pack = both ? both.pack : packOf(packText), own = packText ? plainCompany(companyText) : "";
    const company = both ? (own.length > 2 ? own : both.company) : plainCompany(companyText);
    if (both ? !both.sure : pack && !cleanPack(pack)) check.push("pack");
    return { name, pack, mrp, company, check, box: { x: r.x, y: r.y, w: r.col === "gap" ? 0 : r.w, h: r.h },
      nameBox: names.length ? {
        l: Math.min(...names.map((w) => w.x - w.w / 2)), r: Math.max(...names.map((w) => w.x + w.w / 2)),
        t: Math.min(...names.map((w) => w.y - w.h / 2)), b: Math.max(...names.map((w) => w.y + w.h / 2)) } : null };
  }).filter((it) => it.name);
  return { ...supplierOf(words, head), items, found: true };
}

// Lines of an address, printed as big as the name on some papers
const ADDRESS = /\b(STREET|ROAD|GATE|GALI|LANE|CHOWK|BAZAA?R|MARKET|NAGAR|COLONY|COMPLEX|FLOOR|NEAR|OPP|DISTT?|TEHSIL|WHOLESALE|AUTHORI[SZ]ED|CHEMISTS? (&|AND) DRUGGISTS?)\b/i;

/** The seller's name: the biggest line above the headings that isn't the paper's own title or the buyer.
 *  otherNames: the other lines there, biggest first, in case one of them is a supplier in the shop's own list. */
function supplierOf(words, head) {
  const top = words.filter((w) => (!head || w.row < head.y - head.h) && /[A-Za-z]{4}/.test(w.text) && w.sure > 0.85 && w.w > w.h * 3
    && (!head || (w.x > Math.min(...head.row.map((o) => o.x)) - head.h && w.x < Math.max(...head.row.map((o) => o.x)) + head.h))
    && !/^(M\/?S\b|TAX|GST|SALE|CHALLAN|INVOICE|BILL|CASH|CREDIT|PARTY|ORIGINAL|DUPLICATE|ESTIMATE|PHONE|PAGE|FOR\b|DL|D\.L|SHOP|DATE|MOB)/i.test(w.text.trim()) && !/\d{3}/.test(w.text) && !ADDRESS.test(w.text));
  if (!top.length) return { supplier: "", otherNames: [] };
  // Another bill peeping out from behind has its own big name: of two about as big, the one nearer to the medicines
  // is this paper's, and nothing above this paper's title ("TAX INVOICE") is about it
  const biggest = Math.max(...top.map((w) => w.h));
  const own = top.filter((w) => w.h > 0.9 * biggest).sort((a, b) => b.row - a.row)[0];
  const title = words.filter((w) => /^(TAX |GST |SALE |RETAIL )?(INVOICE|CHALLAN|BILL)$/i.test(w.text.trim()) && w.row < own.row - 0.3 * own.h).sort((a, b) => b.row - a.row)[0];
  const here = top.filter((w) => !title || w.row > title.row - w.h);
  const names = [];
  for (let left = here.sort((a, b) => (b === own) - (a === own) || b.h - a.h); left.length && names.length < 8;) {
    const big = left[0];
    const line = left.filter((w) => w === big || (Math.abs(w.row - big.row) < 0.5 * big.h && w.h > big.h * 0.7 && Math.abs(w.x - big.x) < (w.w + big.w) / 2 + 2 * big.h)).sort((a, b) => a.x - b.x);
    names.push(line.map((w) => w.text).join(" ").replace(/\s+/g, " ").trim());
    left = left.filter((w) => !line.includes(w));
  }
  return { supplier: names[0], otherNames: names.slice(1) };
}

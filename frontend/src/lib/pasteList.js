// Turns a pasted list (from WhatsApp, notes, or the list Claude makes from notebook photos) into items.
// Understands lines like:
//   Dolo 650 - 2            Pan 40: 1 strip          3. Liv 52 (Himalaya) – 1
//   | 1 | Dolo 650 | 2 |    Dolo 650<TAB>2           • Crocin x2
// Notebook shorthand: a line ending in a dash ("Telvas AM —") means Nil, and "1LB" means 1 left behind.
// and section headings ("Ethical:", "## Ayurvedic") that set the section for the lines below them.
// Said in one go into a voice keyboard ("In detail 40, Dolo 650 two strips, Pan 40") is taken apart too.
import { CATEGORIES } from "./categories";
import { parseSpoken } from "./voiceParse";

const HEADER_WORDS = /^(#|no\.?|sr\.?|s\.?\s?no\.?|item|items|item name|name|medicine|qty|quantity|quantity left|left|company)$/i;
const QTY_LOOK = /(\d|\b(nil|none|khatam|zero|half|strip|strips|box|boxes|bottle|bottles|tab|tabs|pc|pcs|pack|packs|tube|tubes|vial|vials|inj)\b)/i;

const QTY_ONLY = /^[-–—:=]?\s*(?:\d+(?:\.\d+)?|nil|none|khatam|zero|half|one|two|three|four|five|six|seven|eight|nine|ten)?\s*(?:strips?|box(?:es)?|bottles?|tab(?:let)?s?|pcs?|packs?|tubes?|vials?|inj|left|l\.?b\.?)?$/i;

const ALIASES = { ethicals: "ethical", generics: "generic", ayurveda: "ayurvedic", ayurved: "ayurvedic", vet: "veterinary",
  homeo: "homeopathy", homoeopathy: "homeopathy", homeopathic: "homeopathy", surgicals: "surgical", milk: "milk", cereals: "milk",
  "milk and cereals": "milk", "milk & cereals": "milk" };
const sectionOf = (text) => {
  const t = text.replace(/[#*_:>\-–—]/g, " ").replace(/\bsection\b/i, "").replace(/\s+/g, " ").trim().toLowerCase();
  if (!t) return null;
  if (ALIASES[t]) return ALIASES[t];
  const c = CATEGORIES.find((x) => x.id === t || x.label.toLowerCase() === t);
  return c ? c.id : null;
};

function splitCompany(name) {
  const m = /^(.*?)\s*\(([^()?]{2,40})\)\s*$/.exec(name);
  return m ? { name: m[1].trim(), company: m[2].trim() } : { name, company: "" };
}

const SHORT_FORMS = /(^|\s)(tab|cap|syp|syr|inj|susp|oint|dr|no|sr|st|vit|\w)$/i; // "Syp. Ascoril" is one item

/** One line with several items -> its pieces, each exactly as written ("Dolo 650, 2" stays one: "2" is its quantity). */
export function splitItems(line) {
  if (/[|\t]/.test(line)) return [line];
  const pieces = [];
  let from = 0, depth = 0;
  const isItem = (t) => /\p{L}[\p{L}\p{M}]{2,}/u.test(t) && !QTY_ONLY.test(t.trim());
  for (let i = 0; i < line.length; i++) {
    const c = line[i];
    if (c === "(") depth++;
    else if (c === ")") depth = Math.max(0, depth - 1);
    const stop = /[,;।]/.test(c) || (c === "." && /\s/.test(line[i + 1] || "") && !SHORT_FORMS.test(line.slice(from, i)));
    if (!stop || depth) continue;
    const next = line.slice(i + 1).split(/[,;।]|\.\s/)[0];
    if (isItem(line.slice(from, i)) && isItem(next)) { pieces.push(line.slice(from, i)); from = i + 1; }
  }
  pieces.push(line.slice(from));
  return pieces.map((p) => p.trim()).filter(Boolean);
}

/** "Dolo 650 two strips" / "Pan 40 khatam" -> name and quantity, when a pack word or "nil" word was said. */
function spokenQty(line) {
  const { name, qty } = parseSpoken(line);
  if (!name || !(qty === "Nil" || /[a-z]/i.test(qty))) return null;
  const words = line.split(/\s+/), n = name.split(/\s+/).length;
  return { name: words.slice(0, n).join(" "), qty };
}

/**
 * -> [{ name, qty, company, section, check }] (check = written with "(?)": not read clearly)
 * known: names chosen from the suggestions while writing; they are taken whole ("INDITEL-H 40" is not a quantity of 40).
 */
export function parsePastedList(text, known = []) {
  const out = [];
  let section = null;
  const names = known.filter(Boolean).sort((a, b) => b.length - a.length);
  const lines = String(text || "").split(/\r?\n/).flatMap((l) => {
    // a chosen name may have a comma or full stop of its own: hidden while the line is taken apart
    let hidden = l;
    names.forEach((n, i) => { hidden = hidden.split(n).join(`\uE000${String.fromCharCode(0xE100 + i)}item\uE001`); });
    return splitItems(hidden).map((p) => p.replace(/\uE000(.)item\uE001/g, (_, c) => names[c.charCodeAt(0) - 0xE100]));
  });
  for (let raw of lines) {
    let line = raw.replace(/\*\*|__|`/g, "").trim();
    if (!line) continue;
    const check = /\(\?\)|\?\s*$/.test(line);
    line = line.replace(/\(\?\)/g, "").replace(/\s+\?\s*$/, "").trim();
    if (/^\|?[\s:|-]+\|?$/.test(line)) continue; // table divider |---|---|
    const sec = sectionOf(line);
    if (sec && line.length < 40) { section = sec; continue; }

    let name = "", qty = "", company = "";
    const chosen = names.find((n) => line.startsWith(n) && !/^[\p{L}\p{N}]/u.test(line.slice(n.length)));
    if (chosen) {
      const left = line.slice(chosen.length).trim();
      const said = spokenQty(`x ${left}`);
      const q = /^[-–—~_]+$/.test(left) ? "Nil" : (said ? said.qty : left.replace(/^[-–—:=,.\sxX×]+/, "").replace(/[.\s]+$/, "").replace(/^(\d+)\s*l\.?\s?b\.?$/i, "$1"));
      out.push({ name: chosen, qty: q.slice(0, 40), company: "", section, check });
      continue;
    }
    const nilMark = /\s[-–—~_]+$/.test(line); // "Telvas AM —": the notebook's line = nothing left
    if (line.includes("|") || line.includes("\t")) {
      let cells = line.split(/\||\t/).map((c) => c.trim()).filter(Boolean);
      if (!cells.length || cells.every((c) => HEADER_WORDS.test(c))) continue;
      if (/^\d{1,3}[.)]?$/.test(cells[0]) && cells.length > 1) cells = cells.slice(1); // serial number
      [name, qty = "", company = ""] = cells;
    } else {
      line = line.replace(/^\s*(?:[-*•·◦▪►✓✔]+|\d{1,3}\s*[.)\]]|\(\d{1,3}\))\s*/, "");
      const m = /^(.*\S)\s*(?:[-–—:=,]|\s[xX×]\s?|\s[xX×](?=\d))\s*([^-–—:=,]*)$/.exec(line);
      if (m && QTY_LOOK.test(m[2]) && m[1].length >= 2) { name = m[1]; qty = m[2]; }
      else {
        const t = /^(.*\S)\s+(\d+\s*(?:strips?|box(?:es)?|bottles?|tabs?|pcs?|packs?|tubes?|vials?))$/i.exec(line);
        const said = t ? null : spokenQty(line);
        if (t) { name = t[1]; qty = t[2]; } else if (said) ({ name, qty } = said); else name = line;
      }
    }
    name = name.replace(/[\s\-–—~_:=,.]+$/, "");
    const lb = /^(.*?)\s*\((\d+)\s*l\.?\s?b\.?\)$/i.exec(name); // "Cystopen (1LB)"
    if (lb && !qty) { name = lb[1]; qty = lb[2]; }
    if (!company) ({ name, company } = splitCompany(name));
    name = name.replace(/[\s\-–—:=,.]+$/, "").replace(/\s+/g, " ").trim();
    qty = qty.replace(/^[xX×]\s*/, "").replace(/\s+/g, " ").trim();
    qty = qty.replace(/^(\d+)\s*l\.?\s?b\.?$/i, "$1"); // 1LB = 1 left behind
    if (!qty && nilMark) qty = "Nil";
    if (!name || HEADER_WORDS.test(name) || name.length > 80) continue;
    out.push({ name, qty: qty.slice(0, 40), company: company.slice(0, 80), section, check });
  }
  return out;
}

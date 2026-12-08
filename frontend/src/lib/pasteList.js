// Turns a pasted list (from WhatsApp, notes, or the list Claude makes from notebook photos) into items.
// Understands lines like:
//   Dolo 650 - 2            Pan 40: 1 strip          3. Liv 52 (Himalaya) – 1
//   | 1 | Dolo 650 | 2 |    Dolo 650<TAB>2           • Crocin x2
// Notebook shorthand: a line ending in a dash ("Telvas AM —") means Nil, and "1LB" means 1 left behind.
// and section headings ("Ethical:", "## Ayurvedic") that set the section for the lines below them.
import { CATEGORIES } from "./categories";

const HEADER_WORDS = /^(#|no\.?|sr\.?|s\.?\s?no\.?|item|items|item name|name|medicine|qty|quantity|quantity left|left|company)$/i;
const QTY_LOOK = /(\d|\b(nil|none|khatam|zero|half|strip|strips|box|boxes|bottle|bottles|tab|tabs|pc|pcs|pack|packs|tube|tubes|vial|vials|inj)\b)/i;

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

/** -> [{ name, qty, company, section, check }] (check = written with "(?)": not read clearly) */
export function parsePastedList(text) {
  const out = [];
  let section = null;
  for (let raw of String(text || "").split(/\r?\n/)) {
    let line = raw.replace(/\*\*|__|`/g, "").trim();
    if (!line) continue;
    const check = /\(\?\)|\?\s*$/.test(line);
    line = line.replace(/\(\?\)/g, "").replace(/\s+\?\s*$/, "").trim();
    if (/^\|?[\s:|-]+\|?$/.test(line)) continue; // table divider |---|---|
    const sec = sectionOf(line);
    if (sec && line.length < 40) { section = sec; continue; }

    let name = "", qty = "", company = "";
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
        if (t) { name = t[1]; qty = t[2]; } else name = line;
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

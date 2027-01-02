// The form of a medicine (TAB, SYRUP, CREAM...) apart from its name. The same rules as the server's
// (backend/med_form.py); backend/tests/med_form_cases.json holds both to it.
import FORMS from "./medForms.json";

const OF = Object.fromEntries(Object.entries(FORMS).flatMap(([form, words]) => words.map((w) => [w, form])));
const WORDS = Object.keys(OF).sort((a, b) => b.length - a.length).map((w) => w.replace(/\//g, "\\/").replace(/ /g, "\\s+")).join("|");
// The letter before is looked at by hand: older phones have no "(?<!...)"
const FORM = new RegExp(`(^|[^A-Z])(${WORDS})(?![A-Z0-9])\\.?`, "i");
const BRACKET = new RegExp(`\\(\\s*(?:(?:\\d+\\s*[X*]\\s*)?(\\d+(?:\\.\\d+)?\\s*(?:ML|GMS?|G)?)\\s*)?[.\\-]?\\s*(${WORDS})\\.?\\s*\\)`, "i");
const AFTER = /^[\s-]*\(?\s*(?:(\d+)\s*'?\s*S|\d+\s*[X*]\s*(\d+)|(\d+(?:\.\d+)?\s*(?:ML|GMS?|G)))\.?\s*\)?\s*$/i;
const packed = (s) => String(s || "").replace(/\s+/g, "").toUpperCase();

export const FORM_NAMES = Object.keys(FORMS);
const squash = (s) => String(s || "").trim().replace(/\s+/g, " ");
/** What was typed in the Form box, the way the shop writes it: "tablet" -> "TAB". */
export const oneForm = (text) => {
  const t = squash(String(text || "").toUpperCase()).replace(/^\.+|\.+$/g, "").slice(0, 20).trim();
  return OF[t] || t;
};
export const compose = (title, form) => (form ? `${title} ${form}`.trim() : title);
const tidy = (s) => squash(s.replace(/\(\s*\)/g, " ")).replace(/\( /g, "(").replace(/ \)/g, ")").replace(/^[\s\-,/.]+/, "").replace(/[\s\-,/]+$/, "");

function findForms(name) {
  const out = [];
  let at = 0;
  for (;;) {
    const m = FORM.exec(name.slice(at));
    if (!m) return out;
    const start = at + m.index + m[1].length;
    const end = at + m.index + m[0].length;
    out.push({ start, end, form: OF[squash(m[2].toUpperCase())] });
    at = end;
  }
}

/** "ROSUVAS-10MG (10TAB)" -> { title: "ROSUVAS-10MG", form: "TAB", pack: "10", sure: true } */
export function splitName(text) {
  const name = squash(text);
  const found = findForms(name);
  if (!found.length) return { title: name, form: "", pack: "", sure: true };
  const no = { title: name, form: "", pack: "", sure: false };
  if (found.length > 1) return no;
  let { start, end } = found[0];
  const { form } = found[0];
  let pack = "", inside = true;
  const b = BRACKET.exec(name);
  if (b) {
    start = b.index;
    end = start + b[0].length;
    pack = packed(b[1]);
    if (/^\d+$/.test(pack) && Number(pack) > 100) return no;
  } else {
    const open = name.slice(0, start).lastIndexOf("(");
    inside = open >= 0 && name.indexOf(")", end) >= 0 && !name.slice(open, start).includes(")");
  }
  const after = pack ? null : AFTER.exec(name.slice(end));
  if (after) { pack = packed(after[1] || after[2] || after[3]); end = name.length; }
  else if (!inside && name.slice(end).replace(/[ .\-,]+/g, "") && name.slice(0, start).replace(/[ .\-,(]+/g, "")) return no;
  const title = tidy(`${name.slice(0, start)} ${name.slice(end)}`);
  if ((title.match(/\p{L}/gu) || []).length < 2) return no;
  return { title, form, pack, sure: true };
}

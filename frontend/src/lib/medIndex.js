// Every medicine name kept on this phone / computer, so suggestions show the moment a letter is typed —
// no waiting for the internet. It is saved on the device (opens instantly next time) and brought up to date
// in the background: only when a medicine was added, renamed or deleted is the list sent again.
// The search works like the server's: every typed word somewhere in the name (or in the company),
// names starting with what was typed first, then names containing it, each group number-wise A to Z.
import { api } from "./api";
import { searchKey, searchWords } from "./search";
import { sortNatural } from "./sort";
import { soundMatches } from "./soundMatch";
import { heardAs } from "./heard";
import { toLatin } from "./voiceParse";
import { splitName } from "./medForm";

let companies = [], companiesOf = null; // made from `rows` when first needed
let rows = null;      // [{ id, name, company, default_supplier_id, nk, ck }] in number-wise A to Z order
let version = "";
let loading = null;
let lastCheck = 0;
let byId = null, byKey = null; // made from `rows` when first needed
let login = 0; // goes up when the login changes: an answer asked for by the login before is thrown away
const storeKey = () => "sb-meds"; // the version says whose list it is (admin lists also have the usual supplier)

function build(items) {
  const byName = new Map(items.map((it) => [it[1], it]));
  const names = sortNatural([...byName.keys()]);
  const order = new Map(names.map((n, i) => [n, i]));
  return items
    .map((it) => {
      const s = it[4] === 1 ? splitName(it[1]) : it[4] ? { title: it[4][0], form: it[4][1], pack: it[4][2] } : null; // null: not split yet
      let nk = searchKey(it[1]);
      for (const more of s ? [searchKey(s.title), searchKey(s.form)] : []) if (!nk.includes(more)) nk += more;
      return { id: it[0], name: it[1], company: it[2] || "", default_supplier_id: it[3] || null, nk, ck: searchKey(it[2] || ""), o: order.get(it[1]),
        ...(s ? { title: s.title, form: s.form, fpack: s.pack } : {}) };
    })
    .sort((a, b) => a.o - b.o);
}

function loadSaved() {
  if (rows) return;
  try {
    const saved = JSON.parse(localStorage.getItem(storeKey()) || "null");
    if (saved && saved.v && Array.isArray(saved.items)) { rows = build(saved.items); version = saved.v; }
  } catch { /* nothing saved, or too big: fetched below */ }
}

// Screens that show medicine names are drawn again when the list changes (components/MedName.jsx)
const watchers = new Set();
let drawn = 0;
const changed = () => { byId = byKey = null; drawn += 1; watchers.forEach((f) => f()); };
export const watchMedicines = (f) => { watchers.add(f); return () => watchers.delete(f); };
export const medicinesDrawn = () => drawn;

/** Name, form and packing (when it came out of the name) of a medicine or suggestion, to show apart. */
export function partsOf(m) {
  if (m.title === undefined || m.title === null) return { title: m.name, form: "", pack: "" };
  return { title: m.title, form: m.form || "", pack: m.fpack ?? splitName(m.name).pack };
}

/** The same for a name written in an entry: as the medicine list has it, else by the rules. */
export function medParts(name, id) {
  loadSaved();
  if (rows && !byId) {
    byId = new Map(rows.map((r) => [r.id, r]));
    byKey = new Map();
    for (const r of rows) { const k = searchKey(r.name); if (!byKey.has(k)) byKey.set(k, r); }
  }
  const key = searchKey(name);
  const mine = id && byId?.get(id);
  const m = mine && searchKey(mine.name) === key ? mine : byKey?.get(key); // renamed since: the entry keeps its own name
  return m ? partsOf(m) : splitName(name);
}
export const formText = ({ form, pack }) => [form, /^\d+$/.test(pack || "") ? `${pack}'s` : pack].filter(Boolean).join(" ");
/** One line for messages and questions: "ROSUVAS-10MG TAB 10's". */
export function medText(name, id) {
  const p = medParts(name || "", id);
  return [p.title, formText(p)].filter(Boolean).join(" ");
}

/** Bring the list up to date (quietly; at most every few seconds unless forced). */
export function refreshMedicines(force = false) {
  loadSaved();
  if (loading) return loading;
  if (!force && rows && Date.now() - lastCheck < 5000) return Promise.resolve();
  lastCheck = Date.now();
  const mine = login;
  const asked = api.get("/medicines/names", { params: { v: version || undefined }, noRetry: true })
    .then(({ data }) => {
      if (mine !== login || data.same || !Array.isArray(data.items)) return;
      rows = build(data.items);
      version = data.v;
      changed();
      try { localStorage.setItem(storeKey(), JSON.stringify({ v: data.v, items: data.items })); } catch { /* full: kept in memory only */ }
    })
    .catch(() => { /* offline or an older server: the server search is used */ })
    .finally(() => { if (loading === asked) loading = null; });
  loading = asked;
  return loading;
}

/** Log in / log out / another shop: nothing of the list before may show. */
export function forgetMedicines() {
  login += 1;
  rows = null;
  version = "";
  loading = null;
  lastCheck = 0;
  changed();
}

/** Matches for what was typed, or null when the list isn't on this device yet. */
export function searchMedicines(q, limit = 150) {
  loadSaved();
  if (!rows) return null;
  const typed = splitName(q); // "Tab Rosuvas 10": looked for by its name, the tablets first
  if (typed.form) {
    const found = searchMedicines(typed.title, 150).map((m) => [m, (m.title === undefined ? splitName(m.name).form : m.form) === typed.form]);
    return [...found.filter((x) => x[1]), ...found.filter((x) => !x[1])].slice(0, limit).map((x) => x[0]);
  }
  const words = searchWords(q);
  if (!words.length) return [];
  const whole = searchKey(q);
  const longest = words.reduce((a, b) => (b.length > a.length ? b : a));
  const starts = [], inside = [], rest = [];
  for (const r of rows) {
    if (!(r.nk.includes(longest) || r.ck.includes(longest))) continue;
    if (!(words.every((w) => r.nk.includes(w)) || words.every((w) => r.ck.includes(w)))) continue;
    if (r.nk.startsWith(whole)) { if (starts.length < limit) starts.push(r); }
    else if (r.nk.includes(whole)) { if (inside.length < limit) inside.push(r); }
    else if (rest.length < limit) rest.push(r);
  }
  return starts.concat(inside, rest).slice(0, limit).map(plain);
}
const plain = ({ id, name, company, default_supplier_id, title, form, fpack }) => ({
  id, name, company, ...(default_supplier_id ? { default_supplier_id } : {}), ...(title === undefined ? {} : { title, form, fpack }),
});

/** Names that sound like what was typed or dictated ("In detail 40" -> INDITEL 40), the closest first. */
export function soundsLike(q, limit = 5) {
  loadSaved();
  if (!rows) return [];
  const typed = splitName(q);
  const found = soundMatches(typed.title, rows, limit, { known: heardAs(typed.title) }).map(plain);
  const same = (m) => (m.title === undefined ? splitName(m.name).form : m.form) === typed.form;
  return typed.form ? [...found.filter(same), ...found.filter((m) => !same(m))] : found;
}

/**
 * The company, as this shop's medicines have it, for what was typed or dictated ("Glen mark" -> Glenmark), or null.
 * exact: only the same letters, or its first word ("Himalaya" for Himalaya Wellness); otherwise the closest by sound too.
 */
export function companyLike(text, exact = false) {
  loadSaved();
  const key = searchKey(toLatin(text));
  if (!rows || key.length < 2) return null;
  if (companiesOf !== rows) { companiesOf = rows; companies = [...new Set(rows.map((r) => r.company).filter(Boolean))].map((name) => ({ name, key: searchKey(name) })); }
  const same = companies.find((c) => c.key === key)
    || (key.length >= 4 && companies.find((c) => searchKey(c.name.split(/\s+/)[0]) === key));
  if (same || exact) return same ? same.name : null;
  return soundMatches(text, companies, 1, { strict: true })[0]?.name || null;
}

// Something was saved somewhere (maybe a new or renamed medicine): check the list soon
if (typeof window !== "undefined") {
  let t = null;
  const soon = () => { clearTimeout(t); t = setTimeout(() => refreshMedicines(true), 1500); };
  window.addEventListener("stockbook-changed", soon);
  window.addEventListener("stockbook-forget", forgetMedicines);
  document.addEventListener("visibilitychange", () => { if (!document.hidden && rows) refreshMedicines(); });
}

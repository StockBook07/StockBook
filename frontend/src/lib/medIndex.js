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

let companies = [], companiesOf = null; // made from `rows` when first needed
let rows = null;      // [{ id, name, company, default_supplier_id, nk, ck }] in number-wise A to Z order
let version = "";
let loading = null;
let lastCheck = 0;
let login = 0; // goes up when the login changes: an answer asked for by the login before is thrown away
const storeKey = () => "sb-meds"; // the version says whose list it is (admin lists also have the usual supplier)

function build(items) {
  const byName = new Map(items.map((it) => [it[1], it]));
  const names = sortNatural([...byName.keys()]);
  const order = new Map(names.map((n, i) => [n, i]));
  return items
    .map((it) => ({ id: it[0], name: it[1], company: it[2] || "", default_supplier_id: it[3] || null, nk: searchKey(it[1]), ck: searchKey(it[2] || ""), o: order.get(it[1]) }))
    .sort((a, b) => a.o - b.o);
}

function loadSaved() {
  if (rows) return;
  try {
    const saved = JSON.parse(localStorage.getItem(storeKey()) || "null");
    if (saved && saved.v && Array.isArray(saved.items)) { rows = build(saved.items); version = saved.v; }
  } catch { /* nothing saved, or too big: fetched below */ }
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
}

/** Matches for what was typed, or null when the list isn't on this device yet. */
export function searchMedicines(q, limit = 150) {
  loadSaved();
  if (!rows) return null;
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
const plain = ({ id, name, company, default_supplier_id }) =>
  (default_supplier_id ? { id, name, company, default_supplier_id } : { id, name, company });

/** Names that sound like what was typed or dictated ("In detail 40" -> INDITEL 40), the closest first. */
export function soundsLike(q, limit = 5) {
  loadSaved();
  return rows ? soundMatches(q, rows, limit, { known: heardAs(q) }).map(plain) : [];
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

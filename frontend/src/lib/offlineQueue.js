// Entries noted while the phone has no internet are kept on the phone and sent
// automatically when the connection is back. Each has a client_id, so an entry
// that was actually received (but the answer got lost) is never added twice.
//
// Safety rules (emergency fix, see docs/STOCKBOOK_SECURITY_AUDIT.md SEC-07 / DAT-01):
// - every entry remembers the shop and person who made it (its "owner") and is only ever sent while that
//   same person is logged in on this phone: never under another login, never into another shop;
// - an entry the server refuses is not dropped: it moves to a "couldn't send" list with the reason,
//   where its maker can try again or remove it;
// - temporary problems (no internet, server busy or restarting, login ended) keep the entry for later;
// - entries saved by the older app (no owner recorded) are moved aside, never sent by themselves and never
//   given to whoever is logged in: a shop admin can look at them, save them to a file, and only by an
//   explicit choice add one to their own shop.
// - an entry is written on the phone BEFORE it is sent, so closing the app half-way loses nothing (see noteEntry).
//   It is written twice: in the list here, and in the phone's database (phoneStore.js), which is on the disk at once;
// - "saved" is only said after reading the entry back from the phone's storage; if there is no room, the person is
//   told and the form stays open. A photo that can't be kept, or that the server refuses, is always mentioned.
// - every entry carries the time it was written (see phoneClock.js), so a late one still counts for its own day.
// - whose entry it is, is fixed when the work starts (startWork), before anything is waited for. After every wait it is
//   checked again (loginOf); if the login changed, the work stops and the entry waits for its maker;
// - "saved on this phone" is only said when the phone's database confirmed it ("safe"). Otherwise the person is told to
//   keep the app open, and the safe copy is tried again until it works;
// - an entry that was sent or removed leaves a mark (here and in the phone's database), so no late write, old list or
//   other tab can bring it back or repeat it.
//
// Storage: every entry has its own name in the phone's storage, with its state inside (waiting, or refused with the
// reason). Two tabs open at once therefore never write over each other's entries, as they could with one common list.
// The lists of the version before are taken over once. The oldest app only reads "stockbook-offline-queue", so if such
// a copy ever runs again on this phone it cannot send this version's entries, nor the older ones that were moved aside.
import { toast } from "sonner";
import { api } from "./api";
import { phone } from "./phoneStore";
import { writtenNow } from "./phoneClock";
import { whoseToken } from "./loginToken";
import { conflictOf, settled } from "./conflict";

const ENTRY = "stockbook-offline-entry:";         // + key: one entry, with its owner and state
const GONE = "stockbook-offline-gone:";           // + key: sent or removed (when), never to be shown or sent again
const KEY = "stockbook-offline-queue-v2";         // the version before kept all entries in this list
const FAILED_KEY = "stockbook-offline-failed-v2"; // and the refused ones here
const SENT_KEY = "stockbook-offline-sent-v2";     // the last few that waited here and then went, to show the person
const OLD_KEY = "stockbook-offline-queue";        // the older app's entries (no owner recorded)
const LEGACY_KEY = "stockbook-offline-legacy";    // the older app's entries, moved aside for review

let owner = null; // who is logged in now: { key: "<shop id>:<user id>", name, shop, admin }
let turn = 0;     // goes up with every change of login, so "away and back again" is noticed too

/** Called by the login code whenever the logged-in person changes (null = logged out). */
export function setQueueOwner(user) {
  const before = owner?.key;
  if (!user || !user.id) owner = null;
  else {
    const shopId = user.shop && typeof user.shop === "object" ? user.shop.id : user.shop;
    owner = { key: `${shopId ?? ""}:${user.id}`, name: user.name || user.username || "",
      shop: (user.shop && user.shop.name) || "", admin: user.role === "admin" };
  }
  if (owner?.key !== before) turn += 1;
  changed();
}

const storedToken = () => { try { return localStorage.getItem("access_token") || null; } catch { return null; } };

/** Who starts this piece of work: fixed before the first wait. */
const startWork = () => (owner ? { tag: { key: owner.key, name: owner.name, shop: owner.shop }, turn, token: storedToken() } : null);

/** The login to send with, if it is still the one that started the work; null when it changed.
 *  Logging in stores the new key a moment before the screens change, so the key itself is looked at too. */
function loginOf(who) {
  if (!who || owner?.key !== who.tag.key || turn !== who.turn) return null;
  const token = storedToken();
  const says = whoseToken(token);
  return (says ? says === who.tag.key : token === who.token) ? { key: who.tag.key, token } : null;
}
/** Thrown instead of sending under another login. */
const switched = () => Object.assign(new Error("The login changed"), { switched: true });
function asLoginOf(who) {
  const asLogin = loginOf(who);
  if (!asLogin) throw switched();
  return asLogin;
}

export function newClientId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `c-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

const newKey = () => `q-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;

function read(key) {
  try {
    const v = JSON.parse(localStorage.getItem(key) || "[]");
    return Array.isArray(v) ? v : [];
  } catch { return []; }
}

/** Writes a list and reads it back. False when the phone didn't keep it (storage full): what was there before stays. */
function write(key, list) {
  const text = JSON.stringify(list);
  try {
    localStorage.setItem(key, text);
    return localStorage.getItem(key) === text;
  } catch { return false; }
}

export const PHONE_FULL = "This phone's storage is full, so this was NOT saved. Free some space (delete old videos or apps), then try again.";
/** Shaped like a server answer, so every screen shows its text. */
const notSaved = () => Object.assign(new Error(PHONE_FULL), { notSaved: true, response: { status: 507, data: { detail: PHONE_FULL } } });

let askedToKeep = false;
/** Ask the browser not to clear this app's storage when the phone runs low on space. */
function askToKeep() {
  if (askedToKeep) return;
  askedToKeep = true;
  try { navigator.storage?.persist?.().catch(() => {}); } catch { /* not available */ }
}

function changed() {
  try { window.dispatchEvent(new Event("stockbook-queue")); } catch { /* no window (tests) */ }
}

// ---------- Entries from the older app (no owner recorded) ----------
function hash(s) {
  let h = 5381;
  for (let i = 0; i < s.length; i++) h = ((h * 33) ^ s.charCodeAt(i)) >>> 0;
  return h.toString(36);
}

/** The older app's entries with a fixed name each, so moving them twice never makes copies. */
function oldEntries() {
  const seen = {};
  return read(OLD_KEY).filter((e) => e && typeof e === "object").map((e) => {
    const base = `old-${e.saved_at || ""}-${hash(JSON.stringify(e.body || e.action || {}))}`;
    seen[base] = (seen[base] || 0) + 1;
    return { ...e, key: `${base}-${seen[base]}`, legacy: true };
  });
}

/** Move the older app's entries aside (once). Nothing is deleted before its copy is saved. */
function moveOld() {
  const old = oldEntries();
  if (!old.length) return;
  const kept = read(LEGACY_KEY);
  const have = new Set(kept.map((e) => e.key));
  const found = new Date().toISOString();
  const merged = [...kept, ...old.filter((e) => !have.has(e.key)).map((e) => ({ ...e, found_at: found }))];
  // Storage full: leave them where they are; they are still treated as older entries below
  if (write(LEGACY_KEY, merged)) localStorage.removeItem(OLD_KEY);
}

/** All older entries on this phone (moved aside, or still where the older app put them). */
function legacyAll() {
  moveOld();
  const moved = read(LEGACY_KEY);
  const have = new Set(moved.map((e) => e.key));
  return [...moved, ...oldEntries().filter((e) => !have.has(e.key))].filter((e) => !isGone(e.key));
}

// ---------- This version's entries ----------
const getEntry = (key) => {
  try { const e = JSON.parse(localStorage.getItem(ENTRY + key)); return e && e.key === key && e.owner?.key ? e : null; } catch { return null; }
};
const isGone = (key) => goneHere.has(key) || localStorage.getItem(GONE + key) !== null;
const goneHere = new Set(); // for when the phone has no room even for the mark
const namesOf = (start) => {
  const out = [];
  for (let i = 0; i < localStorage.length; i++) { const k = localStorage.key(i); if (k.startsWith(start)) out.push(k.slice(start.length)); }
  return out;
};

/** Writes one entry and reads it back. False when there is no room: what was there before stays. */
function put(entry) {
  const text = JSON.stringify(entry);
  try {
    localStorage.setItem(ENTRY + entry.key, text);
    return localStorage.getItem(ENTRY + entry.key) === text;
  } catch { return false; }
}

const good = (e) => e && typeof e === "object" && e.key && e.owner?.key;
/** The lists of the version before (also when an old tab, still open, writes them again). */
const oldLists = () => [[KEY, {}], [FAILED_KEY, { refused: true }]].flatMap(([name, more]) => (
  read(name).filter((e) => good(e) && !isGone(e.key)).map((e) => ({ ...e, ...more }))));
function takeOver() {
  for (const name of [KEY, FAILED_KEY]) {
    if (localStorage.getItem(name) === null) continue;
    const more = name === FAILED_KEY ? { refused: true } : {};
    let left = read(name);
    for (const e of [...left]) {
      if (good(e) && (isGone(e.key) || getEntry(e.key) || put({ ...e, ...more, n: nextNumber() }))) left = left.filter((x) => x !== e);
    }
    if (!left.length) localStorage.removeItem(name);
    else if (left.length < read(name).length) write(name, left); // phone full: the rest is read from the list
  }
}

const byAge = (a, b) => (a.n || 0) - (b.n || 0) || (a.saved_at < b.saved_at ? -1 : a.saved_at > b.saved_at ? 1 : 0);
/** Every entry on this phone, waiting or refused, oldest first. */
function all() {
  moveOld();
  takeOver();
  const mine = namesOf(ENTRY).filter((key) => !isGone(key)).map(getEntry).filter(Boolean);
  const have = new Set(mine.map((e) => e.key));
  return [...mine, ...oldLists().filter((e) => !have.has(e.key))].sort(byAge);
}
/** Entries are sent in this order; the phone's clock can jump, a number can't. */
function nextNumber() { return Math.max(0, ...namesOf(ENTRY).map((key) => getEntry(key)?.n || 0)) + 1; }
const load = () => all().filter((e) => !e.refused);
const find = (key) => all().find((e) => e.key === key);

/** Keep these entries: all of them or none. */
function keep(entries) {
  const done = [];
  for (const e of entries) {
    if (!put(e)) { done.forEach((key) => localStorage.removeItem(ENTRY + key)); changed(); return false; }
    done.push(e.key);
  }
  changed();
  return true;
}
/** Change one entry. False when it is gone, or there is no room (then it stays as it was). */
function patch(key, change) {
  const e = find(key);
  const ok = !!e && put(typeof change === "function" ? change(e) : { ...e, ...change });
  changed();
  return ok;
}

function saveLegacy(list) {
  const ok = write(LEGACY_KEY, list);
  if (ok) { try { localStorage.removeItem(OLD_KEY); } catch { /* ignore */ } }
  changed();
  return ok;
}

/** Take an entry out of this phone's storage for good, leaving its mark. */
function drop(key) {
  const mark = () => { try { localStorage.setItem(GONE + key, String(Date.now())); return true; } catch { return false; } };
  const marked = mark(); // first: closed right after this, it is already gone
  localStorage.removeItem(ENTRY + key);
  if (!marked && !mark()) goneHere.add(key);
  for (const name of [KEY, FAILED_KEY]) { // phone full: it may still be in the old list
    const list = read(name);
    if (list.some((e) => e?.key === key)) write(name, list.filter((e) => e?.key !== key));
  }
  changed();
}

const isMine = (e) => !!(owner && e.owner && e.owner.key === owner.key);

// An entry being sent right now by the form that made it is "held": the automatic sending leaves it alone and it isn't
// shown as waiting. If the app is closed meanwhile, the hold simply runs out and the entry is sent like any other.
const HOLD_MS = 60 * 1000;
const isHeld = (e) => { const age = Date.now() - (e.hold || 0); return !!e.hold && age >= 0 && age < HOLD_MS; };
const isWaiting = (e) => isMine(e) && !isHeld(e);

/** All entries waiting on this phone (any login). Use the functions below for what a person may see. */
export const pending = () => load();
/** My new notes waiting on this phone (not the ticks / changes, not other logins', not photos of notes already sent). */
export const pendingNotes = () => load().filter((p) => p.body && !p.log_id && isWaiting(p));
/** Everything of mine that waits: notes, changes and photos, oldest first. */
export const myWaiting = () => load().filter(isWaiting);
/** How many of my entries (notes and changes) are not sent yet. */
export const mineWaiting = () => myWaiting().length;
/** Entries another login made on this phone: only the number is shown, never what they are. */
export const othersWaiting = () => load().filter((e) => !isMine(e)).length;
/** Entries saved by the older app version: nobody knows whose they are. */
export const unknownOwner = () => legacyAll().length;
/** My last few entries that waited on this phone and have reached the server, newest first. */
export const recentlySent = () => read(SENT_KEY).filter(isMine).reverse();

const SENT_KEPT = 10;
function rememberSent(item, note) {
  const { photo, hold, tries, ...e } = item;
  const all = [...read(SENT_KEY), { ...e, sent_at: new Date().toISOString(), ...(note ? { note } : {}) }];
  const mine = all.filter((x) => x.owner?.key === item.owner?.key).slice(-SENT_KEPT);
  write(SENT_KEY, all.filter((x) => x.owner?.key !== item.owner?.key || mine.includes(x))); // only a courtesy: no room, no list
}

/** Write an entry down, in the phone's database and here, for the person who made it.
 *  { stored: here (shown and sent), safe: also on the disk, confirmed by the phone }. */
async function writeDown(entries) {
  askToKeep();
  const safe = await phone.putEntries(entries);
  return { stored: keep(entries.map((e) => ({ ...e, safe }))), safe };
}

/** Keep a note to send later, without trying now. False when the phone has no room for it. */
export function enqueue(body, photoDataUrl = null) {
  const entry = { key: newKey(), body: { ...writtenNow(), ...body }, photo: photoDataUrl, saved_at: new Date().toISOString() };
  askToKeep();
  if (!owner) {
    // Nobody logged in (should not happen): keep it aside rather than guess whose it is
    return saveLegacy([...legacyAll(), { ...entry, legacy: true, found_at: new Date().toISOString() }]);
  }
  const mine = { ...entry, owner: startWork().tag, n: nextNumber() };
  phone.putEntries([mine]).then((safe) => { if (safe) patch(entry.key, { safe }); });
  return keep([mine]);
}

/** The server has it, or it was removed on purpose. If the phone's database can't be told now, the mark here keeps the
 *  entry away and the database is told later (see restore). */
async function forget(key) {
  drop(key);
  if (!await phone.remove(key)) lookedAt = 0;
}

/** Keep the photo of an entry: in the phone's database, or else inside the entry itself. Returns what to add to the
 *  entry; photo_lost when neither had room. */
async function keepPhoto(key, blob) {
  if (await phone.putPhoto(key, blob)) return { photo_kept: true };
  try { return { photo: await blobToDataUrl(blob) }; } catch { return { photo_lost: true }; }
}

const FORM_WAIT_MS = 20 * 1000;  // no answer by then: the entry is safe on the phone, let the person go on
const PHOTO_WAIT_MS = 45 * 1000;
const whyKept = (err) => {
  const status = err?.response?.status;
  if (!status) return "offline";
  return status === 401 ? "login" : "busy";
};
const WHY = {
  offline: ["No internet", "It will be sent automatically."],
  busy: ["The server is busy", "It will be sent automatically."],
  login: ["Your login has ended", "It will be sent when you log in again."],
};
/** What to tell the person about something kept. "Saved on this phone" only when that is certain. */
export function keptText({ why, safe, who }) {
  const [reason, next] = why === "switched"
    ? ["The login changed", `It was not sent. It will be sent when ${who || "the person who wrote it"} logs in here again.`] : WHY[why];
  return safe ? `${reason} — saved on this phone. ${next}`
    : `${reason}. This phone could not store it safely: keep Stockbook open until it is sent, or it may be lost. ${next}`;
}
const LOG_IN_FIRST = "Please log in again, then add this.";

let unsaved = null; // the last note that was neither sent nor kept: noting it again uses the same id, so never two copies
const sameNote = (body) => { const { client_id, noted_at, seen_server, seen_phone, ...rest } = body; return JSON.stringify(rest); };

/** Note a medicine: written on the phone first, then sent. photo: a picture, or the promise of one still being prepared.
 *  Returns { status: "sent", data, photo } or { status: "kept", why, safe, who, photo };
 *  photo is "sent", "waiting" (kept, goes later), "refused" (listed with the reason), "lost" (no room) or null.
 *  Throws when the server refuses the note, or when it could be neither sent nor kept (err.notSaved). */
export async function noteEntry(body, photo = null) {
  const who = startWork();
  if (!who) throw Object.assign(new Error(LOG_IN_FIRST), { notSaved: true, response: { status: 401, data: { detail: LOG_IN_FIRST } } });
  const again = unsaved && unsaved.owner === who.tag.key && unsaved.text === sameNote(body) ? unsaved.body : null;
  const full = { ...writtenNow(), ...body, client_id: again?.client_id || body.client_id || newClientId() };
  const key = newKey();
  const saved_at = new Date().toISOString();
  const photoBlob = await photo;
  let kept = photoBlob ? await keepPhoto(key, photoBlob) : null; // where the photo is
  const n = nextNumber();
  const entry = () => ({ key, owner: who.tag, n, body: full, saved_at, hold: Date.now(), ...kept });
  let { stored, safe } = await writeDown([entry()]);
  if (!stored && kept?.photo) { // no room for the photo inside the entry: at least the entry itself
    kept = { photo_lost: true };
    ({ stored, safe } = await writeDown([entry()]));
  }
  const letGo = async () => { // from now on it waits like any other
    if (patch(key, { hold: undefined })) safe = await phone.putEntries([find(key)]) && safe;
  };

  let data;
  try {
    ({ data } = await api.post("/logs", { ...full, sent_at: new Date().toISOString() },
      { noRetry: true, timeout: stored ? FORM_WAIT_MS : HOLD_MS, asLogin: asLoginOf(who) }));
  } catch (err) {
    if (outcomeOf(err, { body: full }) !== "stop") { await forget(key); throw err; } // refused: the form shows why
    if (!stored) {
      await forget(key);
      unsaved = { owner: who.tag.key, text: sameNote(body), body: full };
      throw notSaved();
    }
    await letGo();
    return { status: "kept", why: loginOf(who) ? whyKept(err) : "switched", who: who.tag.name, safe,
      photo: !photoBlob ? null : kept.photo_lost ? "lost" : "waiting" };
  }
  unsaved = null;
  if (!photoBlob) { await forget(key); return { status: "sent", data, photo: null }; }

  // The note is in; from here on only the photo is left to send, also after a restart
  patch(key, { log_id: data.id, hold: Date.now() });
  try {
    await sendPhoto(data.id, photoBlob, PHOTO_WAIT_MS, who, key);
    await forget(key);
    return { status: "sent", data, photo: "sent" };
  } catch (err) {
    if (kept.photo_lost || !stored) { await forget(key); return { status: "sent", data, photo: "lost" }; }
    if (outcomeOf(err, { body: full }) === "stop") { await letGo(); return { status: "sent", data, photo: "waiting", safe }; }
    refuse(key, err);
    return { status: "sent", data, photo: "refused" };
  }
}

/** Tell the person how it went (the note's own "Added" message is up to the screen). */
export function tellAboutNote(result) {
  if (result.status === "kept") toast(keptText(result), { duration: result.safe ? 6000 : 12000 });
  if (result.photo === "lost") {
    toast.error(result.status === "kept"
      ? "The entry is saved, but the photo is NOT: this phone's storage is full. Free some space and add the photo again."
      : "The entry is saved, but the photo couldn't be sent or kept on this phone. Please add the photo again.", { duration: 12000 });
  } else if (result.photo === "waiting" && result.status === "sent") {
    toast(result.safe ? "Saved. The photo is kept on this phone and will be sent automatically."
      : "Saved. The photo is still waiting: keep Stockbook open until it is sent.", { duration: 6000 });
  } else if (result.photo === "refused") {
    toast.error("Saved, but the server refused the photo. Open \"Couldn't send\" to see why.", { duration: 10000 });
  }
}

/** Note a whole list. All of it is written on the phone first, so closing the app half-way loses nothing.
 *  Returns { sent, kept, why, safe, who, refused: [{ name, reason }] }. */
export async function noteMany(bodies, onStep = () => {}) {
  const times = writtenNow();
  const saved_at = new Date().toISOString();
  const who = startWork();
  if (!who) throw Object.assign(new Error(LOG_IN_FIRST), { response: { status: 401, data: { detail: LOG_IN_FIRST } } });
  const first = nextNumber();
  const items = bodies.map((b, i) => ({ key: newKey(), owner: who.tag, n: first + i, saved_at, hold: Date.now(), body: { ...times, ...b, client_id: b.client_id || newClientId() } }));
  const { stored, safe } = await writeDown(items);
  const out = { sent: 0, kept: 0, why: null, safe, who: who.tag.name, refused: [] };
  for (const [i, item] of items.entries()) {
    let err = null;
    if (!out.why) {
      try {
        await api.post("/logs", { ...item.body, sent_at: new Date().toISOString() },
          { noRetry: true, timeout: stored ? FORM_WAIT_MS : HOLD_MS, asLogin: asLoginOf(who) });
      } catch (e) { err = e; }
    }
    if (out.why || (err && outcomeOf(err, item) === "stop")) { // no internet, or another login: the rest waits too
      out.why = out.why || (loginOf(who) ? whyKept(err) : "switched");
      if (stored) {
        patch(item.key, { hold: undefined });
        out.safe = await phone.putEntries([{ ...item, hold: undefined }]) && out.safe;
        out.kept += 1;
      } else { await forget(item.key); out.refused.push({ name: item.body.medicine_name, reason: PHONE_FULL }); }
    } else {
      if (err) out.refused.push({ name: item.body.medicine_name, reason: reasonOf(err) });
      else out.sent += 1;
      await forget(item.key);
    }
    onStep(i + 1);
  }
  return out;
}

let toldAt = 0;
const entriesOf = (a) => (a.data?.log_ids ? a.data.log_ids.map(String) : [(a.url.match(/^\/(?:logs|returns|customer-orders)\/([^/?]+)/) || [])[1]].filter(Boolean));
const names = new Map(); // entry id -> medicine, from the lists shown, so a waiting change can say what it is about
const aboutOf = (a) => { const ids = entriesOf(a); return ids.length === 1 ? names.get(ids[0]) || null : null; };
const RESTARTING = [502, 503, 504];

/** A change (tick, delete, quantity…): send it now, or keep it on the phone when there is no
 *  internet and send it later, in the same order. Returns the server's answer, or null when kept.
 *  seen: what the person was looking at (conflict.js). about: what it is about, for the waiting list.
 *  first: written on the phone BEFORE it is sent (money, orders, returns), so closing the app half-way loses nothing. */
const onTheWay = new Map();
export function sendOrKeep(method, url, data, params, more = {}) {
  if (!more.first) return sendOrKeepOnce(method, url, data, params, more);
  // Pressed twice: the second press is the first one again. Entered once more after the answer, it is a new one.
  const text = JSON.stringify([owner?.key, method, url, data ?? null, params ?? null]);
  if (!onTheWay.has(text)) onTheWay.set(text, sendOrKeepOnce(method, url, data, params, more).finally(() => onTheWay.delete(text)));
  return onTheWay.get(text);
}
async function sendOrKeepOnce(method, url, data, params, { seen, about: said, first = false } = {}) {
  // Money carries the moment it was written down, so that the server can tell the right day even if this phone's clock is wrong
  if (method === "post" && url.startsWith("/credit/")) data = { ...writtenNow(), ...data };
  const action = { method, url, data: data ?? null, params: params ?? null, ...(seen ? { seen } : {}) };
  const who = startWork();
  if (!who) return (await api.request({ method, url, data, params, seen, noRetry: true })).data; // nobody to keep it for
  const about = said || aboutOf(action);
  const key = newKey(); // also sent along the first time: if only the answer gets lost, the server knows the change again
  const keepIt = async () => {
    const entry = { key, owner: who.tag, n: nextNumber(), action, about, saved_at: new Date().toISOString() };
    const { stored, safe } = await writeDown([entry]);
    if (!stored) { await forget(entry.key); throw notSaved(); }
    return safe;
  };
  // Just opened: an older change may still have to be put back from the phone's database
  if (lookedFor !== who.tag.key) await lookOnce(who);
  // An earlier change to the same entry still waits here: this one goes after it, or the older one would win
  const ids = new Set(entriesOf(action));
  if (load().some((e) => e.owner.key === who.tag.key && e.action && entriesOf(e.action).some((id) => ids.has(id)))) {
    await keepIt();
    flush().catch(() => {});
    return null;
  }
  const early = first && (await writeDown([{ key, owner: who.tag, n: nextNumber(), action, about, saved_at: new Date().toISOString(), hold: Date.now() }])).stored;
  try {
    const res = await api.request({ method, url, data, params, seen, noRetry: true, asLogin: asLoginOf(who), changeKey: key, ...(first ? { timeout: FORM_WAIT_MS } : {}) });
    if (early) await forget(key);
    return res.data;
  } catch (err) {
    const refused = (!err.switched && !isNetworkError(err) && outcomeOf(err, { action }) !== "stop")
      || (loginOf(who) && !isNetworkError(err) && !RESTARTING.includes(err.response?.status));
    if (early && refused) await forget(key); // the screen shows why
    if (loginOf(who) && !isNetworkError(err) && !RESTARTING.includes(err.response?.status)) throw err;
    if (!err.switched && !isNetworkError(err) && outcomeOf(err, { action }) !== "stop") throw err; // refused, whoever is here now
    const safe = await keepIt();
    if (first || Date.now() - toldAt > 8000) {
      toldAt = Date.now();
      toast(keptText({ why: loginOf(who) ? whyKept(err) : "switched", safe, who: who.tag.name }), { duration: safe ? 5000 : 12000 });
    }
    return null;
  }
}

/** Today's notes as the server sent them, with the changes still waiting on this phone put on top,
 *  so a tick or delete made offline doesn't jump back when the list is refreshed. */
export function withPendingChanges(logs) {
  if (Array.isArray(logs)) { names.clear(); logs.forEach((l) => names.set(String(l.id), l.medicine_name)); }
  const acts = load().filter((p) => p.action && isMine(p)).map((p) => p.action);
  if (!acts.length || !Array.isArray(logs)) return logs;
  let out = logs;
  const edit = (id, patch) => { out = out.map((l) => (l.id === id ? { ...l, ...patch } : l)); };
  for (const a of acts) {
    const m = a.url.match(/^\/logs\/([^/?]+)(\/[a-z-]+)?$/);
    const d = a.data || {};
    if (a.method === "post" && a.url === "/logs/order-bulk") {
      const ids = new Set(d.log_ids || []);
      out = out.map((l) => {
        if (!ids.has(l.id)) return l;
        if (d.ordered && !l.ordered_supplier_id) return { ...l, ordered_supplier_id: d.supplier_id };
        if (!d.ordered && l.ordered_supplier_id === d.supplier_id) return { ...l, ordered_supplier_id: null, ordered_supplier_name: null };
        return l;
      });
    } else if (m) {
      const [, id, sub] = m;
      if (a.method === "delete" && !sub) out = out.filter((l) => l.id !== id);
      else if (a.method === "put" && sub === "/order") edit(id, { ordered_supplier_id: d.supplier_id || null, ...(d.supplier_id ? {} : { ordered_supplier_name: null }) });
      else if (a.method === "put" && sub === "/urgent") edit(id, { urgent: !!d.urgent });
      else if (a.method === "put" && !sub) edit(id, d);
    }
  }
  return out;
}

export const isNetworkError = (err) => !err?.response;

function dataUrlToBlob(dataUrl) {
  const [head, b64] = dataUrl.split(",");
  const mime = (head.match(/data:(.*?);/) || [])[1] || "image/jpeg";
  const bin = atob(b64);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  return new Blob([arr], { type: mime });
}

export function blobToDataUrl(blob) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = reject;
    r.readAsDataURL(blob);
  });
}

// ---------- Entries the server refused ----------
/** My refused entries, with the reason, newest last. */
export const failed = () => all().filter((e) => e.refused && isMine(e));

/** Put a refused entry back in the queue (only its maker can). */
export function retryFailed(key) {
  const item = find(key);
  if (!item?.refused || !isMine(item)) return false;
  return patch(key, ({ refused, reason, status, failed_at, tries, conflict, both, ask_admin, other, ...entry }) => ({
    ...entry, n: nextNumber(), safe: false, checked: Date.now(), ...(other ? { send_key: newKey() } : {}) }));
}

/** A conflict, after the person looked at both values: "mine" sends the change again, "theirs" keeps what the other person
 *  saved (the other fields of a form are still sent). True when something was put back in the queue. */
export function settleConflict(key, choice) {
  const item = find(key);
  if (!item?.both || !isMine(item)) return false;
  if (choice === "mine" && item.ask_admin) return false; // money: the server wouldn't take it either
  const next = settled(item.action, item.both, choice);
  if (!next) { removeFailed(key); return false; }
  return patch(key, ({ refused, reason, status, failed_at, tries, conflict, both, ask_admin, ...entry }) => ({
    ...entry, n: nextNumber(), safe: false, checked: Date.now(), action: { ...entry.action, data: entry.action.data === null ? null : next.data, seen: next.seen } }));
}

/** Remove a refused entry for good (only its maker can; the screen asks first). */
export function removeFailed(key) {
  const item = find(key);
  if (!item?.refused || !isMine(item)) return false;
  forget(key);
  return true;
}

/** The entry of this phone changed or deleted meanwhile by someone else, or the server and the phone disagree. */
const isConflict = (item, status) => status === 409 || (status === 404 && !!(item.action || item.log_id));

function refuse(key, err) {
  const status = err?.response?.status || 0;
  return patch(key, ({ hold, ...item }) => {
    const conflict = isConflict(item, status);
    const gone = conflict && status === 404;
    const { fields: both, ask_admin } = conflictOf(err) || {};
    const other = !!err?.response?.headers?.["x-stockbook-other-change"]; // its number already stands for something else
    return { ...item, ...(both ? { both } : {}), ...(ask_admin ? { ask_admin } : {}), ...(other ? { other } : {}), refused: true, status, failed_at: new Date().toISOString(), ...(conflict ? { conflict: true } : {}),
      reason: gone ? (item.log_id ? "The entry was deleted before its photo arrived." : "The entry was deleted before this change arrived.") : reasonOf(err) };
  });
}

// ---------- Older entries: review by a shop admin, never automatic ----------
/** A shop admin may look at them; everyone else only sees how many there are. */
export const reviewUnknown = () => (owner && owner.admin ? legacyAll() : []);

/** Admin: the older entries as a file (to keep, or to check with the shop before adding anything). */
export function exportUnknown() {
  if (!owner || !owner.admin) return null;
  const list = legacyAll().map(({ photo, ...e }) => ({ ...e, had_photo: !!photo }));
  return JSON.stringify({ app: "Stockbook", kind: "older offline entries (maker not known)",
    exported_at: new Date().toISOString(), entries: list }, null, 2);
}

/** Admin, by an explicit choice for ONE entry: "this is my shop's" — it is then sent under the admin's own
 *  login (the server records the admin as the maker). Never called automatically. */
export function adoptUnknown(key) {
  if (!owner || !owner.admin) return false;
  const list = legacyAll();
  const item = list.find((e) => e.key === key);
  if (!item) return false;
  const { legacy, found_at, ...entry } = item;
  const mine = { ...entry, key: `own-${key}`, owner: startWork().tag, n: nextNumber(), adopted_at: new Date().toISOString() };
  // The older app didn't write the time inside the entry, only next to it
  if (mine.body && !mine.body.noted_at && mine.saved_at) mine.body = { ...mine.body, noted_at: mine.saved_at };
  // The name follows from the old one: chosen in two tabs at once, it is still one entry
  if (!isGone(mine.key) && !keep([mine])) return false; // no room: it stays with the older ones
  drop(key);
  saveLegacy(legacyAll());
  return true;
}

/** Admin: delete one older entry nobody can claim (the screen asks first). */
export function discardUnknown(key) {
  if (!owner || !owner.admin) return false;
  const list = legacyAll();
  if (!list.some((e) => e.key === key)) return false;
  drop(key); // the mark keeps it away even if another tab writes the old list again
  saveLegacy(legacyAll());
  return true;
}

// ---------- Sending ----------
const reasonOf = (err) => {
  const d = err?.response?.data?.detail;
  if (typeof d === "string" && d.trim()) return d.trim();
  if (Array.isArray(d) && d[0]?.msg) return d.map((x) => x.msg).join(" ");
  if (d && typeof d.msg === "string") return d.msg;
  return `Refused by the server (${err?.response?.status || "?"})`;
};

/** What to do after a failed send: "stop" (keep, try later), "gone" (already done), "failed" (refused). */
function outcomeOf(err, item) {
  if (err?.switched) return "stop";                                   // another login now: it waits for its maker
  const status = err?.response?.status;
  if (!err?.response) return "stop";                                  // no internet
  if (status === 401) return "stop";                                  // login ended: keep until they log in
  if (status === 408 || status === 425 || status === 429 || status >= 500) return "stop"; // busy / restarting
  if (status === 404 && item.action && item.action.method === "delete") return "gone"; // already deleted
  return "failed";
}

async function sendPhoto(logId, blob, timeout, who, key) {
  const asLogin = asLoginOf(who);
  const fd = new FormData();
  fd.append("file", blob, "photo.jpg");
  await api.post(`/logs/${logId}/photo`, fd, { headers: { "Content-Type": "multipart/form-data" }, noRetry: true, timeout, asLogin, changeKey: `${key}-photo` });
}

/** Sends one waiting entry, only as the person who started the sending. Returns a remark for the person, if there is one. */
async function send(item, who) {
  if (item.action) {
    await api.request({ ...item.action, data: item.action.data ?? undefined, params: item.action.params ?? undefined, noRetry: true, askConflict: false, timeout: HOLD_MS, asLogin: asLoginOf(who), changeKey: item.send_key || item.key, checked: !!item.checked });
    return null;
  }
  const hasPhoto = !!(item.photo || item.photo_kept);
  let logId = item.log_id;
  if (!logId) {
    const { data } = await api.post("/logs", { ...item.body, sent_at: new Date().toISOString() }, { noRetry: true, timeout: HOLD_MS, asLogin: asLoginOf(who) });
    if (!hasPhoto) return item.photo_lost ? "without its photo (the phone was full)" : null;
    logId = data.id;
    patch(item.key, { log_id: logId, tries: 0 }); // from here on only the photo is left, also after a restart
    item.log_id = logId;
  }
  let blob;
  try { blob = item.photo ? dataUrlToBlob(item.photo) : await phone.photo(item.key); }
  catch { // the phone's own storage is busy: tried again like a busy server, and shown if it never works
    throw Object.assign(new Error("photo"), { response: { status: 503, data: {} }, why: "This phone couldn't read the photo. Close the app fully, open it and try again." });
  }
  if (!blob) return "without its photo (the phone no longer has it)";
  await sendPhoto(logId, blob, 2 * HOLD_MS, who, item.key);
  return null;
}

const MARK_HERE_MS = 2 * 86400 * 1000;  // longer than any tab or late write could still know the entry
const MARK_PHONE_MS = 7 * 86400 * 1000; // longer than an old list could still be on the disk
const LOOK_AGAIN_MS = 12 * 3600 * 1000;
const olderThan = (at, ms) => Math.abs(Date.now() - Number(at)) > ms; // also when the phone's clock was changed

/** Compare this list with the phone's database:
 *  - entries whose copy is there but that are missing here (the app was closed at a bad moment) are put back; the server
 *    never adds the same entry twice;
 *  - entries marked there as sent or removed are taken out here, and the other way round;
 *  - old marks are cleared away.
 *  Returns "done", "later" (something is still being sent, or no room) or "unread" (the database didn't answer). */
async function restore(who) {
  const rows = await phone.entries();
  if (!rows) return "unread";
  if (!loginOf(who)) return "later";
  rows.filter((r) => r.gone && (getEntry(r.key) || oldLists().some((e) => e.key === r.key))).forEach((r) => drop(r.key));
  const copies = rows.filter((r) => r.entry);
  const told = await Promise.all(copies.filter((r) => isGone(r.key)).map((r) => phone.remove(r.key)));
  if (!loginOf(who)) return "later";
  const mine = copies.map((r) => r.entry).filter((e) => e.owner?.key === who.tag.key && !isGone(e.key));
  const have = new Map(all().map((e) => [e.key, e]));
  const missing = mine.filter((e) => !have.has(e.key));
  const back = missing.filter((e) => !isHeld(e)); // held: another window may be sending it now
  const stored = back.every((e) => { const { hold, ...entry } = e; return put({ ...entry, safe: true }); });
  // Let go in the copy already, but the list still says "being sent" (closed before that was written)
  mine.filter((e) => !e.hold && have.has(e.key) && isHeld(have.get(e.key))).forEach((e) => patch(e.key, { hold: undefined }));
  changed();

  const live = new Set(copies.map((r) => r.key));
  namesOf(GONE).filter((key) => !live.has(key) && olderThan(localStorage.getItem(GONE + key), MARK_HERE_MS)).forEach((key) => localStorage.removeItem(GONE + key));
  const old = rows.filter((r) => r.gone && olderThan(r.gone, MARK_PHONE_MS)).map((r) => r.key);
  if (old.length) await phone.dropMarks(old);
  return stored && back.length === missing.length && told.every(Boolean) ? "done" : "later";
}
let lookedFor = null; // compared for this login since the app was opened
let lookedAt = 0;
let unread = 0;
let looking = null;
const UNREAD_TRIES = 3;

/** Compare once per login (and now and then). False: the phone's database couldn't be read, so a change shown as waiting
 *  may have been sent already. */
async function lookOnce(who) {
  if (lookedFor === who.tag.key && lookedAt && !olderThan(lookedAt, LOOK_AGAIN_MS)) return true;
  looking = looking || restore(who).finally(() => { looking = null; });
  const result = await looking;
  if (result === "done" && loginOf(who)) { lookedFor = who.tag.key; lookedAt = Date.now(); }
  if (result !== "unread") { unread = 0; return true; }
  unread += 1;
  return unread > UNREAD_TRIES; // broken for good: go on without it
}

/** Entries that are only here so far get their safe copy as soon as the phone's database works. */
async function makeSafe(who) {
  const weak = all().filter((e) => e.owner.key === who.tag.key && !e.safe && !isHeld(e));
  if (weak.length && await phone.putEntries(weak)) weak.forEach((e) => patch(e.key, { safe: true }));
}

// The server remembers for 400 days which changes it has done. An older one could be done twice, so a person looks first.
const MAX_AGE_MS = 365 * 86400 * 1000;
export const TOO_OLD = "This was written more than a year ago, so Stockbook can't tell whether it was already saved. It was NOT sent. Look in the book first: if it is missing, try again; if it is there, remove this entry.";
const tooOld = (item) => { const at = item.checked || Date.parse(item.saved_at); return at > 0 && Date.now() - at > MAX_AGE_MS; };

const MAX_SERVER_TRIES = 30; // about 7 minutes of retries every 15 s, or many app openings

let flushing = false;

/** Send my waiting entries, oldest first. Returns how many went (or were already done).
 *  Other logins' entries and older entries without an owner are never touched. */
export async function flush() {
  if (flushing || !owner) return 0;
  flushing = true;
  const who = startWork();
  const run = async () => {
    let sent = 0;
    const sure = await lookOnce(who);
    for (;;) {
      if (!loginOf(who)) break; // logged out or switched while sending
      const item = load().find((e) => e.owner.key === who.tag.key && !isHeld(e) && (sure || !e.action));
      if (!item) break;
      if (tooOld(item)) {
        if (!refuse(item.key, { response: { status: 0, data: { detail: TOO_OLD } } })) break;
        continue;
      }
      let outcome = "sent";
      let error = null;
      let note = null;
      try { note = await send(item, who); } catch (err) { error = err; outcome = outcomeOf(err, item); }
      if (outcome === "stop") {
        if (!loginOf(who)) break; // whatever was answered, it is not about the person here now
        const status = error?.response?.status;
        // The login has ended: go to the login page, or the entry would wait here without anyone knowing why
        if (status === 401) window.dispatchEvent(new Event("stockbook-login-ended"));
        if (status && status !== 401) {
          // Server busy or failing: count it, and after many tries show it instead of blocking the rest forever
          const tries = (item.tries || 0) + 1;
          if (tries < MAX_SERVER_TRIES) { patch(item.key, { tries }); break; }
          error = Object.assign(new Error("server"), { response: { status, data: { detail: error.why || `The server kept failing (${status}). Try again later or ask for help.` } } });
          outcome = "failed";
        } else break;
      }
      if (outcome === "failed") {
        if (!refuse(item.key, error)) break; // no room to note the reason: it stays in the queue
        continue;
      }
      sent += 1;
      await forget(item.key);
      rememberSent(item, note);
    }
    await makeSafe(who);
    return sent;
  };
  try {
    // Two open tabs on one computer: only one sends at a time
    if (typeof navigator !== "undefined" && navigator.locks?.request) {
      return await navigator.locks.request("stockbook-offline-queue", { ifAvailable: true }, (lock) => (lock ? run() : 0));
    }
    return await run();
  } finally { flushing = false; }
}

// Something changed in another tab: this one shows it too
if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => { if (!e.key || e.key.startsWith(ENTRY) || e.key.startsWith(GONE)) changed(); });
}

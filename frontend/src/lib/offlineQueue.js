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
//
// Storage: this version keeps its entries under NEW names. The older app only reads "stockbook-offline-queue",
// so if an older copy of the app ever runs again on this phone (cached page, rollback) it cannot send
// this version's entries, nor the older entries that were moved aside.
import { toast } from "sonner";
import { api } from "./api";
import { phone } from "./phoneStore";
import { writtenNow } from "./phoneClock";

const KEY = "stockbook-offline-queue-v2";         // this version's entries, each with its owner
const FAILED_KEY = "stockbook-offline-failed-v2"; // refused by the server, kept with the reason
const SENT_KEY = "stockbook-offline-sent-v2";     // the last few that waited here and then went, to show the person
const OLD_KEY = "stockbook-offline-queue";        // the older app's entries (no owner recorded)
const LEGACY_KEY = "stockbook-offline-legacy";    // the older app's entries, moved aside for review

let owner = null; // who is logged in now: { key: "<shop id>:<user id>", name, shop, admin }

/** Called by the login code whenever the logged-in person changes (null = logged out). */
export function setQueueOwner(user) {
  if (!user || !user.id) owner = null;
  else {
    const shopId = user.shop && typeof user.shop === "object" ? user.shop.id : user.shop;
    owner = { key: `${shopId ?? ""}:${user.id}`, name: user.name || user.username || "",
      shop: (user.shop && user.shop.name) || "", admin: user.role === "admin" };
  }
  changed();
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
  return [...moved, ...oldEntries().filter((e) => !have.has(e.key))];
}

function load() {
  moveOld();
  return read(KEY).filter((e) => e && typeof e === "object" && e.key && e.owner && e.owner.key);
}

function save(list) { const ok = write(KEY, list); changed(); return ok; }
function saveLegacy(list) {
  const ok = write(LEGACY_KEY, list);
  if (ok) { try { localStorage.removeItem(OLD_KEY); } catch { /* ignore */ } }
  changed();
  return ok;
}
const patch = (key, change) => save(load().map((e) => (e.key === key ? { ...e, ...change } : e)));

/** Move an entry from one list to another. It is never in neither: if there is no room for the new place, it stays. */
function move(from, to, key, change) {
  const source = read(from);
  const item = source.find((e) => e.key === key);
  if (!item) return false;
  const rest = source.filter((e) => e.key !== key);
  const target = [...read(to).filter((e) => e.key !== key), change(item)];
  let ok = write(to, target);
  if (ok) write(from, rest);
  else {
    write(from, rest); // full: make its own room first
    ok = write(to, target);
    if (!ok) write(from, source);
  }
  changed();
  return ok;
}

const ownerTag = () => (owner ? { key: owner.key, name: owner.name, shop: owner.shop } : null);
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

/** Keep an entry on the phone. False when the phone has no room for it. */
function add(entry) {
  askToKeep();
  if (!owner) {
    // Nobody logged in (should not happen): keep it aside rather than guess whose it is
    return saveLegacy([...legacyAll(), { ...entry, legacy: true, found_at: new Date().toISOString() }]);
  }
  return save([...load(), { ...entry, owner: ownerTag() }]);
}

/** Keep a note to send later, without trying now. False when the phone has no room for it. */
export function enqueue(body, photoDataUrl = null) {
  const entry = { key: newKey(), body: { ...writtenNow(), ...body }, photo: photoDataUrl, saved_at: new Date().toISOString() };
  if (owner) phone.putEntries([{ ...entry, owner: ownerTag() }]);
  return add(entry);
}

/** The server has it (or it was removed on purpose). The second copy goes first: if the app is closed in between, the
 *  entry is sent once more, which the server recognises, instead of coming back later. */
async function forget(key) {
  await phone.remove(key);
  save(load().filter((e) => e.key !== key));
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
export const KEPT_TEXT = {
  offline: "No internet — saved on this phone. It will be sent automatically.",
  busy: "The server is busy — saved on this phone. It will be sent automatically.",
  login: "Your login has ended — saved on this phone. It will be sent when you log in again.",
};

let unsaved = null; // the last note that was neither sent nor kept: noting it again uses the same id, so never two copies
const sameNote = (body) => { const { client_id, noted_at, seen_server, seen_phone, ...rest } = body; return JSON.stringify(rest); };

/** Note a medicine: written on the phone first, then sent.
 *  Returns { status: "sent", data, photo } or { status: "kept", why, photo };
 *  photo is "sent", "waiting" (kept, goes later), "refused" (listed with the reason), "lost" (no room) or null.
 *  Throws when the server refuses the note, or when it could be neither sent nor kept (err.notSaved). */
export async function noteEntry(body, photoBlob = null) {
  const again = unsaved && unsaved.text === sameNote(body) ? unsaved.body : null;
  const full = { ...writtenNow(), ...body, client_id: again?.client_id || body.client_id || newClientId() };
  const key = newKey();
  const saved_at = new Date().toISOString();
  let kept = null; // where the photo is
  if (photoBlob) kept = owner ? await keepPhoto(key, photoBlob) : { photo_lost: true };
  const entry = () => ({ key, body: full, saved_at, hold: Date.now(), ...kept });
  const tag = ownerTag();
  const copy = (e) => (tag ? phone.putEntries([{ ...e, owner: tag }]) : null);
  await copy(entry());
  let stored = add(entry());
  if (!stored && kept?.photo) { // no room for the photo inside the entry: at least the entry itself
    kept = { photo_lost: true };
    await copy(entry());
    stored = add(entry());
  }
  const letGo = async () => { patch(key, { hold: undefined }); await copy({ ...entry(), hold: undefined }); }; // from now on it waits like any other

  let data;
  try {
    ({ data } = await api.post("/logs", { ...full, sent_at: new Date().toISOString() },
      { noRetry: true, timeout: stored ? FORM_WAIT_MS : HOLD_MS }));
  } catch (err) {
    if (outcomeOf(err, { body: full }) !== "stop") { await forget(key); throw err; } // refused: the form shows why
    if (!stored) {
      await forget(key);
      unsaved = { text: sameNote(body), body: full };
      throw notSaved();
    }
    await letGo();
    return { status: "kept", why: whyKept(err), photo: !photoBlob ? null : kept.photo_lost ? "lost" : "waiting" };
  }
  unsaved = null;
  if (!photoBlob) { await forget(key); return { status: "sent", data, photo: null }; }

  // The note is in; from here on only the photo is left to send, also after a restart
  patch(key, { log_id: data.id, hold: Date.now() });
  try {
    await sendPhoto(data.id, photoBlob, PHOTO_WAIT_MS);
    await forget(key);
    return { status: "sent", data, photo: "sent" };
  } catch (err) {
    if (kept.photo_lost || !stored) { await forget(key); return { status: "sent", data, photo: "lost" }; }
    if (outcomeOf(err, { body: full }) === "stop") { await letGo(); return { status: "sent", data, photo: "waiting" }; }
    refuse(key, err);
    return { status: "sent", data, photo: "refused" };
  }
}

/** Tell the person how it went (the note's own "Added" message is up to the screen). */
export function tellAboutNote(result) {
  if (result.status === "kept") toast(KEPT_TEXT[result.why], { duration: 6000 });
  if (result.photo === "lost") {
    toast.error(result.status === "kept"
      ? "The entry is saved, but the photo is NOT: this phone's storage is full. Free some space and add the photo again."
      : "The entry is saved, but the photo couldn't be sent or kept on this phone. Please add the photo again.", { duration: 12000 });
  } else if (result.photo === "waiting" && result.status === "sent") {
    toast("Saved. The photo is kept on this phone and will be sent automatically.", { duration: 6000 });
  } else if (result.photo === "refused") {
    toast.error("Saved, but the server refused the photo. Open \"Couldn't send\" to see why.", { duration: 10000 });
  }
}

/** Note a whole list. All of it is written on the phone first, so closing the app half-way loses nothing.
 *  Returns { sent, kept, why, refused: [{ name, reason }] }. */
export async function noteMany(bodies, onStep = () => {}) {
  const times = writtenNow();
  const saved_at = new Date().toISOString();
  const tag = ownerTag();
  if (!tag) throw notSaved();
  const items = bodies.map((b) => ({ key: newKey(), owner: tag, saved_at, hold: Date.now(), body: { ...times, ...b, client_id: b.client_id || newClientId() } }));
  askToKeep();
  await phone.putEntries(items);
  const stored = save([...load(), ...items]);
  const out = { sent: 0, kept: 0, why: null, refused: [] };
  for (const [i, item] of items.entries()) {
    let err = null;
    if (!out.why) {
      try {
        await api.post("/logs", { ...item.body, sent_at: new Date().toISOString() }, { noRetry: true, timeout: stored ? FORM_WAIT_MS : HOLD_MS });
      } catch (e) { err = e; }
    }
    if (out.why || (err && outcomeOf(err, item) === "stop")) { // no internet: the rest waits too
      out.why = out.why || whyKept(err);
      if (stored) { patch(item.key, { hold: undefined }); await phone.putEntries([{ ...item, hold: undefined }]); out.kept += 1; }
      else { await forget(item.key); out.refused.push({ name: item.body.medicine_name, reason: PHONE_FULL }); }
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
const entriesOf = (a) => (a.data?.log_ids ? a.data.log_ids.map(String) : [(a.url.match(/^\/logs\/([^/?]+)/) || [])[1]].filter(Boolean));
const names = new Map(); // entry id -> medicine, from the lists shown, so a waiting change can say what it is about
const aboutOf = (a) => { const ids = entriesOf(a); return ids.length === 1 ? names.get(ids[0]) || null : null; };
const RESTARTING = [502, 503, 504];

/** A change (tick, delete, quantity…): send it now, or keep it on the phone when there is no
 *  internet and send it later, in the same order. Returns the server's answer, or null when kept. */
export async function sendOrKeep(method, url, data, params) {
  const action = { method, url, data: data ?? null, params: params ?? null };
  const keep = async () => {
    const entry = { key: newKey(), action, about: aboutOf(action), saved_at: new Date().toISOString() };
    const tag = ownerTag();
    if (tag) await phone.putEntries([{ ...entry, owner: tag }]);
    if (!add(entry)) { await phone.remove(entry.key); throw notSaved(); }
    // The second copy of a change is only for the first moments: put back much later, it could undo a newer change
    setTimeout(() => phone.remove(entry.key), HOLD_MS);
  };
  // An earlier change to the same entry still waits here: this one goes after it, or the older one would win
  const ids = new Set(entriesOf(action));
  if (load().some((e) => isMine(e) && e.action && entriesOf(e.action).some((id) => ids.has(id)))) {
    await keep();
    flush().catch(() => {});
    return null;
  }
  try {
    const res = await api.request({ method, url, data, params, noRetry: true });
    return res.data;
  } catch (err) {
    if (!isNetworkError(err) && !RESTARTING.includes(err.response?.status)) throw err;
    await keep();
    if (Date.now() - toldAt > 8000) { toldAt = Date.now(); toast(KEPT_TEXT[whyKept(err)], { duration: 5000 }); }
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
export const failed = () => read(FAILED_KEY).filter(isMine);

/** Put a refused entry back in the queue (only its maker can). */
export function retryFailed(key) {
  const item = read(FAILED_KEY).find((e) => e.key === key);
  if (!item || !isMine(item)) return false;
  return move(FAILED_KEY, KEY, key, ({ reason, status, failed_at, tries, conflict, ...entry }) => entry);
}

/** Remove a refused entry for good (only its maker can; the screen asks first). */
export function removeFailed(key) {
  const all = read(FAILED_KEY);
  const item = all.find((e) => e.key === key);
  if (!item || !isMine(item)) return false;
  const finish = () => { write(FAILED_KEY, read(FAILED_KEY).filter((e) => e.key !== key)); changed(); };
  phone.remove(key).then(finish, finish); // the second copy first, or it would bring the entry back
  return true;
}

/** The entry of this phone changed or deleted meanwhile by someone else, or the server and the phone disagree. */
const isConflict = (item, status) => status === 409 || (status === 404 && !!(item.action || item.log_id));

function refuse(key, err) {
  const status = err?.response?.status || 0;
  return move(KEY, FAILED_KEY, key, ({ hold, ...item }) => {
    const conflict = isConflict(item, status);
    const gone = conflict && status === 404;
    return { ...item, status, failed_at: new Date().toISOString(), ...(conflict ? { conflict: true } : {}),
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
  const mine = { ...entry, key: newKey(), owner: ownerTag(), adopted_at: new Date().toISOString() };
  // The older app didn't write the time inside the entry, only next to it
  if (mine.body && !mine.body.noted_at && mine.saved_at) mine.body = { ...mine.body, noted_at: mine.saved_at };
  if (!save([...load(), mine])) return false; // no room: it stays with the older ones
  saveLegacy(list.filter((e) => e.key !== key));
  return true;
}

/** Admin: delete one older entry nobody can claim (the screen asks first). */
export function discardUnknown(key) {
  if (!owner || !owner.admin) return false;
  const list = legacyAll();
  if (!list.some((e) => e.key === key)) return false;
  return saveLegacy(list.filter((e) => e.key !== key));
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
  const status = err?.response?.status;
  if (!err?.response) return "stop";                                  // no internet
  if (status === 401) return "stop";                                  // login ended: keep until they log in
  if (status === 408 || status === 425 || status === 429 || status >= 500) return "stop"; // busy / restarting
  if (status === 404 && item.action && item.action.method === "delete") return "gone"; // already deleted
  return "failed";
}

async function sendPhoto(logId, blob, timeout) {
  const fd = new FormData();
  fd.append("file", blob, "photo.jpg");
  await api.post(`/logs/${logId}/photo`, fd, { headers: { "Content-Type": "multipart/form-data" }, noRetry: true, timeout });
}

/** Sends one waiting entry. Returns a remark for the person, if there is one. */
async function send(item) {
  if (item.action) {
    await api.request({ ...item.action, data: item.action.data ?? undefined, params: item.action.params ?? undefined, noRetry: true, timeout: HOLD_MS });
    return null;
  }
  const hasPhoto = !!(item.photo || item.photo_kept);
  let logId = item.log_id;
  if (!logId) {
    const { data } = await api.post("/logs", { ...item.body, sent_at: new Date().toISOString() }, { noRetry: true, timeout: HOLD_MS });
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
  await sendPhoto(logId, blob, 2 * HOLD_MS);
  return null;
}

/** Entries whose second copy is on the phone but that are in no list (the app was closed at a bad moment, or an older
 *  app version ran meanwhile) are put back; the server never adds the same entry twice. False: look again later. */
async function restore() {
  const me = owner?.key;
  const copies = (await phone.entries()).filter((e) => e?.owner?.key === me);
  if (!copies.length) return true;
  if (!owner || owner.key !== me) return false;
  const have = new Set([...load(), ...read(FAILED_KEY)].map((e) => e.key));
  const missing = copies.filter((e) => !have.has(e.key));
  const back = missing.filter((e) => !isHeld(e)).map(({ hold, ...e }) => e); // held: another window may be sending it now
  if (back.length && !save([...load(), ...back].sort((a, b) => (a.saved_at < b.saved_at ? -1 : a.saved_at > b.saved_at ? 1 : 0)))) return false;
  // Let go in the second copy already, but the list still says "being sent" (closed before that was written)
  const free = new Set(copies.filter((e) => !e.hold).map((e) => e.key));
  if (load().some((e) => isHeld(e) && free.has(e.key))) save(load().map((e) => (free.has(e.key) ? { ...e, hold: undefined } : e)));
  // Changes that made it into the list no longer need their second copy
  await Promise.all(copies.filter((e) => e.action && have.has(e.key)).map((e) => phone.remove(e.key)));
  return back.length === missing.length;
}
let restoredFor = null; // looked for this login since the app was opened

const MAX_SERVER_TRIES = 30; // about 7 minutes of retries every 15 s, or many app openings

let flushing = false;

/** Send my waiting entries, oldest first. Returns how many went (or were already done).
 *  Other logins' entries and older entries without an owner are never touched. */
export async function flush() {
  if (flushing || !owner) return 0;
  flushing = true;
  const run = async () => {
    const me = owner && owner.key;
    let sent = 0;
    if (restoredFor !== me && await restore()) restoredFor = me;
    for (;;) {
      if (!owner || owner.key !== me) break; // logged out or switched while sending
      const item = load().find((e) => e.owner.key === me && !isHeld(e));
      if (!item) break;
      let outcome = "sent";
      let error = null;
      let note = null;
      try { note = await send(item); } catch (err) { error = err; outcome = outcomeOf(err, item); }
      if (outcome === "stop") {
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

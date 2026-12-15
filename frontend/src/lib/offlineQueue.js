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
//
// Storage: this version keeps its entries under NEW names. The older app only reads "stockbook-offline-queue",
// so if an older copy of the app ever runs again on this phone (cached page, rollback) it cannot send
// this version's entries, nor the older entries that were moved aside.
import { toast } from "sonner";
import { api } from "./api";

const KEY = "stockbook-offline-queue-v2";         // this version's entries, each with its owner
const FAILED_KEY = "stockbook-offline-failed-v2"; // refused by the server, kept with the reason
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

function write(key, list) {
  try { localStorage.setItem(key, JSON.stringify(list)); }
  catch {
    // Phone storage full (big photos): keep the entries, drop their photos
    localStorage.setItem(key, JSON.stringify(list.map(({ photo, ...rest }) => rest)));
  }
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
  try {
    localStorage.setItem(LEGACY_KEY, JSON.stringify(merged));
    localStorage.removeItem(OLD_KEY);
  } catch { /* storage full: leave them where they are; they are still treated as older entries below */ }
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

function save(list) { write(KEY, list); changed(); }
function saveFailed(list) { write(FAILED_KEY, list); changed(); }
function saveLegacy(list) {
  write(LEGACY_KEY, list);
  try { localStorage.removeItem(OLD_KEY); } catch { /* ignore */ }
  changed();
}

const ownerTag = () => (owner ? { key: owner.key, name: owner.name, shop: owner.shop } : null);
const isMine = (e) => !!(owner && e.owner && e.owner.key === owner.key);

/** All entries waiting on this phone (any login). Use the functions below for what a person may see. */
export const pending = () => load();
/** My new notes waiting on this phone (not the ticks / changes, not other logins'). */
export const pendingNotes = () => load().filter((p) => p.body && isMine(p));
/** How many of my entries (notes and changes) are not sent yet. */
export const mineWaiting = () => load().filter(isMine).length;
/** Entries another login made on this phone: only the number is shown, never what they are. */
export const othersWaiting = () => load().filter((e) => !isMine(e)).length;
/** Entries saved by the older app version: nobody knows whose they are. */
export const unknownOwner = () => legacyAll().length;

function add(entry) {
  if (!owner) {
    // Nobody logged in (should not happen): keep it aside rather than guess whose it is
    saveLegacy([...legacyAll(), { ...entry, legacy: true, found_at: new Date().toISOString() }]);
    return;
  }
  save([...load(), { ...entry, owner: ownerTag() }]);
}

export function enqueue(body, photoDataUrl = null) {
  add({ key: newKey(), body, photo: photoDataUrl, saved_at: new Date().toISOString() });
}

let toldAt = 0;
/** A change (tick, delete, quantity…): send it now, or keep it on the phone when there is no
 *  internet and send it later, in the same order. Returns the server's answer, or null when kept. */
export async function sendOrKeep(method, url, data, params) {
  try {
    const res = await api.request({ method, url, data, params });
    return res.data;
  } catch (err) {
    if (!isNetworkError(err)) throw err;
    add({ key: newKey(), action: { method, url, data: data ?? null, params: params ?? null }, saved_at: new Date().toISOString() });
    if (Date.now() - toldAt > 8000) { toldAt = Date.now(); toast("No internet — saved on this phone. It will be sent automatically.", { duration: 5000 }); }
    return null;
  }
}

/** Today's notes as the server sent them, with the changes still waiting on this phone put on top,
 *  so a tick or delete made offline doesn't jump back when the list is refreshed. */
export function withPendingChanges(logs) {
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
  const all = read(FAILED_KEY);
  const item = all.find((e) => e.key === key);
  if (!item || !isMine(item)) return false;
  const { reason, status, failed_at, tries, ...entry } = item;
  saveFailed(all.filter((e) => e.key !== key));
  save([...load(), entry]);
  return true;
}

/** Remove a refused entry for good (only its maker can; the screen asks first). */
export function removeFailed(key) {
  const all = read(FAILED_KEY);
  const item = all.find((e) => e.key === key);
  if (!item || !isMine(item)) return false;
  saveFailed(all.filter((e) => e.key !== key));
  return true;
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
  saveLegacy(list.filter((e) => e.key !== key));
  save([...load(), { ...entry, key: newKey(), owner: ownerTag(), adopted_at: new Date().toISOString() }]);
  return true;
}

/** Admin: delete one older entry nobody can claim (the screen asks first). */
export function discardUnknown(key) {
  if (!owner || !owner.admin) return false;
  const list = legacyAll();
  if (!list.some((e) => e.key === key)) return false;
  saveLegacy(list.filter((e) => e.key !== key));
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
  const status = err?.response?.status;
  if (!err?.response) return "stop";                                  // no internet
  if (status === 401) return "stop";                                  // login ended: keep until they log in
  if (status === 408 || status === 425 || status === 429 || status >= 500) return "stop"; // busy / restarting
  if (status === 404 && item.action && item.action.method === "delete") return "gone"; // already deleted
  return "failed";
}

async function send(item) {
  if (item.action) {
    await api.request({ ...item.action, data: item.action.data ?? undefined, params: item.action.params ?? undefined, noRetry: true });
    return;
  }
  const { data } = await api.post("/logs", item.body, { noRetry: true });
  if (item.photo) {
    const fd = new FormData();
    fd.append("file", dataUrlToBlob(item.photo), "photo.jpg");
    try { await api.post(`/logs/${data.id}/photo`, fd, { headers: { "Content-Type": "multipart/form-data" } }); } catch { /* entry is in */ }
  }
}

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
    for (;;) {
      if (!owner || owner.key !== me) break; // logged out or switched while sending
      const item = load().find((e) => e.owner.key === me);
      if (!item) break;
      let outcome = "sent";
      let error = null;
      try { await send(item); } catch (err) { error = err; outcome = outcomeOf(err, item); }
      if (outcome === "stop") {
        const status = error?.response?.status;
        if (status && status !== 401) {
          // Server busy or failing: count it, and after many tries show it instead of blocking the rest forever
          const tries = (item.tries || 0) + 1;
          if (tries < MAX_SERVER_TRIES) { save(load().map((e) => (e.key === item.key ? { ...e, tries } : e))); break; }
          error = Object.assign(new Error("server"), { response: { status, data: { detail: `The server kept failing (${status}). Try again later or ask for help.` } } });
          outcome = "failed";
        } else break;
      }
      if (outcome === "failed") {
        saveFailed([...read(FAILED_KEY), { ...item, reason: reasonOf(error), status: error?.response?.status || 0, failed_at: new Date().toISOString() }]);
      } else {
        sent += 1;
      }
      save(load().filter((e) => e.key !== item.key));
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

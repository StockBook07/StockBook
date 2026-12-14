// Entries noted while the phone has no internet are kept on the phone and sent
// automatically when the connection is back. Each has a client_id, so an entry
// that was actually received (but the answer got lost) is never added twice.
//
// Safety rules (see docs/STOCKBOOK_SECURITY_AUDIT.md, SEC-07 and DAT-01):
// - every entry remembers the shop and person who made it (its "owner") and is only ever sent while that
//   same person is logged in on this phone: never under another login, never into another shop;
// - an entry the server refuses is not dropped: it moves to a "couldn't send" list with the reason,
//   where its maker can try again or remove it;
// - temporary problems (no internet, server busy or restarting, login ended) keep the entry for later;
// - entries saved by an older app (no owner recorded) are never sent by themselves: a shop admin decides.
import { toast } from "sonner";
import { api } from "./api";

const KEY = "stockbook-offline-queue";
const FAILED_KEY = "stockbook-offline-failed";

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
  try { return JSON.parse(localStorage.getItem(key) || "[]"); } catch { return []; }
}

/** Everything waiting on this phone (every login's, and old entries without an owner). */
function load() {
  let fixed = false;
  const list = read(KEY).map((e, i) => {
    if (e.key) return e;
    fixed = true;
    return { ...e, key: `old-${i}-${e.saved_at || ""}` }; // entries from the older app: keep them, never guess an owner
  });
  if (fixed) write(KEY, list);
  return list;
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

function save(list) { write(KEY, list); changed(); }
function saveFailed(list) { write(FAILED_KEY, list); changed(); }

const ownerTag = () => (owner ? { key: owner.key, name: owner.name, shop: owner.shop } : null);
const isMine = (e) => !!(owner && e.owner && e.owner.key === owner.key);

/** All entries on this phone (any login). Use the functions below for what a person may see. */
export const pending = () => load();
/** My new notes waiting on this phone (not the ticks / changes, not other logins'). */
export const pendingNotes = () => load().filter((p) => p.body && isMine(p));
/** How many of my entries (notes and changes) are not sent yet. */
export const mineWaiting = () => load().filter(isMine).length;
/** Entries another login made on this phone: only the number is shown, never what they are. */
export const othersWaiting = () => load().filter((e) => e.owner && !isMine(e)).length;
/** Entries saved by an older app version: nobody knows whose they are. */
export const unknownOwner = () => load().filter((e) => !e.owner).length;

export function enqueue(body, photoDataUrl = null) {
  save([...load(), { key: newKey(), owner: ownerTag(), body, photo: photoDataUrl, saved_at: new Date().toISOString() }]);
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
    save([...load(), { key: newKey(), owner: ownerTag(), action: { method, url, data: data ?? null, params: params ?? null }, saved_at: new Date().toISOString() }]);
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
  const { reason, status, failed_at, ...entry } = item;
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

// ---------- Entries from an older app version (no owner recorded) ----------
/** A shop admin may look at them; everyone else only sees how many there are. */
export const reviewUnknown = () => (owner && owner.admin ? load().filter((e) => !e.owner) : []);

/** Admin: "these are my shop's": they are sent under the admin's login. */
export function adoptUnknown(key) {
  if (!owner || !owner.admin) return false;
  const list = load();
  if (!list.some((e) => e.key === key && !e.owner)) return false;
  save(list.map((e) => (e.key === key ? { ...e, owner: ownerTag(), adopted_at: new Date().toISOString() } : e)));
  return true;
}

/** Admin: delete an old entry nobody can claim. */
export function discardUnknown(key) {
  if (!owner || !owner.admin) return false;
  const list = load();
  if (!list.some((e) => e.key === key && !e.owner)) return false;
  save(list.filter((e) => e.key !== key));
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
 *  Other logins' entries and old entries without an owner are never touched. */
export async function flush() {
  if (flushing || !owner) return 0;
  flushing = true;
  const run = async () => {
    const me = owner && owner.key;
    let sent = 0;
    for (;;) {
      if (!owner || owner.key !== me) break; // logged out or switched while sending
      const item = load().find((e) => e.owner && e.owner.key === me);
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

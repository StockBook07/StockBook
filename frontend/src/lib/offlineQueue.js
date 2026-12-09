// Entries noted while the phone has no internet are kept on the phone and sent
// automatically when the connection is back. Each has a client_id, so an entry
// that was actually received (but the answer got lost) is never added twice.
import { toast } from "sonner";
import { api } from "./api";

const KEY = "stockbook-offline-queue";

export function newClientId() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return `c-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function pending() {
  try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; }
}

function save(list) {
  try { localStorage.setItem(KEY, JSON.stringify(list)); }
  catch {
    // Phone storage full (big photos): keep the entries, drop their photos
    localStorage.setItem(KEY, JSON.stringify(list.map(({ photo, ...rest }) => rest)));
  }
  window.dispatchEvent(new Event("stockbook-queue"));
}

export function enqueue(body, photoDataUrl = null) {
  save([...pending(), { body, photo: photoDataUrl, saved_at: new Date().toISOString() }]);
}

/** New notes waiting on this phone (not the ticks / changes). */
export const pendingNotes = () => pending().filter((p) => p.body);

let toldAt = 0;
/** A change (tick, delete, quantity…): send it now, or keep it on the phone when there is no
 *  internet and send it later, in the same order. Returns the server's answer, or null when kept. */
export async function sendOrKeep(method, url, data, params) {
  try {
    const res = await api.request({ method, url, data, params });
    return res.data;
  } catch (err) {
    if (!isNetworkError(err)) throw err;
    save([...pending(), { action: { method, url, data: data ?? null, params: params ?? null }, saved_at: new Date().toISOString() }]);
    if (Date.now() - toldAt > 8000) { toldAt = Date.now(); toast("No internet — saved on this phone. It will be sent automatically.", { duration: 5000 }); }
    return null;
  }
}

/** Today's notes as the server sent them, with the changes still waiting on this phone put on top,
 *  so a tick or delete made offline doesn't jump back when the list is refreshed. */
export function withPendingChanges(logs) {
  const acts = pending().filter((p) => p.action).map((p) => p.action);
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

let flushing = false;

/** Send what is waiting. Returns how many were sent. Stops at the first network error. */
export async function flush() {
  if (flushing) return 0;
  flushing = true;
  let sent = 0;
  try {
    let list = pending();
    while (list.length) {
      const item = list[0];
      try {
        if (item.action) {
          await api.request({ ...item.action, data: item.action.data ?? undefined, params: item.action.params ?? undefined, noRetry: true });
          sent += 1;
          list = pending().slice(1);
          save(list);
          continue;
        }
        const { data } = await api.post("/logs", item.body);
        if (item.photo) {
          const fd = new FormData();
          fd.append("file", dataUrlToBlob(item.photo), "photo.jpg");
          try { await api.post(`/logs/${data.id}/photo`, fd, { headers: { "Content-Type": "multipart/form-data" } }); } catch { /* entry is in */ }
        }
        sent += 1;
      } catch (err) {
        if (isNetworkError(err)) break;     // still offline: try later
        if (err.response?.status === 401) break; // logged out: keep until they log in again
        // Refused by the server (e.g. missing section): drop it so the queue doesn't stick
      }
      list = pending().slice(1);
      save(list);
    }
  } finally { flushing = false; }
  return sent;
}

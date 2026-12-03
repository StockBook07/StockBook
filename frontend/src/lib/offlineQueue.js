// Entries noted while the phone has no internet are kept on the phone and sent
// automatically when the connection is back. Each has a client_id, so an entry
// that was actually received (but the answer got lost) is never added twice.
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

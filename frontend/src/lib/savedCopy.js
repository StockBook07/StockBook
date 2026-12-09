// Offline and slow internet: every list the app reads is also kept on the phone. When there is no
// internet (or the answer takes too long) the screen opens from that saved copy at once, and the
// fresh copy replaces it as soon as it arrives. Cleared on log in / log out, so nothing passes from
// one person's login to another's on a shared phone.
const NAME = "stockbook-api-v1";
const SLOW_MS = 3500; // a saved copy is shown if the internet hasn't answered by then
const memory = new Map(); // where the browser has no cache storage
const hasCaches = () => typeof window !== "undefined" && "caches" in window && window.isSecureContext;

// Live "anything changed?" checks, health and log in/out are never served from a saved copy.
const SKIP = /^\/(changes|health|auth\/(login|logout)|notebook\/read)/;

function keyOf(config, api) {
  const url = api.getUri(config);
  return new URL(url, window.location.origin).toString();
}

async function read(key) {
  try {
    if (!hasCaches()) return memory.get(key) || null;
    const res = await (await caches.open(NAME)).match(key);
    return res ? await res.json() : null;
  } catch { return null; }
}

function write(key, data) {
  try {
    if (!hasCaches()) { memory.set(key, data); return; }
    const body = JSON.stringify(data);
    caches.open(NAME).then((c) => c.put(key, new Response(body, { headers: { "Content-Type": "application/json" } }))).catch(() => {});
  } catch { /* not JSON / storage full: just don't keep it */ }
}

export async function clearSavedCopies() {
  memory.clear();
  try { if (hasCaches()) await caches.delete(NAME); } catch { /* ignore */ }
}

let showingSaved = false;
function setShowingSaved(on) {
  if (on === showingSaved) return;
  showingSaved = on;
  window.dispatchEvent(new CustomEvent("stockbook-saved-copy", { detail: on }));
}
export const isShowingSaved = () => showingSaved;

/** An axios adapter: asks the internet, keeps good answers, and falls back to the saved copy. */
export function savedCopyAdapter(baseAdapter, api) {
  return async (config) => {
    const path = (config.url || "").replace(/^https?:\/\/[^/]+/, "").replace(/^\/api/, "");
    if ((config.method || "get") !== "get" || config.noRetry || SKIP.test(path) || config.responseType === "blob" || config.responseType === "arraybuffer") {
      return baseAdapter(config);
    }
    const key = keyOf(config, api);
    const live = baseAdapter(config).then((res) => {
      if (res.status === 200) write(key, res.data);
      setShowingSaved(false);
      return res;
    });
    const saved = await read(key);
    if (!saved) return live;
    const fromSaved = () => { setShowingSaved(true); return { data: saved, status: 200, statusText: "OK", headers: {}, config, request: {}, fromSavedCopy: true }; };
    live.catch(() => {}); // answered from the saved copy: a late failure doesn't matter
    if (typeof navigator !== "undefined" && navigator.onLine === false) return fromSaved();
    let timer;
    const slow = new Promise((resolve) => { timer = setTimeout(() => resolve(fromSaved()), SLOW_MS); });
    try {
      return await Promise.race([
        live.catch((err) => { if (!err.response) return fromSaved(); throw err; }), // no answer at all: offline
        slow,
      ]);
    } finally { clearTimeout(timer); }
  };
}

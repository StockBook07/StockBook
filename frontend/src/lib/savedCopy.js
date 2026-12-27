// Offline and slow internet: every list the app reads is also kept on the phone. When there is no
// internet (or the answer takes too long) the screen opens from that saved copy at once, and the
// fresh copy replaces it as soon as it arrives. Cleared on log in / log out, so nothing passes from
// one person's login to another's on a shared phone.
import { isMasterPage } from "./master";

const NAME = "stockbook-api-v1";
const SLOW_MS = 3500; // a saved copy is shown if the internet hasn't answered by then
const RECENT_MS = 20000; // a list fetched this recently: just ask again (it's quick)
const AFTER_SAVE_MS = 5000; // right after a change, always wait for the fresh list
let login = 0; // goes up when the login changes (log in / log out, another shop)
/** Which login this is: an answer asked for under an earlier one must not be kept or shown. */
export const loginNumber = () => login;
const memory = new Map(); // key -> { data, at } fetched while this app is open
const hasCaches = () => typeof window !== "undefined" && "caches" in window && window.isSecureContext;

// Live "anything changed?" checks, health and log in/out are never served from a saved copy.
const SKIP = /^\/(changes|health|auth\/(login|logout)|notebook\/read)/;

function keyOf(config, api) {
  const url = api.getUri(config);
  return new URL(url, window.location.origin).toString();
}

/** { data, at } — at = 0 when it comes from the phone's storage (an earlier visit). */
async function read(key) {
  if (memory.has(key)) return memory.get(key);
  try {
    if (!hasCaches()) return null;
    const res = await (await caches.open(NAME)).match(key);
    return res ? { data: await res.json(), at: 0 } : null;
  } catch { return null; }
}

function write(key, data) {
  memory.delete(key);
  memory.set(key, { data, at: Date.now() });
  if (memory.size > 200) memory.delete(memory.keys().next().value);
  try {
    if (!hasCaches()) return;
    const body = JSON.stringify(data);
    caches.open(NAME).then((c) => c.put(key, new Response(body, { headers: { "Content-Type": "application/json" } }))).catch(() => {});
  } catch { /* not JSON / storage full: just don't keep it */ }
}

export async function clearSavedCopies() {
  login += 1;
  memory.clear();
  // the medicine list kept for instant search goes too: the next login may be another person or another shop
  try { localStorage.removeItem("sb-meds"); } catch { /* ignore */ }
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent("stockbook-forget"));
  try { if (hasCaches()) await caches.delete(NAME); } catch { /* ignore */ }
}

let showingSaved = false;
function setShowingSaved(on) {
  if (on === showingSaved) return;
  showingSaved = on;
  window.dispatchEvent(new CustomEvent("stockbook-saved-copy", { detail: on }));
}
export const isShowingSaved = () => showingSaved;

// Screens that refresh by themselves (board, notes, returns…) open at once from the saved copy;
// the fresh copy follows a moment later and the screen updates. Other screens (forms, settings)
// still wait for the fresh copy so nobody edits old values.
let instantScreens = 0;
export function instantScreen(on) { instantScreens = Math.max(0, instantScreens + (on ? 1 : -1)); }
let lastSave = 0;
let freshTimer = null;
function freshArrived() {
  clearTimeout(freshTimer);
  freshTimer = setTimeout(() => window.dispatchEvent(new Event("stockbook-fresh-data")), 150);
}

/** An axios adapter: asks the internet, keeps good answers, and falls back to the saved copy. */
export function savedCopyAdapter(baseAdapter, api) {
  return async (config) => {
    const method = (config.method || "get").toLowerCase();
    if (method !== "get") {
      lastSave = Date.now();
      return baseAdapter(config).finally(() => { lastSave = Date.now(); });
    }
    const path = (config.url || "").replace(/^https?:\/\/[^/]+/, "").replace(/^\/api/, "");
    if (config.noRetry || SKIP.test(path) || config.responseType === "blob" || config.responseType === "arraybuffer"
        || config.headers?.["X-Master-Token"]) { // Stockbook Master: always fresh, never mixed with a shop's copy
      return baseAdapter(config);
    }
    const key = keyOf(config, api);
    const mine = login;
    const live = baseAdapter(config).then((res) => {
      if (res.status === 200 && mine === login) write(key, res.data);
      setShowingSaved(false);
      return res;
    });
    live.catch(() => {}); // a quick "not logged in" while the saved copy is still being read isn't a crash (the caller still gets it)
    const saved = await read(key);
    if (!saved) return live;
    const answer = (offline) => {
      if (offline) setShowingSaved(true);
      return { data: saved.data, status: 200, statusText: "OK", headers: {}, config, request: {}, fromSavedCopy: true };
    };
    live.catch(() => {}); // answered from the saved copy: a late failure doesn't matter
    if (typeof navigator !== "undefined" && navigator.onLine === false) return answer(true);

    const now = Date.now();
    const isMe = path.startsWith("/auth/me");
    if (isMe && saved.at === 0) {
      // Opening the app: who is logged in comes from the phone at once. If the login has ended,
      // the fresh answer says so a moment later and the app goes to the login page.
      live.catch((err) => { if (err.response?.status === 401) window.dispatchEvent(new Event("stockbook-login-ended")); });
      // ...and if the login changed meanwhile (e.g. its shop's settings moved to Stockbook Master), the app takes the fresh one
      const before = JSON.stringify(saved.data);
      live.then((res) => { if (JSON.stringify(res.data) !== before) window.dispatchEvent(new CustomEvent("stockbook-me-fresh", { detail: res.data })); }).catch(() => {});
      return answer(false);
    }
    if (instantScreens > 0 && now - lastSave > AFTER_SAVE_MS && now - saved.at > RECENT_MS) {
      const before = JSON.stringify(saved.data);
      live.then((res) => { if (JSON.stringify(res.data) !== before) freshArrived(); }).catch(() => {});
      return answer(false);
    }
    let timer;
    const slow = new Promise((resolve) => { timer = setTimeout(() => resolve(answer(true)), SLOW_MS); });
    const liveOrOffline = live.catch((err) => { if (!err.response) return answer(true); throw err; }); // no answer at all: offline
    liveOrOffline.catch(() => {}); // the saved copy was shown first: a late "logged out" is handled elsewhere, not an error
    try {
      return await Promise.race([liveOrOffline, slow]);
    } finally { clearTimeout(timer); }
  };
}

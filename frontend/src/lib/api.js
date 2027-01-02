import axios from "axios";
import { savedCopyAdapter } from "./savedCopy";
import { serverSaid } from "./phoneClock";
import { renewToken } from "./loginToken";
import { askConflict, conflictOf, settled, KEPT_THEIRS } from "./conflict";

// Empty by default: the backend serves this app, so API calls go to the same address.
export const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || "";
export const API = `${BACKEND_URL}/api`;
export const SYNC_PROTOCOL = "2";

// Another app built from the same code can log in with its own key instead of a shop login:
// { headers() -> request headers, failed(error) }. It is then never mixed with a shop's login or saved lists.
let ownLogin = null;
export const setOwnLogin = (login) => { ownLogin = login; };

export const api = axios.create({
  baseURL: API,
  withCredentials: true,
});
// Offline / slow internet: lists open from the copy saved on the phone (see savedCopy.js)
api.defaults.adapter = savedCopyAdapter(axios.getAdapter(axios.defaults.adapter), api);

// Primary auth = httpOnly cookie set by the backend. The localStorage token
// below is ONLY a fallback for browsers/environments that block third-party
// cookies (SameSite=none preview iframes). It is intentionally short-lived
// (12h JWT) and cleared on logout to limit XSS blast radius.
api.interceptors.request.use((config) => {
  if (ownLogin) {
    config.headers = Object.assign(config.headers || {}, ownLogin.headers());
    config.alwaysFresh = true;
    return config;
  }
  // asLogin { key, token }: an entry kept on the phone goes only as the person who made it (see offlineQueue.js),
  // also when the login changes between asking and sending; the server checks the name too
  const token = config.asLogin ? config.asLogin.token : localStorage.getItem("access_token");
  config.headers = config.headers || {};
  if (token) config.headers.Authorization = `Bearer ${token}`;
  if (config.asLogin) config.headers["X-Stockbook-For"] = config.asLogin.key;
  if (config.seen) config.headers["X-Stockbook-Seen"] = encodeURIComponent(JSON.stringify(config.seen)); // see conflict.js
  giveKey(config);
  // The change's own key: sent again after a lost answer, the server knows it and doesn't do it twice
  if (config.changeKey) {
    config.headers["X-Stockbook-Change"] = config.changeKey;
    config.headers["X-Stockbook-Sent"] = new Date().toISOString(); // this phone's clock now: shows how wrong it is (entry_times.py)
  }
  if (config.checked) config.headers["X-Stockbook-Checked"] = "1"; // very old: a person looked and wants it sent
  if (config._again) config.headers["X-Stockbook-Again"] = "1"; // may be saved already: only for a server that can tell
  const device = deviceId();
  if (device) config.headers["X-Device-Id"] = device;
  // This app's way of sending the shortage list (offline entries kept with their maker, see offlineQueue.js).
  // The server refuses shortage-list changes from older app copies that don't send it (see server.py).
  config.headers["X-Stockbook-Sync"] = SYNC_PROTOCOL;
  const model = localStorage.getItem(DEVICE_MODEL);
  if (model) config.headers["X-Device-Model"] = model;
  return config;
});

// Every change to the shop's records gets its own key, so the server can tell "the same one again" from "another one".
// The key is used again when the same change is sent while the first is still on its way (pressed twice), or within ten
// minutes of one that got no clear answer (pressed again to be sure).
const KEYED = /^\/?(returns|credit|customer-orders|refills|logs|medicines|medicines-salt|suppliers)(\/|$)/;
const AGAIN_MS = 10 * 60 * 1000;
const open = new Map(); // the change as text -> { key, at: when it was last sent or last failed }
function giveKey(config) {
  const method = (config.method || "get").toLowerCase();
  if (config.changeKey || method === "get" || config.responseType === "blob" || !KEYED.test(config.url || "")
      || (typeof FormData !== "undefined" && config.data instanceof FormData)) return;
  const data = typeof config.data === "string" ? config.data : JSON.stringify(config.data ?? null);
  const text = [method, config.url, JSON.stringify(config.params ?? null), data, JSON.stringify(config.seen ?? null), localStorage.getItem("access_token") || ""].join(" ");
  let o = open.get(text);
  if (!o || Date.now() - o.at > AGAIN_MS) o = { key: `o-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}` };
  o.at = Date.now();
  open.set(text, o);
  config.changeKey = o.key;
  config.ownKey = text;
}
/** A clear answer ends the key: the same thing entered once more is then a new one. */
function keyDone(config, unclear) {
  const o = config?.ownKey && open.get(config.ownKey);
  if (!o || o.key !== config.changeKey) return;
  if (unclear) o.at = Date.now(); else open.delete(config.ownKey);
}
export const SAVED_BEFORE = "This is saved already. Only the answer got lost on the way.";

// This phone or computer: a random id kept on it, so the shop owner sees each device it is logged in on
// (Settings → Logged-in devices) and can log it out or block it. The phone's model name, where the
// browser tells it (Android Chrome), makes the list easier to read.
const DEVICE_ID = "sb_device_id";
const DEVICE_MODEL = "sb_device_model";
function deviceId() {
  try {
    let id = localStorage.getItem(DEVICE_ID);
    if (!id) {
      id = (window.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`);
      localStorage.setItem(DEVICE_ID, id);
    }
    return id;
  } catch {
    return "";
  }
}
try {
  if (!localStorage.getItem(DEVICE_MODEL) && navigator.userAgentData?.getHighEntropyValues) {
    navigator.userAgentData.getHighEntropyValues(["model"]).then((v) => {
      const m = (v?.model || "").replace(/[^\w .()+-]/g, "").trim().slice(0, 30);
      if (m) localStorage.setItem(DEVICE_MODEL, m);
    }).catch(() => {});
  }
} catch { /* not available */ }

// The server's time, next to this phone's clock (see phoneClock.js)
const noteTime = (res) => { if (res && !res.fromSavedCopy && !ownLogin) serverSaid(res.headers?.date); };
api.interceptors.response.use((res) => { noteTime(res); return res; }, (error) => { noteTime(error.response); throw error; });

// A login from before devices were listed gets its own key from /auth/me: keep it
api.interceptors.response.use((res) => {
  if (!res.fromSavedCopy && res.data?.token && /\/auth\/me$/.test(res.config?.url || "") && !ownLogin) {
    renewToken(res.data.token, String(res.config.headers?.Authorization || "").replace(/^Bearer /, "") || null);
  }
  return res;
});

// While Stockbook restarts for an update (a second or two), the web server answers 502/503/504
// or the connection drops. Reading is tried again quietly, so every phone and computer keeps working
// through an update. A change is tried again ONLY when the server itself says that nothing was saved:
// any other 502/503/504, or no answer, can also come after it was saved, and it must never be done twice.
// With its own key (giveKey) a change may be sent again a few times: the server never does the same key twice.
const RETRY_FOR_MS = 90 * 1000;
const RETRY_KEYED_MS = 15 * 1000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let reconnecting = 0;
const setReconnecting = (delta) => {
  const was = reconnecting > 0;
  reconnecting = Math.max(0, reconnecting + delta);
  if (was !== reconnecting > 0) window.dispatchEvent(new CustomEvent("stockbook-reconnecting", { detail: reconnecting > 0 }));
};
api.interceptors.response.use(undefined, (error) => {
  ownLogin?.failed(error);
  throw error;
});

api.interceptors.response.use(undefined, async (error) => {
  const config = error.config;
  const status = error.response?.status;
  const reading = (config?.method || "get").toLowerCase() === "get";
  const failing = status === 502 || status === 503 || status === 504;
  const notSaved = status === 503 && error.response.headers?.["x-stockbook-not-saved"] === "1";
  const restarting = failing && (reading || notSaved);
  const lost = !error.response && error.code !== "ERR_CANCELED";
  const again = !!config?.ownKey && !config.noRetry && !reading && (lost || failing) && navigator.onLine !== false
    && !error.response?.data?.detail && Date.now() - (config._retryStart || Date.now()) < RETRY_KEYED_MS;
  const dropped = lost && (reading || again);
  if (!again && config && !config.noRetry && !reading && !restarting) {
    keyDone(config, lost || failing);
    throw notSure(error, failing);
  }
  if (!config || config.noRetry || !(restarting || dropped || again)) throw error; // noRetry: the caller tries again itself
  if (dropped && navigator.onLine === false) throw error; // phone is offline: the saved copy (if any) was already used
  config._retryStart = config._retryStart || Date.now();
  if (Date.now() - config._retryStart > RETRY_FOR_MS) { keyDone(config, false); throw error; }
  config._tries = (config._tries || 0) + 1;
  if (again) config._again = true;
  if (config._tries === 1) setReconnecting(1);
  try {
    await sleep(Math.min(500 * config._tries, 3000));
    return await api.request(config);
  } finally {
    if (config._tries === 1) setReconnecting(-1);
  }
});

api.interceptors.response.use((res) => {
  const { config } = res;
  if (!config?.ownKey || config._told) return res;
  config._told = true; // a change that was sent again passes here once for every try
  keyDone(config, false);
  if (!res.data?.already_done) return res;
  // Saved the first time: the screens fetch it. The caller gets no record back, so it is told in words.
  window.dispatchEvent(new Event("stockbook-fresh-data"));
  throw Object.assign(new Error("already done"), { config, savedBefore: true, response: { status: 200, headers: {}, data: { detail: SAVED_BEFORE } } });
});

// Someone else changed the same thing meanwhile: the person sees both values and chooses. Nothing was saved yet.
api.interceptors.response.use(undefined, async (error) => {
  const both = conflictOf(error);
  const { config } = error;
  if (!both || !config?.seen || config.askConflict === false) throw error;
  const next = settled(config, both.fields, await askConflict(both));
  if (!next) {
    window.dispatchEvent(new Event("stockbook-fresh-data"));
    throw Object.assign(new Error("kept theirs"), { config, keptTheirs: true, response: { status: 409, headers: {}, data: { detail: KEPT_THEIRS } } });
  }
  const { ownKey, _told, _retryStart, _tries, changeKey, ...same } = config;
  return api.request({ ...same, ...(ownKey ? {} : { changeKey }), ...next });
});

export const NOT_SURE = "Stockbook didn't answer, so this may or may not be saved. Please check before doing it again.";
/** A change without a clear answer: the screen says so instead of "try again". */
function notSure(error, failing) {
  const unclear = failing || (!error.response && error.code !== "ERR_CANCELED" && navigator.onLine !== false);
  if (!unclear || /^\/?auth\//.test(error.config.url || "") || error.response?.data?.detail) return error;
  error.response = { status: 0, headers: {}, config: error.config, ...error.response, data: { detail: NOT_SURE } };
  return error;
}

export function formatApiError(detail) {
  if (detail == null) return "Something went wrong. Please try again.";
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail))
    return detail
      .map((e) => (e && typeof e.msg === "string" ? e.msg : JSON.stringify(e)))
      .filter(Boolean)
      .join(" ");
  if (detail && typeof detail.msg === "string") return detail.msg;
  return String(detail);
}

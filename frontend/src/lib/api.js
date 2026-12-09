import axios from "axios";
import { savedCopyAdapter } from "./savedCopy";
import { MASTER_TOKEN, isMasterPage } from "./master";

// Empty by default: the backend serves this app, so API calls go to the same address.
export const BACKEND_URL = process.env.REACT_APP_BACKEND_URL || "";
export const API = `${BACKEND_URL}/api`;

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
  if (isMasterPage()) { // Stockbook Master: its own key only (see lib/master.js)
    const master = localStorage.getItem(MASTER_TOKEN);
    config.headers = config.headers || {};
    config.headers["X-Master-Token"] = master || "none";
    return config;
  }
  const token = localStorage.getItem("access_token");
  if (token) {
    config.headers = config.headers || {};
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// While Stockbook restarts for an update (a second or two), the web server answers 502/503/504
// or the connection drops. Wait and try again quietly instead of showing an error,
// so every phone and computer keeps working through an update.
const RETRY_FOR_MS = 90 * 1000;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let reconnecting = 0;
const setReconnecting = (delta) => {
  const was = reconnecting > 0;
  reconnecting = Math.max(0, reconnecting + delta);
  if (was !== reconnecting > 0) window.dispatchEvent(new CustomEvent("stockbook-reconnecting", { detail: reconnecting > 0 }));
};
api.interceptors.response.use(undefined, async (error) => {
  const config = error.config;
  const status = error.response?.status;
  const restarting = status === 502 || status === 503 || status === 504;
  // No answer at all: only repeat reads (a save might have arrived before the line dropped)
  const dropped = !error.response && error.code !== "ERR_CANCELED" && (config?.method || "get") === "get";
  if (!config || config.noRetry || !(restarting || dropped)) throw error; // noRetry: the caller tries again itself
  if (dropped && navigator.onLine === false) throw error; // phone is offline: the saved copy (if any) was already used
  config._retryStart = config._retryStart || Date.now();
  if (Date.now() - config._retryStart > RETRY_FOR_MS) throw error;
  config._tries = (config._tries || 0) + 1;
  if (config._tries === 1) setReconnecting(1);
  try {
    await sleep(Math.min(500 * config._tries, 3000));
    return await api.request(config);
  } finally {
    if (config._tries === 1) setReconnecting(-1);
  }
});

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

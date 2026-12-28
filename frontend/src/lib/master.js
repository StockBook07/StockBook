import { useEffect, useState } from "react";
import { setOwnLogin } from "./api";

// Stockbook Master: the server owner's own app at /master, apart from every shop's login.
// Its own build (src/master.jsx): nothing in the shop app may import this file (see shopOnly.test.js).
// It sends its own key (X-Master-Token) and never a shop login, so the two never mix.
export const MASTER_TOKEN = "master_token";

// The login ran out (24 hours, or 30 minutes unused) or was ended from another device.
// Go back to the login screen at once instead of showing errors.
export const MASTER_LOGIN_ENDED = "stockbook-master-login-ended";

export const startMasterLogin = () => setOwnLogin({
  headers: () => ({ "X-Master-Token": localStorage.getItem(MASTER_TOKEN) || "none" }),
  failed: (error) => {
    if (error.response?.status === 401 && error.response?.data?.detail === "Please log in to Stockbook Master") {
      window.dispatchEvent(new Event(MASTER_LOGIN_ENDED));
    }
  },
});

// Is Master's 2-step login on? Big steps (deleting a shop, the backup password) then also ask for a code.
export function useMasterTwoStep(api) {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let live = true;
    api.get("/master/security").then((r) => { if (live) setOn(!!r.data?.two_step?.on); }).catch(() => {});
    return () => { live = false; };
  }, [api]);
  return on;
}

/** Runs fn whenever the owner comes back to this window. Not on a timer: that would keep an unused login alive
 *  past its 30 minutes. Returns the function that stops it. */
export function onReturn(fn) {
  const run = () => { if (!document.hidden) fn(); };
  window.addEventListener("focus", run);
  document.addEventListener("visibilitychange", run);
  return () => { window.removeEventListener("focus", run); document.removeEventListener("visibilitychange", run); };
}

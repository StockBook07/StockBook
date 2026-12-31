import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import { api } from "../lib/api";
import { setBackgroundAlerts } from "../lib/device";
import { clearSavedCopies } from "../lib/savedCopy";
import { refreshDaily } from "../lib/daily";
import { renewToken } from "../lib/loginToken";
import { setQueueOwner, mineWaiting, failed as failedEntries } from "../lib/offlineQueue";

export const KNOWN_DEVICE = "stockbook-known-device";
const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null); // null = checking, false = unauth, obj = user
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const { data } = await api.get("/auth/me");
      setUser(data);
    } catch (err) {
      // Unauthenticated is expected on first load — anything else, log it.
      if (err?.response?.status && err.response.status !== 401) {
        console.error("Auth refresh failed:", err);
      }
      setUser(false);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  // Someone has logged in here: from now on this device opens on the login form, not on "new here?"
  useEffect(() => { if (user) try { localStorage.setItem(KNOWN_DEVICE, "1"); } catch { /* full */ } }, [user]);

  // Entries saved on this phone without internet belong to whoever made them: tell the queue who is here
  useEffect(() => { setQueueOwner(user || null); }, [user]);

  // The app opened from the login saved on the phone, and the server says that login has ended
  useEffect(() => {
    const ended = () => { clearSavedCopies(); setUser(false); };
    const fresh = (e) => {
      if (e.detail?.token) renewToken(e.detail.token); // a new key for this device
      setUser((u) => (u && e.detail?.id === u.id ? e.detail : u));
    };
    window.addEventListener("stockbook-login-ended", ended);
    window.addEventListener("stockbook-me-fresh", fresh);
    return () => {
      window.removeEventListener("stockbook-login-ended", ended);
      window.removeEventListener("stockbook-me-fresh", fresh);
    };
  }, []);

  // A login reply from the server (log in, new shop, new password): this device is now logged in
  const accept = useCallback(async (data) => {
    if (data.token) localStorage.setItem("access_token", data.token); // first: whatever is asked from now on is asked as this login
    await clearSavedCopies(); // nothing saved from an earlier login shows for this one
    setUser({ id: data.id, username: data.username, name: data.name, role: data.role, shop: data.shop, must_change: !!data.must_change });
    refreshDaily(true); // this shop's name and daily quote, not the last login's
    api.get("/auth/me").catch(() => {}); // keep a copy on the phone, so the app opens without internet too
    return data;
  }, []);

  const login = useCallback(async (username, password) => {
    const { data } = await api.post("/auth/login", { username, password });
    return accept(data);
  }, [accept]);

  /** Returns false when the person chose to stay logged in (entries not sent yet). */
  const logout = useCallback(async () => {
    const waiting = mineWaiting();
    const notSent = failedEntries().length;
    if (waiting || notSent) {
      const parts = [];
      if (waiting) parts.push(`${waiting} ${waiting === 1 ? "entry is" : "entries are"} saved on this phone and not sent yet (no internet).`);
      if (notSent) parts.push(`${notSent} ${notSent === 1 ? "entry was" : "entries were"} refused by the server (see "Couldn't send").`);
      const ok = window.confirm(`${parts.join("\n")}\n\nThey stay on this phone and are sent only when you log in here again — never under someone else's login.\n\nLog out anyway?`);
      if (!ok) return false;
    }
    setBackgroundAlerts(false); // phone app: stop checking for urgent items
    try {
      await api.post("/auth/logout");
    } catch (err) {
      console.error("Logout request failed:", err);
    }
    localStorage.removeItem("access_token");
    await clearSavedCopies();
    setUser(false);
    refreshDaily(true);
    return true;
  }, []);

  return (
    <AuthContext.Provider value={{ user, loading, login, accept, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);

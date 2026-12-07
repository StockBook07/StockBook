import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Check, Delete, Search, X, Lock } from "lucide-react";
import { smartMatch } from "../lib/search";

export const COUNTER_KEY = "sb-counter";
const IDLE_MS = 2 * 60 * 1000; // nobody touched it for 2 minutes: back to the PIN pad

/**
 * Supplier screen (shop tablet): visiting suppliers type their PIN, see today's shortage list
 * (medicine, company, quantity required) and tick what they can bring. Nothing else can be opened
 * here, and no supplier names or other suppliers' ticks are ever shown.
 */
export default function CounterScreen() {
  const token = localStorage.getItem(COUNTER_KEY) || "";
  const [pin, setPin] = useState("");
  const [who, setWho] = useState(null); // { name, pin }
  const [items, setItems] = useState(null);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [off, setOff] = useState(false); // the owner switched the supplier screen off
  const [exiting, setExiting] = useState(false);
  const headers = useCallback((p) => ({ "X-Counter-Token": token, ...(p ? { "X-Counter-Pin": p } : {}) }), [token]);
  const failed = useCallback((err) => {
    if (err.response?.status === 401) setOff(true);
    else toast.error(formatApiError(err.response?.data?.detail) || "No connection — try again");
  }, []);

  useEffect(() => { api.get("/counter/check", { headers: headers(), noRetry: true }).catch((err) => { if (err.response?.status === 401) setOff(true); }); }, [headers]);

  const close = useCallback(() => { setWho(null); setItems(null); setPin(""); setQ(""); }, []);
  const load = useCallback(async (p) => {
    try {
      const { data } = await api.get("/counter/items", { headers: headers(p) });
      setItems(data.items);
    } catch (err) { failed(err); if (err.response?.status === 403) close(); }
  }, [headers, failed, close]);

  const open = async (p) => {
    setBusy(true);
    try {
      const { data } = await api.post("/counter/open", null, { headers: headers(p) });
      setWho({ name: data.name, pin: p });
      load(p);
    } catch (err) { failed(err); setPin(""); }
    finally { setBusy(false); }
  };
  const press = (k) => {
    if (busy) return;
    if (k === "del") { setPin((v) => v.slice(0, -1)); return; }
    const next = (pin + k).slice(0, 4);
    setPin(next);
    if (next.length === 4) open(next);
  };

  // Keep the list fresh while it is open, and lock again when left alone
  useEffect(() => {
    if (!who) return undefined;
    const t = setInterval(() => load(who.pin), 30000);
    let idle = setTimeout(close, IDLE_MS);
    const touch = () => { clearTimeout(idle); idle = setTimeout(close, IDLE_MS); };
    window.addEventListener("pointerdown", touch);
    window.addEventListener("keydown", touch);
    return () => { clearInterval(t); clearTimeout(idle); window.removeEventListener("pointerdown", touch); window.removeEventListener("keydown", touch); };
  }, [who, load, close]);

  // Phone/tablet Back button: closes the list (back to the PIN pad); on the PIN pad the app goes to the background
  useEffect(() => {
    window.stockbookBack = () => { if (exiting) { setExiting(false); return true; } if (who) { close(); return true; } return false; };
    return () => { delete window.stockbookBack; };
  }, [who, exiting, close]);

  const toggle = async (it) => {
    const on = !it.mine;
    setItems((list) => list.map((x) => (x.id === it.id ? { ...x, mine: on } : x)));
    try {
      await api.put("/counter/offer", { log_id: it.id, on }, { headers: headers(who.pin) });
    } catch (err) {
      setItems((list) => list.map((x) => (x.id === it.id ? { ...x, mine: !on } : x)));
      failed(err);
      if (err.response?.status === 404) load(who.pin);
    }
  };

  const shown = useMemo(() => (items || []).filter((x) => !q.trim() || smartMatch(x.name, q) || smartMatch(x.company, q)), [items, q]);
  const ticked = (items || []).filter((x) => x.mine).length;
  const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

  if (off) {
    return (
      <div className="min-h-screen flex items-center justify-center px-6 bg-[#F9F8F6]" data-testid="counter-off">
        <div className="max-w-md text-center">
          <Lock size={36} className="mx-auto text-[#6B726C]" />
          <h1 className="font-serif text-4xl mt-4 text-[#2C312E]">Supplier screen is off</h1>
          <p className="mt-3 text-lg text-[#6B726C]">The owner can set it up again in Settings → Supplier screen.</p>
          <button type="button" onClick={() => { localStorage.removeItem(COUNTER_KEY); window.location.href = "/login"; }}
            className="mt-6 pill-btn px-6 py-3 bg-[#4A5D4E] text-white text-lg">Owner login</button>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#F9F8F6] text-[#2C312E]">
      {!who ? (
        <div className="min-h-screen flex flex-col items-center justify-center px-6 py-10" data-testid="counter-pinpad">
          <div className="text-sm uppercase tracking-[0.3em] text-[#6B726C]">Shortage list · {today}</div>
          <h1 className="font-serif text-4xl md:text-5xl mt-3 text-center">Supplier? Enter your PIN</h1>
          <div className="flex gap-4 mt-8" aria-label="PIN">
            {[0, 1, 2, 3].map((i) => (
              <span key={i} className={`w-5 h-5 rounded-full border-2 border-[#4A5D4E] ${pin.length > i ? "bg-[#4A5D4E]" : ""}`} />
            ))}
          </div>
          <div className="grid grid-cols-3 gap-3 mt-8 w-full max-w-xs">
            {["1", "2", "3", "4", "5", "6", "7", "8", "9", "", "0", "del"].map((k, i) => (k === "" ? <span key={i} /> : (
              <button key={k} type="button" onClick={() => press(k)} disabled={busy} data-testid={`pin-${k}`}
                className="h-20 rounded-2xl bg-white border border-[#E5E1DB] text-3xl font-semibold active:bg-[#F2EFEB] disabled:opacity-50 flex items-center justify-center">
                {k === "del" ? <Delete size={28} /> : k}
              </button>
            )))}
          </div>
          <p className="mt-8 text-base text-[#6B726C] text-center max-w-sm">Ask the shop owner for your PIN.</p>
          <button type="button" onClick={() => setExiting(true)} className="mt-10 text-sm text-[#9AA09B] underline" data-testid="counter-exit">
            Owner: close supplier screen
          </button>
        </div>
      ) : (
        <div className="max-w-3xl mx-auto px-4 pb-28" data-testid="counter-list">
          <div className="sticky top-0 z-10 bg-[#F9F8F6] pt-5 pb-3">
            <div className="flex items-center gap-3">
              <div className="min-w-0 flex-1">
                <div className="text-sm uppercase tracking-[0.25em] text-[#6B726C]">Shortage list · {today}</div>
                <h1 className="font-serif text-3xl md:text-4xl leading-tight [overflow-wrap:anywhere]">Hello, {who.name}</h1>
              </div>
              <button type="button" onClick={close} data-testid="counter-done"
                className="shrink-0 pill-btn px-6 py-3 bg-[#2C312E] text-white text-lg font-semibold">Done</button>
            </div>
            <p className="mt-2 text-lg text-[#6B726C]">
              Tap the medicines you can bring.{items && <> <b className="text-[#2C312E]">{items.length}</b> needed today{ticked > 0 && <>, <b className="text-[#3D4D40]">{ticked}</b> ticked by you</>}.</>}
            </p>
            <div className="relative mt-3">
              <Search size={20} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#9AA09B]" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a medicine…" data-testid="counter-search"
                className="w-full pl-12 pr-12 py-3.5 rounded-2xl bg-white border border-[#E5E1DB] text-lg focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40" />
              {q && <button type="button" onClick={() => setQ("")} className="absolute right-3 top-1/2 -translate-y-1/2 p-1.5 text-[#6B726C]" aria-label="Clear"><X size={20} /></button>}
            </div>
          </div>
          {items === null && <div className="py-16 text-center text-xl text-[#6B726C]">Loading…</div>}
          {items && shown.length === 0 && <div className="py-16 text-center text-xl text-[#6B726C]">{items.length ? "No medicine found" : "Nothing needed right now."}</div>}
          <ul className="space-y-2.5">
            {shown.map((it) => (
              <li key={it.id}>
                <button type="button" onClick={() => toggle(it)} data-testid={`counter-item-${it.id}`} aria-pressed={it.mine}
                  className={`w-full text-left flex items-center gap-4 px-4 py-4 rounded-2xl border-2 transition-colors ${it.mine ? "bg-[#E7EEE8] border-[#4A5D4E]" : "bg-white border-[#E5E1DB]"}`}>
                  <div className="min-w-0 flex-1">
                    <div className="text-xl font-semibold leading-snug [overflow-wrap:anywhere]">{it.name}</div>
                    {(it.company || it.required) && (
                      <div className="mt-1 text-base text-[#6B726C]">
                        {it.company}{it.company && it.required ? " · " : ""}{it.required && <span>Required: <b className="text-[#2C312E]">{it.required}</b></span>}
                      </div>
                    )}
                  </div>
                  <span className={`shrink-0 inline-flex items-center gap-1.5 px-4 py-2.5 rounded-full text-base font-semibold whitespace-nowrap ${it.mine ? "bg-[#4A5D4E] text-white" : "border-2 border-[#C9C3BA] text-[#4A5D4E]"}`}>
                    {it.mine ? <><Check size={18} /> I'll bring</> : "I can bring"}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {exiting && <OwnerExit onCancel={() => setExiting(false)} />}
    </div>
  );
}

// Leaving the supplier screen needs the owner's (an admin's) username and password
function OwnerExit({ onCancel }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const first = useRef(null);
  useEffect(() => { first.current?.focus(); }, []);
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.post("/auth/login", { username, password });
      if (data.role !== "admin") {
        await api.post("/auth/logout").catch(() => {});
        toast.error("Only the owner (an admin) can close the supplier screen");
        return;
      }
      localStorage.removeItem(COUNTER_KEY);
      if (data.token) localStorage.setItem("access_token", data.token);
      window.location.href = "/admin/settings";
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail) || "Wrong username or password"); }
    finally { setBusy(false); }
  };
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-4" role="dialog">
      <form onSubmit={submit} className="bg-white rounded-3xl border border-[#E5E1DB] max-w-sm w-full p-7" data-testid="counter-exit-dialog">
        <h2 className="font-serif text-3xl">Close supplier screen</h2>
        <p className="mt-2 text-[#6B726C]">Owner's login is needed.</p>
        <input ref={first} value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Username" autoComplete="username"
          className="mt-5 w-full px-4 py-3 rounded-xl border border-[#E5E1DB] text-lg" data-testid="counter-exit-user" />
        <input value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Password" type="password" autoComplete="current-password"
          className="mt-3 w-full px-4 py-3 rounded-xl border border-[#E5E1DB] text-lg" data-testid="counter-exit-password" />
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" onClick={onCancel} data-esc-close className="pill-btn px-5 py-2.5 border border-[#E5E1DB]">Cancel</button>
          <button type="submit" disabled={busy || !username || !password} className="pill-btn px-6 py-2.5 bg-[#4A5D4E] text-white disabled:opacity-50">Close it</button>
        </div>
      </form>
    </div>
  );
}

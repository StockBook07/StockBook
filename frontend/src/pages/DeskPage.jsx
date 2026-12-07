import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { ArrowLeft, Check, Lock, LockOpen, LogOut, Search, X } from "lucide-react";
import { smartMatch } from "../lib/search";
import { useAuth } from "../context/AuthContext";

const KEY = "sb-desk"; // { id, name, locked } — survives a reload, so a locked screen stays locked
const readState = () => { try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; } };
const saveState = (v) => { try { if (v) localStorage.setItem(KEY, JSON.stringify(v)); else localStorage.removeItem(KEY); } catch { /* private mode */ } };
const app = () => window.StockbookAndroid;
const today = () => new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });

/**
 * Desk: the shop phone that visiting suppliers look at. Pick the supplier, press Lock and hand it over:
 * they see only today's medicines still to order and tick what they can bring. Unlock with the
 * Desk password or the phone's own lock.
 */
export default function DeskPage() {
  const [sel, setSel] = useState(readState); // chosen supplier
  const choose = useCallback((s) => { const v = s ? { id: s.id, name: s.name, locked: false } : null; setSel(v); saveState(v); }, []);
  const back = useCallback(() => choose(null), [choose]);
  const setLocked = useCallback((locked) => setSel((v) => { const n = { ...v, locked }; saveState(n); return n; }), []);
  return sel ? <SupplierList sel={sel} onBack={back} setLocked={setLocked} /> : <Choose onPick={choose} />;
}

function Choose({ onPick }) {
  const { user, logout } = useAuth();
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  useEffect(() => { api.get("/desk/suppliers").then((r) => setData(r.data)).catch((err) => toast.error(formatApiError(err.response?.data?.detail))); }, []);
  useEffect(() => {
    window.stockbookBack = () => false; // nothing to go back to: the app goes to the background
    return () => { delete window.stockbookBack; };
  }, []);
  const found = useMemo(() => (q.trim() && data ? data.all.filter((s) => smartMatch(s.name, q)).slice(0, 40) : []), [q, data]);
  const big = "w-full text-left px-5 py-4 rounded-2xl bg-white border-2 border-[#E5E1DB] text-xl font-semibold text-[#2C312E] active:bg-[#F2EFEB] [overflow-wrap:anywhere]";
  return (
    <div className="min-h-screen bg-[#F9F8F6] text-[#2C312E]">
      <div className="max-w-2xl mx-auto px-4 py-6" data-testid="desk-choose">
        <div className="flex items-center gap-3">
          <div className="flex-1 min-w-0">
            <div className="text-sm uppercase tracking-[0.25em] text-[#6B726C]">{user?.name || "Desk"} · {today()}</div>
            <h1 className="font-serif text-4xl mt-1">Which supplier is here?</h1>
          </div>
          <button type="button" onClick={logout} title="Log out" className="shrink-0 p-3 rounded-full text-[#6B726C] hover:bg-[#F2EFEB]" data-testid="desk-logout">
            <LogOut size={20} />
          </button>
        </div>
        {data && data.visiting.length > 0 && (
          <div className="mt-6 grid gap-2.5" data-testid="desk-visiting-list">
            {data.visiting.map((s) => <button key={s.id} type="button" className={big} onClick={() => onPick(s)}>{s.name}</button>)}
          </div>
        )}
        <div className="relative mt-6">
          <Search size={20} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#9AA09B]" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder={data?.visiting.length ? "Someone else? Type the name…" : "Type the supplier's name…"}
            data-testid="desk-search" className="w-full pl-12 pr-4 py-3.5 rounded-2xl bg-white border border-[#E5E1DB] text-lg focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40" />
        </div>
        {found.length > 0 && (
          <div className="mt-3 grid gap-2">
            {found.map((s) => <button key={s.id} type="button" className={big} onClick={() => onPick(s)}>{s.name}</button>)}
          </div>
        )}
        {q.trim() && data && found.length === 0 && <p className="mt-4 text-lg text-[#6B726C]">No supplier found.</p>}
      </div>
    </div>
  );
}

function SupplierList({ sel, onBack, setLocked }) {
  const [items, setItems] = useState(null);
  const [q, setQ] = useState("");
  const [unlocking, setUnlocking] = useState(false);
  const locked = !!sel.locked;

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/desk/items", { params: { supplier_id: sel.id } });
      setItems(data.items);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      if (err.response?.status === 404 && !sel.locked) onBack(); // supplier deleted
    }
  }, [sel.id, sel.locked, onBack]);
  useEffect(() => { load(); const t = setInterval(load, 20000); return () => clearInterval(t); }, [load]);

  // Locked: the Back button does nothing, the browser can't go back, and the app is pinned to the screen
  useEffect(() => {
    window.stockbookBack = () => { if (locked) return true; onBack(); return true; };
    if (!locked) return () => { delete window.stockbookBack; };
    try { app()?.pinApp?.(); } catch { /* old app */ }
    window.history.pushState({ deskLock: true }, "", window.location.href);
    const stay = () => window.history.pushState({ deskLock: true }, "", window.location.href);
    window.addEventListener("popstate", stay);
    return () => { delete window.stockbookBack; window.removeEventListener("popstate", stay); };
  }, [locked, onBack]);

  const lock = () => { setQ(""); setLocked(true); };
  const unlocked = () => {
    setUnlocking(false);
    setLocked(false);
    try { app()?.unpinApp?.(); } catch { /* old app */ }
  };

  const toggle = async (it) => {
    const on = !it.mine;
    setItems((list) => list.map((x) => (x.id === it.id ? { ...x, mine: on } : x)));
    try {
      await api.put("/desk/offer", { supplier_id: sel.id, log_id: it.id, on });
    } catch (err) {
      setItems((list) => list.map((x) => (x.id === it.id ? { ...x, mine: !on } : x)));
      toast.error(formatApiError(err.response?.data?.detail) || "No connection — try again");
      if (err.response?.status === 404) load();
    }
  };

  const shown = useMemo(() => (items || []).filter((x) => !q.trim() || smartMatch(x.name, q) || smartMatch(x.company, q)), [items, q]);
  const ticked = (items || []).filter((x) => x.mine).length;

  return (
    <div className="min-h-screen bg-[#F9F8F6] text-[#2C312E]">
      <div className="max-w-3xl mx-auto px-4 pb-28" data-testid="desk-list">
        <div className="sticky top-0 z-10 bg-[#F9F8F6] pt-4 pb-3">
          <div className="flex items-center gap-2">
            {!locked && (
              <button type="button" onClick={onBack} title="Back to suppliers" className="shrink-0 p-2.5 -ml-2 rounded-full hover:bg-[#F2EFEB]" data-testid="desk-back">
                <ArrowLeft size={24} />
              </button>
            )}
            <div className="min-w-0 flex-1">
              <div className="text-sm uppercase tracking-[0.25em] text-[#6B726C]">Shortage list · {today()}</div>
              <h1 className="font-serif text-3xl md:text-4xl leading-tight [overflow-wrap:anywhere]">{locked ? `Hello, ${sel.name}` : sel.name}</h1>
            </div>
            {locked ? (
              <button type="button" onClick={() => setUnlocking(true)} title="Unlock" data-testid="desk-unlock"
                className="shrink-0 inline-flex items-center gap-1.5 px-3.5 py-2.5 rounded-full border border-[#E5E1DB] text-[#6B726C] text-sm">
                <Lock size={16} /> Locked
              </button>
            ) : (
              <button type="button" onClick={lock} data-testid="desk-lock"
                className="shrink-0 pill-btn inline-flex items-center gap-2 px-5 py-3 bg-[#2C312E] text-white text-lg font-semibold">
                <Lock size={18} /> Lock
              </button>
            )}
          </div>
          <p className="mt-2 text-lg text-[#6B726C]">
            {locked ? "Tick the medicines you can bring." : "Press Lock, then give the phone to the supplier."}
            {items && <> <b className="text-[#2C312E]">{items.length}</b> needed today{ticked > 0 && <>, <b className="text-[#3D4D40]">{ticked}</b> ticked</>}.</>}
          </p>
          <div className="relative mt-3">
            <Search size={20} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#9AA09B]" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a medicine…" data-testid="desk-find"
              className="w-full pl-12 pr-12 py-3.5 rounded-2xl bg-white border border-[#E5E1DB] text-lg focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40" />
            {q && <button type="button" onClick={() => setQ("")} className="absolute right-3 top-1/2 -translate-y-1/2 p-1.5 text-[#6B726C]" aria-label="Clear"><X size={20} /></button>}
          </div>
        </div>
        {items === null && <div className="py-16 text-center text-xl text-[#6B726C]">Loading…</div>}
        {items && shown.length === 0 && <div className="py-16 text-center text-xl text-[#6B726C]">{items.length ? "No medicine found" : "Nothing needed right now."}</div>}
        <ul className="space-y-2.5">
          {shown.map((it) => (
            <li key={it.id}>
              <button type="button" onClick={() => toggle(it)} data-testid={`desk-item-${it.id}`} role="checkbox" aria-checked={it.mine}
                className={`w-full text-left flex items-center gap-4 px-4 py-4 rounded-2xl border-2 transition-colors ${it.mine ? "bg-[#E7EEE8] border-[#4A5D4E]" : "bg-white border-[#E5E1DB]"}`}>
                <span aria-hidden="true" className={`shrink-0 w-9 h-9 rounded-lg border-2 flex items-center justify-center transition-colors ${it.mine ? "bg-[#4A5D4E] border-[#4A5D4E] text-white" : "bg-white border-[#9AA09B]"}`}>
                  {it.mine && <Check size={24} strokeWidth={3} />}
                </span>
                <div className="min-w-0 flex-1">
                  <div className="text-xl font-semibold leading-snug [overflow-wrap:anywhere]">{it.name}</div>
                  {(it.company || it.required) && (
                    <div className="mt-1 text-base text-[#6B726C]">
                      {it.company}{it.company && it.required ? " · " : ""}{it.required && <span>Required: <b className="text-[#2C312E]">{it.required}</b></span>}
                    </div>
                  )}
                </div>
              </button>
            </li>
          ))}
        </ul>
      </div>
      {unlocking && <Unlock onCancel={() => setUnlocking(false)} onDone={unlocked} />}
    </div>
  );
}

// Unlock: the phone's own lock (Stockbook app) or the Desk account's password
function Unlock({ onCancel, onDone }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const box = useRef(null);
  const phoneLock = (() => { try { return !!app()?.canConfirmPhoneLock?.(); } catch { return false; } })();
  useEffect(() => { if (!phoneLock) box.current?.focus(); }, [phoneLock]);
  useEffect(() => () => { delete window.stockbookPhoneUnlocked; }, []);
  const phoneUnlock = () => {
    window.stockbookPhoneUnlocked = (ok) => { if (ok) onDone(); else { try { app()?.pinApp?.(); } catch { /* old app */ } } };
    try { app().confirmPhoneLock("stockbookPhoneUnlocked"); } catch { toast.error("Use the password"); }
  };
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try { await api.post("/desk/unlock", { password }); onDone(); }
    catch (err) { setError(formatApiError(err.response?.data?.detail) || "Wrong password"); setPassword(""); box.current?.focus(); }
    finally { setBusy(false); }
  };
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-4" role="dialog">
      <form onSubmit={submit} className="bg-white rounded-3xl border border-[#E5E1DB] max-w-sm w-full p-7" data-testid="desk-unlock-dialog">
        <h2 className="font-serif text-3xl">Unlock</h2>
        <p className="mt-1 text-[#6B726C]">Only the shop can unlock this screen.</p>
        {phoneLock && (
          <button type="button" onClick={phoneUnlock} className="mt-5 w-full pill-btn inline-flex items-center justify-center gap-2 px-5 py-3 bg-[#4A5D4E] text-white text-lg" data-testid="desk-phone-lock">
            <LockOpen size={18} /> Use the phone's lock
          </button>
        )}
        <input ref={box} value={password} onChange={(e) => setPassword(e.target.value)} type="password" placeholder="Desk password" autoComplete="current-password"
          className="mt-4 w-full px-4 py-3 rounded-xl border border-[#E5E1DB] text-lg" data-testid="desk-unlock-password" />
        {error && <p className="mt-2 text-sm font-medium text-[#B04A3A]" data-testid="desk-unlock-error">{error}</p>}
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" onClick={onCancel} data-esc-close className="pill-btn px-5 py-2.5 border border-[#E5E1DB]">Cancel</button>
          <button type="submit" disabled={busy || !password} className="pill-btn px-6 py-2.5 bg-[#4A5D4E] text-white disabled:opacity-50">Unlock</button>
        </div>
      </form>
    </div>
  );
}

import React, { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router-dom";
import { Search, X, PillBottle, ClipboardList, Truck, Wallet, ShoppingBag, Undo2 } from "lucide-react";
import { api } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import MedName from "./MedName";
import { medText } from "../lib/medIndex";

const enc = encodeURIComponent;

/** The search button in the top bar: one box that finds medicines, items noted lately, suppliers,
 *  credit-book customers, customer orders and return lists, and jumps to the right page. */
export default function GlobalSearch() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    // Computers: "/" or Ctrl+K opens it (not while typing in a box)
    const onKey = (e) => {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "") || document.activeElement?.isContentEditable;
      if ((e.key === "/" && !typing) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) { e.preventDefault(); setOpen(true); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return (
    <>
      <button type="button" data-testid="global-search-btn" onClick={() => setOpen(true)} aria-label="Search everything" title="Search everything ( / )"
        className="pill-btn inline-flex items-center gap-2 px-3 sm:px-4 py-2 border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1]">
        <Search size={16} /><span className="text-sm hidden lg:inline text-[#5B6F6B]">Search</span>
      </button>
      {/* On the page body: the top bar's blur would otherwise squeeze the full-screen box into the bar */}
      {open && createPortal(<SearchScreen onClose={() => setOpen(false)} />, document.body)}
    </>
  );
}

function SearchScreen({ onClose }) {
  const { user } = useAuth();
  const admin = user?.role === "admin";
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const asked = useRef(0);

  useEffect(() => {
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = prev; window.removeEventListener("keydown", onKey); };
  }, [onClose]);

  useEffect(() => {
    const text = q.trim();
    if (text.replace(/[^a-z0-9ऀ-ॿ]/gi, "").length < 2) { setRes(null); setBusy(false); return undefined; }
    const n = ++asked.current;
    setBusy(true);
    const t = setTimeout(async () => {
      try {
        const { data } = await api.get("/find", { params: { q: text }, timeout: 8000, noRetry: true });
        if (n === asked.current) setRes(data);
      } catch { if (n === asked.current) setRes({ error: true }); }
      finally { if (n === asked.current) setBusy(false); }
    }, 200);
    return () => clearTimeout(t);
  }, [q]);

  const go = (to) => { onClose(); navigate(to); };
  const home = admin ? "/admin" : "/employee";
  const groups = res && !res.error ? [
    { key: "medicines", title: "Medicines", icon: PillBottle, rows: res.medicines.map((m) => ({
      id: m.id, main: <MedName name={m.name} id={m.id} />, sub: [m.company, m.supplier].filter(Boolean).join(" · "),
      to: admin ? `/admin/medicines?find=${enc(m.name)}` : `/employee?find=${enc(m.name)}` })) },
    { key: "items", title: "Noted lately", icon: ClipboardList, rows: res.items.map((l) => ({
      id: l.id, main: <MedName name={l.medicine_name} id={l.medicine_id} />, sub: [l.quantity && `Qty ${l.quantity}`, dayLabel(l.date), l.status === "ordered" && "Ordered", l.added_by_name].filter(Boolean).join(" · "),
      to: `${home}?find=${enc(l.medicine_name)}${admin ? `&date=${l.date}` : ""}` })) },
    { key: "suppliers", title: "Suppliers", icon: Truck, rows: res.suppliers.map((s) => ({
      id: s.id, main: s.name, sub: s.phone || "", to: `/admin?supplier=${enc(s.name)}` })) },
    { key: "customers", title: "Credit book", icon: Wallet, rows: res.customers.map((c) => ({
      id: c.id, main: c.name, sub: c.phone || "", to: `/credit?open=${enc(c.id)}` })) },
    { key: "orders", title: "Customer orders", icon: ShoppingBag, rows: res.orders.map((o) => ({
      id: o.id, main: `${medText(o.medicine_name, o.medicine_id)} — ${o.customer}`, sub: o.status === "arrived" ? "Arrived, to be given" : "Waiting", to: "/customers" })) },
    { key: "returns", title: "Return lists", icon: Undo2, rows: res.returns.map((r) => ({
      id: r.id, main: <MedName name={r.medicine_name} id={r.medicine_id} />, sub: [r.quantity, r.supplier_name].filter(Boolean).join(" · "), to: `/returns?find=${enc(r.medicine_name)}` })) },
  ].filter((g) => g.rows.length) : [];
  const first = groups[0]?.rows[0];

  return (
    <div className="fixed inset-0 z-50 bg-[#1A2E2C]/40 backdrop-blur-sm flex justify-center sm:pt-[8vh] sm:px-4" onClick={onClose} data-testid="global-search">
      <div role="dialog" aria-modal="true" aria-label="Search everything" onClick={(e) => e.stopPropagation()}
        className="bg-white w-full sm:max-w-xl sm:rounded-3xl border border-[#D9E6E3] flex flex-col h-full sm:h-auto sm:max-h-[80vh] overflow-hidden">
        <div className="flex items-center gap-2 p-3 border-b border-[#D9E6E3]">
          <Search size={18} className="text-[#5B6F6B] shrink-0 ml-1" />
          <input autoFocus data-testid="global-search-input" value={q} onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && first) go(first.to); }}
            placeholder="Medicine, supplier, customer, phone…" enterKeyHint="search"
            className="flex-1 min-w-0 py-2 text-base bg-transparent focus:outline-none" />
          <button type="button" onClick={onClose} aria-label="Close" className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={20} /></button>
        </div>
        <div className="flex-1 overflow-y-auto p-2" data-testid="global-search-results">
          {!res && !busy && (
            <p className="px-3 py-6 text-sm text-[#5B6F6B]">
              Type a medicine name, a supplier, or a customer's name or phone number. Everything in Stockbook is searched at once.
            </p>
          )}
          {busy && !res && <p className="px-3 py-6 text-sm text-[#5B6F6B]">Searching…</p>}
          {res?.error && <p className="px-3 py-6 text-sm text-[#B04A3A]">Couldn't search right now. Check the internet and try again.</p>}
          {res && !res.error && !groups.length && !busy && <p className="px-3 py-6 text-sm text-[#5B6F6B]">Nothing found for "{q.trim()}".</p>}
          {groups.map((g) => (
            <section key={g.key} className="mb-2" data-testid={`global-search-${g.key}`}>
              <div className="flex items-center gap-2 px-3 pt-2 pb-1 text-[0.6875rem] uppercase tracking-[0.18em] text-[#5B6F6B]">
                <g.icon size={13} /> {g.title}
              </div>
              {g.rows.map((r) => (
                <button key={r.id} type="button" onClick={() => go(r.to)}
                  className="w-full text-left px-3 py-2.5 rounded-xl hover:bg-[#EAF3F1] focus:bg-[#EAF3F1] focus:outline-none">
                  <div className="text-sm font-medium text-[#1A2E2C] break-words">{r.main}</div>
                  {r.sub && <div className="text-xs text-[#5B6F6B] mt-0.5 break-words">{r.sub}</div>}
                </button>
              ))}
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}

function dayLabel(d) {
  const today = new Date();
  const iso = (x) => `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
  if (d === iso(today)) return "Today";
  const y = new Date(today); y.setDate(y.getDate() - 1);
  if (d === iso(y)) return "Yesterday";
  return new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

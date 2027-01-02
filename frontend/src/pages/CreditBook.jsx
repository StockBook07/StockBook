import React, { useCallback, useEffect, useMemo, useState } from "react";
import { seenOf } from "../lib/conflict";
import { sendOrKeep } from "../lib/offlineQueue";
import { shopDay } from "../lib/phoneClock";
import WaitingHere from "../components/WaitingHere";
import { toast } from "sonner";
import { MessageCircle, Plus, Search, Trash2, Wallet, X, Pencil, ArrowDownLeft, ArrowUpRight } from "lucide-react";
import AppShell from "../components/AppShell";
import Sheet, { EmptyState } from "../components/Sheet";
import { PageHeader, Field, input, primaryBtn, lightBtn, shortDate } from "../components/PageBits";
import { api, formatApiError } from "../lib/api";
import { useLiveRefresh } from "../lib/live";
import { whatsappUrl, openExternal } from "../lib/device";
import { dailyNow } from "../lib/daily";
import { AMOUNT_UNCLEAR, rupees, typedAmount, typedPrice } from "../lib/money";
import { askConfirm } from "../components/ConfirmDialog";
import { quickUndoToast } from "../lib/undo";
import { useAuth } from "../context/AuthContext";
import { useFindParam } from "../lib/findParam";

const wa = (phone) => (phone && phone.length === 10 ? "91" + phone : phone || "");

function Balance({ value, big = false }) {
  const cls = big ? "text-3xl font-semibold" : "text-lg font-semibold";
  if (value > 0) return <span className={`${cls} text-[#B04A3A]`}>₹{rupees(value)}</span>;
  if (value < 0) return <span className={`${cls} text-[#1F6B3B]`}>₹{rupees(-value)} <span className="text-xs font-medium">advance</span></span>;
  return <span className={`${big ? "text-2xl" : "text-sm"} font-medium text-[#1F6B3B]`}>Settled</span>;
}

function NewCustomer({ open, onClose, onSaved }) {
  const blank = { name: "", phone: "", note: "", amount: "" };
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (open) setF(blank); }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    if (f.amount.trim() && typedPrice(f.amount) === null) { toast.error(AMOUNT_UNCLEAR); return; }
    setBusy(true);
    try {
      const amt = typedAmount(f.amount);
      const data = await sendOrKeep("post", "/credit/customers", { name: f.name, phone: f.phone, note: f.note, ...(amt > 0 ? { amount: amt, date: shopDay() } : {}) },
        undefined, { about: f.name, first: true });
      if (!data) { onSaved(null); return; } // no internet: kept on this phone
      toast.success(`${data.name} added`);
      onSaved(data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  return (
    <Sheet open={open} onClose={onClose} title="New customer" testid="credit-new-sheet">
      <form onSubmit={save} className="space-y-3">
        <Field label="Name"><input className={input} value={f.name} onChange={set("name")} autoFocus required data-testid="credit-new-name" /></Field>
        <Field label="Phone (for WhatsApp reminders)"><input className={input} inputMode="tel" value={f.phone} onChange={set("phone")} data-testid="credit-new-phone" /></Field>
        <Field label="Already owes (₹, optional)"><input className={input} inputMode="decimal" value={f.amount} onChange={set("amount")} placeholder="0" data-testid="credit-new-amount" /></Field>
        <Field label="Note (optional)"><input className={input} value={f.note} onChange={set("note")} placeholder="e.g. Pays on the 1st" /></Field>
        <button type="submit" disabled={busy || !f.name.trim()} className={`${primaryBtn} w-full sm:w-auto`} data-testid="credit-new-save">Add customer</button>
      </form>
    </Sheet>
  );
}

function CustomerSheet({ id, onClose, onChanged }) {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [c, setC] = useState(null);
  const [kind, setKind] = useState("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setC(null); setKind(""); setAmount(""); setNote(""); setEditing(null);
    if (id) api.get(`/credit/customers/${id}`).then((r) => setC(r.data)).catch((err) => toast.error(formatApiError(err.response?.data?.detail)));
  }, [id]);

  const done = (data, msg) => { setC(data); onChanged(); if (msg) toast.success(msg); };
  const addEntry = async (e) => {
    e.preventDefault();
    const amt = typedAmount(amount);
    if (amt === null) { toast.error(AMOUNT_UNCLEAR); return; }
    setBusy(true);
    try {
      const data = await sendOrKeep("post", "/credit/entries", { customer_id: id, kind, amount: amt, note, date: shopDay() },
        undefined, { about: c.name, first: true });
      if (data) done(data, kind === "gave" ? `₹${rupees(amt)} added to ${data.name}'s credit` : `Payment of ₹${rupees(amt)} saved`);
      setKind(""); setAmount(""); setNote("");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const removeEntry = async (en) => {
    try {
      const { data } = await api.delete(`/credit/entries/${en.id}`);
      done(data);
      quickUndoToast(`Entry of ₹${rupees(en.amount)} deleted`, data.quick_undo, async () => { try { setC((await api.get(`/credit/customers/${id}`)).data); } catch { /* */ } onChanged(); });
    }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const remind = async () => {
    const shop = dailyNow().shop_name;
    const text = `Hello ${c.name}, this is a friendly reminder from ${shop || "your medical store"}. `
      + `Your pending amount is ₹${rupees(c.balance)}. Please pay when you can. Thank you!`;
    openExternal(whatsappUrl(wa(c.phone), text));
    try { setC((await api.post(`/credit/customers/${id}/reminded`)).data); } catch { /* the message still went */ }
  };
  const saveEdit = async (e) => {
    e.preventDefault();
    try { done((await api.patch(`/credit/customers/${id}`, { name: editing.name, phone: editing.phone, note: editing.note }, { seen: editing.seen })).data, "Saved"); setEditing(null); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const removeCustomer = async () => {
    const owes = c.balance > 0 ? ` They still owe ₹${rupees(c.balance)}.` : "";
    // Ask only when money is still due; otherwise Undo is enough
    if (owes && !(await askConfirm(`Remove ${c.name} and all their entries?${owes}`, { yes: "Remove" }))) return;
    try { const { data } = await api.delete(`/credit/customers/${id}`, { seen: { balance: c.balance, entries: c.entries } }); quickUndoToast(`${c.name} removed`, data.quick_undo, onChanged); onChanged(); onClose(); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const canDelete = (en) => isAdmin || (en.by_id === user?.id && Date.now() - new Date(en.created_at).getTime() < 15 * 60 * 1000);

  return (
    <Sheet open={!!id} onClose={onClose} title={c?.name || "…"} testid="credit-customer-sheet">
      {!c ? <p className="text-sm text-[#5B6F6B]">Loading…</p> : (
        <div>
          {editing ? (
            <form onSubmit={saveEdit} className="space-y-3 mb-4 rounded-2xl bg-[#F5FAF9] p-3.5">
              <Field label="Name"><input className={input} value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} /></Field>
              <Field label="Phone"><input className={input} inputMode="tel" value={editing.phone} onChange={(e) => setEditing({ ...editing, phone: e.target.value })} /></Field>
              <Field label="Note"><input className={input} value={editing.note} onChange={(e) => setEditing({ ...editing, note: e.target.value })} /></Field>
              <div className="flex gap-2"><button type="submit" className={primaryBtn}>Save</button><button type="button" className={lightBtn} onClick={() => setEditing(null)}>Cancel</button></div>
            </form>
          ) : (
            <div className="-mt-2 mb-4 flex items-start gap-2 text-sm text-[#5B6F6B]">
              <span className="flex-1">{[c.phone, c.note].filter(Boolean).join(" · ") || "No phone number"}</span>
              <button type="button" onClick={() => setEditing({ seen: seenOf(c, "name", "phone", "note"), name: c.name, phone: c.phone, note: c.note })} className="inline-flex items-center gap-1 text-[#0F766E]" data-testid="credit-edit"><Pencil size={13} /> Edit</button>
            </div>
          )}
          <div className="rounded-2xl border border-[#D9E6E3] p-4 text-center" data-testid="credit-balance">
            <div className="text-xs uppercase tracking-[0.2em] text-[#5B6F6B] mb-1">{c.balance > 0 ? "To collect" : c.balance < 0 ? "Paid in advance" : "Balance"}</div>
            <Balance value={c.balance} big />
            {c.reminded_at && <div className="mt-1 text-xs text-[#5B6F6B]">Reminded {shortDate(c.reminded_at)}</div>}
          </div>
          <WaitingHere match={/^\/credit\//} note="Not counted in the amounts shown here yet. They are added when the internet is back." />
          <div className="mt-3 grid grid-cols-2 gap-2">
            <button type="button" onClick={() => setKind("gave")} data-testid="credit-gave"
              className={`pill-btn inline-flex items-center justify-center gap-1.5 py-3 text-sm border ${kind === "gave" ? "bg-[#B04A3A] text-white border-[#B04A3A]" : "border-[#E9C9C1] text-[#B04A3A]"}`}>
              <ArrowUpRight size={16} /> Gave on credit
            </button>
            <button type="button" onClick={() => setKind("got")} data-testid="credit-got"
              className={`pill-btn inline-flex items-center justify-center gap-1.5 py-3 text-sm border ${kind === "got" ? "bg-[#1F8F4E] text-white border-[#1F8F4E]" : "border-[#BFE3CB] text-[#1F6B3B]"}`}>
              <ArrowDownLeft size={16} /> Got payment
            </button>
          </div>
          {kind && (
            <form onSubmit={addEntry} className="mt-3 rounded-2xl bg-[#F5FAF9] p-3.5 space-y-2" data-testid="credit-entry-form">
              <input className={input} inputMode="decimal" autoFocus placeholder="Amount (₹)" value={amount} onChange={(e) => setAmount(e.target.value)} data-testid="credit-amount" />
              <input className={input} placeholder={kind === "gave" ? "What for? e.g. BP medicines" : "Note (optional), e.g. cash / UPI"} value={note} onChange={(e) => setNote(e.target.value)} data-testid="credit-note" />
              <button type="submit" disabled={busy || !(parseFloat(amount) > 0)} className={`${primaryBtn} w-full`} data-testid="credit-entry-save">
                {kind === "gave" ? "Add to credit" : "Save payment"}
              </button>
            </form>
          )}
          {c.balance > 0 && (
            <button type="button" onClick={remind} disabled={!c.phone} data-testid="credit-remind"
              className="mt-3 w-full pill-btn inline-flex items-center justify-center gap-2 py-3 text-sm bg-[#1F8F4E] text-white disabled:opacity-40">
              <MessageCircle size={16} /> {c.phone ? "Remind on WhatsApp" : "Add a phone number to remind on WhatsApp"}
            </button>
          )}
          <h3 className="mt-6 mb-2 text-xs uppercase tracking-[0.2em] text-[#5B6F6B]">History</h3>
          {c.history.length === 0 ? <p className="text-sm text-[#5B6F6B]">No entries yet.</p> : (
            <ul className="divide-y divide-[#EEF4F2]" data-testid="credit-history">
              {c.history.map((en) => (
                <li key={en.id} className="flex items-center gap-3 py-2.5">
                  <span className={`h-8 w-8 rounded-full grid place-items-center shrink-0 ${en.kind === "gave" ? "bg-[#F7E9E4] text-[#B04A3A]" : "bg-[#E3F3E8] text-[#1F6B3B]"}`}>
                    {en.kind === "gave" ? <ArrowUpRight size={15} /> : <ArrowDownLeft size={15} />}
                  </span>
                  <span className="flex-1 min-w-0">
                    <span className="block text-sm text-[#1A2E2C]">{en.kind === "gave" ? "Gave on credit" : "Got payment"}{en.note ? ` · ${en.note}` : ""}</span>
                    <span className="block text-xs text-[#5B6F6B]">{shortDate(en.date)} · {en.by_name}</span>
                  </span>
                  <span className={`font-semibold ${en.kind === "gave" ? "text-[#B04A3A]" : "text-[#1F6B3B]"}`}>{en.kind === "gave" ? "+" : "−"}₹{rupees(en.amount)}</span>
                  {canDelete(en) && (
                    <button type="button" onClick={() => removeEntry(en)} aria-label="Delete entry" className="p-1.5 rounded-full text-[#5B6F6B] hover:text-[#B42318] hover:bg-[#FEECEC]"><Trash2 size={14} /></button>
                  )}
                </li>
              ))}
            </ul>
          )}
          {isAdmin && (
            <button type="button" onClick={removeCustomer} className="mt-6 text-sm text-[#B42318] underline" data-testid="credit-remove">Remove this customer</button>
          )}
        </div>
      )}
    </Sheet>
  );
}

/** Credit book (udhaar khata): who owes the shop how much. */
export default function CreditBook() {
  const [book, setBook] = useState(null);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [openId, setOpenId] = useState(null);
  useFindParam(setOpenId, "open"); // opened from the one search box
  const load = useCallback(async () => {
    try { setBook((await api.get("/credit")).data); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  }, []);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);

  const shown = useMemo(() => {
    if (!book) return [];
    const w = q.trim().toLowerCase();
    return w ? book.customers.filter((c) => `${c.name} ${c.phone}`.toLowerCase().includes(w)) : book.customers;
  }, [book, q]);

  return (
    <AppShell>
      <div className="max-w-3xl mx-auto px-4 md:px-6 py-6 md:py-12">
        <PageHeader kicker="Customers" title="Credit book">
          Keep track of money customers owe the shop. Add what you give on credit and what they pay back, and send a polite reminder on WhatsApp.
        </PageHeader>

        {book && (
          <div className="rounded-3xl bg-gradient-to-br from-[#0F766E] to-[#115E59] text-white p-5 flex items-center gap-4" data-testid="credit-total">
            <span className="h-12 w-12 rounded-2xl bg-white/15 grid place-items-center"><Wallet size={22} /></span>
            <div className="flex-1">
              <div className="text-xs uppercase tracking-[0.2em] text-white/80">To collect</div>
              <div className="text-3xl font-semibold">₹{rupees(book.total_due)}</div>
              <div className="text-sm text-white/85">{book.owing} {book.owing === 1 ? "customer owes" : "customers owe"} money</div>
            </div>
          </div>
        )}

        <WaitingHere match={/^\/credit\//} note="Not counted in the amounts shown here yet. They are added when the internet is back." />

        <div className="mt-5 flex items-center gap-2">
          <label className="flex-1 min-w-0 flex items-center gap-2 px-4 py-2.5 rounded-full border border-[#D9E6E3] bg-white">
            <Search size={16} className="text-[#5B6F6B] shrink-0" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a customer…" className="flex-1 min-w-0 bg-transparent outline-none text-sm" data-testid="credit-search" />
            {q && <button type="button" onClick={() => setQ("")} aria-label="Clear"><X size={16} /></button>}
          </label>
          <button type="button" onClick={() => setAdding(true)} data-testid="credit-new"
            className="pill-btn inline-flex items-center gap-1.5 px-4 py-2.5 bg-[#0F766E] text-white text-sm shrink-0"><Plus size={16} /> New</button>
        </div>

        <div className="mt-4">
          {!book ? <p className="text-sm text-[#5B6F6B]">Loading…</p> : book.customers.length === 0 ? (
            <EmptyState icon={Wallet} title="No credit customers yet" text="When a customer takes medicines and pays later, add them here so nothing is forgotten."
              action="Add a customer" onAction={() => setAdding(true)} testid="credit-empty" />
          ) : shown.length === 0 ? (
            <p className="text-sm text-[#5B6F6B] text-center py-6">No customer matches “{q.trim()}”.</p>
          ) : (
            <ul className="space-y-2" data-testid="credit-list">
              {shown.map((c) => (
                <li key={c.id}>
                  <button type="button" onClick={() => setOpenId(c.id)} data-testid={`credit-row-${c.id}`}
                    className="w-full flex items-center gap-3 text-left rounded-2xl border border-[#D9E6E3] bg-white p-3.5 hover:border-[#0F766E]/40">
                    <span className="h-10 w-10 rounded-full bg-[#E6F2F0] text-[#0F766E] grid place-items-center font-semibold shrink-0">{c.name.slice(0, 1).toUpperCase()}</span>
                    <span className="flex-1 min-w-0">
                      <span className="block font-medium text-[#1A2E2C] truncate">{c.name}</span>
                      <span className="block text-xs text-[#5B6F6B] truncate">{[c.phone, c.last_date && `Last entry ${shortDate(c.last_date)}`].filter(Boolean).join(" · ") || "No entries yet"}</span>
                    </span>
                    <Balance value={c.balance} />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      <NewCustomer open={adding} onClose={() => setAdding(false)} onSaved={(c) => { setAdding(false); if (c) { load(); setOpenId(c.id); } }} />
      <CustomerSheet id={openId} onClose={() => setOpenId(null)} onChanged={load} />
    </AppShell>
  );
}

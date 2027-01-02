import React, { useCallback, useEffect, useState } from "react";
import AppShell from "../components/AppShell";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import { seenOf } from "../lib/conflict";
import { sendOrKeep } from "../lib/offlineQueue";
import WaitingHere from "../components/WaitingHere";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { MessageCircle, Check, PackageCheck, X, Trash2, Pause, Play, Plus, ShoppingBag, CalendarHeart } from "lucide-react";
import { useLiveRefresh } from "../lib/live";
import { whatsappUrl, openExternal } from "../lib/device";
import { dailyNow } from "../lib/daily";

// Customer message: + shop name
const signed = (text) => (dailyNow().shop_name ? `${text}\n— ${dailyNow().shop_name}` : text);
import { CATEGORIES } from "../lib/categories";
import { quickUndoToast } from "../lib/undo";
import Sheet, { EmptyState } from "../components/Sheet";
import { PageHeader, Card, Tabs, Field, input, primaryBtn, lightBtn, shortDate, todayStr } from "../components/PageBits";
import MedName from "../components/MedName";
import { medText } from "../lib/medIndex";

const wa = (phone) => (phone && phone.length === 10 ? "91" + phone : phone || "");

function OrderForm({ onSaved }) {
  const blank = { customer: "", phone: "", medicine_name: "", medicine_id: null, quantity: "", advance: "", note: "", category: "ethical", note_on_board: true };
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    if (!f.customer.trim() || !f.medicine_name.trim()) { toast.error("Type the customer's name and the medicine"); return; }
    setBusy(true);
    try {
      const data = await sendOrKeep("post", "/customer-orders", f, undefined, { first: true });
      if (data) toast.success(f.note_on_board ? "Saved — and put on today's list" : "Saved");
      setF(blank);
      onSaved();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  return (
    <div>
      <form onSubmit={save} className="grid gap-3 md:grid-cols-3" data-testid="order-form">
        <Field label="Customer name"><input className={input} value={f.customer} onChange={set("customer")} data-main-input data-testid="order-customer" /></Field>
        <Field label="Phone (for WhatsApp)"><input className={input} value={f.phone} onChange={set("phone")} inputMode="tel" data-testid="order-phone" /></Field>
        <Field label="Medicine">
          <MedicineAutocomplete compact value={f.medicine_name} testid="order-medicine" placeholder="Medicine the customer wants"
            onChange={(v) => setF((x) => ({ ...x, medicine_name: v, medicine_id: null }))}
            onSelect={(m) => setF((x) => ({ ...x, medicine_name: m.name, medicine_id: m.id }))} />
        </Field>
        <Field label="Quantity"><input className={input} value={f.quantity} onChange={set("quantity")} placeholder="e.g. 2 strips" data-testid="order-qty" /></Field>
        <Field label="Advance taken (₹)"><input className={input} value={f.advance} onChange={set("advance")} inputMode="decimal" /></Field>
        <Field label="Note"><input className={input} value={f.note} onChange={set("note")} placeholder="e.g. needs by Friday" /></Field>
        <div className="md:col-span-3 flex flex-wrap items-center gap-4">
          <label className="inline-flex items-center gap-2 text-sm text-[#1A2E2C]">
            <input type="checkbox" checked={f.note_on_board} onChange={set("note_on_board")} className="h-4 w-4 accent-[#0F766E]" />
            Also put it on today's order list, section
          </label>
          <select value={f.category} onChange={set("category")} disabled={!f.note_on_board}
            className="h-9 px-2 rounded-lg border border-[#D9E6E3] bg-white text-sm disabled:opacity-50">
            {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <button type="submit" disabled={busy} className={`${primaryBtn} ml-auto`} data-testid="order-save"><Plus size={15} /> Save order</button>
        </div>
      </form>
    </div>
  );
}

function Orders() {
  const [items, setItems] = useState(null);
  const [show, setShow] = useState("open");
  const [adding, setAdding] = useState(false);
  const load = useCallback(() => api.get("/customer-orders", { params: { show } }).then((r) => setItems(r.data)).catch(() => {}), [show]);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);
  const change = async (o, body, msg) => {
    try {
      const data = await sendOrKeep("patch", `/customer-orders/${o.id}`, body, undefined, { seen: seenOf(o, "status"), about: `${medText(o.medicine_name, o.medicine_id)} for ${o.customer}`, first: true });
      if (!data) { setItems((p) => p.map((x) => (x.id === o.id ? { ...x, ...(body.status ? { status: body.status } : {}) } : x))); return; }
      if (msg) toast.success(msg);
      load();
    }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const tell = (o) => {
    const text = `Hello ${o.customer}, your medicine ${medText(o.medicine_name, o.medicine_id)}${o.quantity ? ` (${o.quantity})` : ""} has arrived. Please collect it from the shop.`;
    openExternal(whatsappUrl(wa(o.phone), signed(text)));
    change(o, { told: true });
  };
  const remove = async (o) => {
    try { const { data } = await api.delete(`/customer-orders/${o.id}`, { seen: seenOf(o, "status", "customer", "phone", "medicine_name", "quantity", "note", "advance") }); load(); quickUndoToast("Order deleted", data.quick_undo, load); } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  return (
    <>
      <Sheet open={adding} onClose={() => setAdding(false)} title="New customer order" testid="order-sheet">
        <OrderForm onSaved={() => { load(); setAdding(false); }} />
      </Sheet>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <h2 className="font-serif text-2xl text-[#1A2E2C]">{show === "open" ? "Waiting orders" : "Finished orders"}</h2>
        <button type="button" className={`${lightBtn} ml-auto`} onClick={() => setShow(show === "open" ? "done" : "open")} data-testid="orders-toggle">
          {show === "open" ? "Show finished" : "Show waiting"}
        </button>
        <button type="button" className={primaryBtn} onClick={() => setAdding(true)} data-testid="order-new"><Plus size={15} /> New order</button>
      </div>
      {items && items.length === 0 && (show === "open"
        ? <EmptyState icon={ShoppingBag} title="No waiting orders" text="When a customer asks for a medicine you don't have, note it here. You can tell them on WhatsApp when it arrives."
            action="Note a customer order" onAction={() => setAdding(true)} testid="orders-empty" />
        : <p className="text-sm text-[#5B6F6B]">Nothing finished yet.</p>)}
      <WaitingHere match={/^\/customer-orders/} />
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="orders-list">
        {(items || []).map((o) => (
          <Card key={o.id} className={o.status === "arrived" ? "border-[#0F766E]" : ""} data-testid="order-row">
            <div className="flex items-start gap-2">
              <div className="min-w-0">
                <div className="font-medium text-[#1A2E2C]"><MedName name={o.medicine_name} id={o.medicine_id} />{o.quantity && <span className="text-[#5B6F6B] font-normal"> · {o.quantity}</span>}</div>
                <div className="text-sm text-[#1A2E2C]">{o.customer}{o.phone && <span className="text-[#5B6F6B]"> · {o.phone}</span>}</div>
                <div className="text-xs text-[#5B6F6B] mt-1">
                  {shortDate(o.created_at)} by {o.added_by_name}{o.advance && <> · advance ₹{o.advance}</>}{o.note && <> · {o.note}</>}
                </div>
              </div>
              <span className={`ml-auto shrink-0 text-[0.625rem] uppercase tracking-wider font-semibold px-2 py-0.5 rounded-full ${
                o.status === "arrived" ? "bg-[#DDEEEA] text-[#0F766E]" : o.status === "waiting" ? "bg-[#EAF3F1] text-[#5B6F6B]" : "bg-[#EAF3F1] text-[#5B6F6B]"}`}>
                {o.status === "arrived" ? (o.told_at ? "told" : "arrived") : o.status}
              </span>
            </div>
            <div className="mt-3 flex flex-wrap gap-2">
              {o.status === "waiting" && <button type="button" className={lightBtn} onClick={() => change(o, { status: "arrived" }, "Marked as arrived")} data-testid="order-arrived"><PackageCheck size={13} /> Arrived</button>}
              {o.status === "arrived" && <button type="button" className={lightBtn} onClick={() => tell(o)} data-testid="order-tell"><MessageCircle size={13} /> Tell on WhatsApp</button>}
              {(o.status === "waiting" || o.status === "arrived") && <>
                <button type="button" className={lightBtn} onClick={() => change(o, { status: "given" }, "Done")} data-testid="order-given"><Check size={13} /> Given</button>
                <button type="button" className={lightBtn} onClick={() => change(o, { status: "cancelled" })}><X size={13} /> Cancel</button>
              </>}
              {(o.status === "given" || o.status === "cancelled") && <button type="button" className={lightBtn} onClick={() => change(o, { status: "waiting" })}>Open again</button>}
              <button type="button" className={`${lightBtn} ml-auto`} onClick={() => remove(o)} aria-label="Delete"><Trash2 size={13} /></button>
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}

function RefillForm({ onSaved }) {
  const blank = { customer: "", phone: "", medicines: "", every_days: 30, next_due: "", note: "" };
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    if (!f.customer.trim()) { toast.error("Type the customer's name"); return; }
    setBusy(true);
    try {
      await api.post("/refills", { ...f, every_days: Number(f.every_days) || 30, next_due: f.next_due || null });
      toast.success("Reminder saved");
      setF(blank);
      onSaved();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  return (
    <div>
      <form onSubmit={save} className="grid gap-3 md:grid-cols-3" data-testid="refill-form">
        <Field label="Customer name"><input className={input} value={f.customer} onChange={set("customer")} data-main-input data-testid="refill-customer" /></Field>
        <Field label="Phone (for WhatsApp)"><input className={input} value={f.phone} onChange={set("phone")} inputMode="tel" data-testid="refill-phone" /></Field>
        <Field label="Medicines taken every month"><input className={input} value={f.medicines} onChange={set("medicines")} placeholder="e.g. Glycomet 500, Telma 40" data-testid="refill-meds" /></Field>
        <Field label="Every how many days">
          <select className={input} value={f.every_days} onChange={set("every_days")}>
            {[7, 10, 15, 20, 28, 30, 45, 60, 90].map((n) => <option key={n} value={n}>{n} days</option>)}
          </select>
        </Field>
        <Field label="Next due (leave empty = from today)"><input type="date" className={input} value={f.next_due} onChange={set("next_due")} /></Field>
        <Field label="Note"><input className={input} value={f.note} onChange={set("note")} /></Field>
        <div className="md:col-span-3 flex"><button type="submit" disabled={busy} className={`${primaryBtn} ml-auto`} data-testid="refill-save"><Plus size={15} /> Save reminder</button></div>
      </form>
    </div>
  );
}

function Refills() {
  const [items, setItems] = useState(null);
  const [adding, setAdding] = useState(false);
  const load = useCallback(() => api.get("/refills").then((r) => setItems(r.data)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load);
  const today = todayStr();
  const act = async (x, path, msg) => {
    try { await api.post(`/refills/${x.id}/${path}`); if (msg) toast.success(msg); load(); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const patch = async (x, body) => {
    try { await api.patch(`/refills/${x.id}`, body, { seen: seenOf(x, "active") }); load(); } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const remind = (x) => {
    const text = `Hello ${x.customer}, your monthly medicines${x.medicines ? ` (${x.medicines})` : ""} are due. Shall we keep them ready for you?`;
    openExternal(whatsappUrl(wa(x.phone), signed(text)));
    act(x, "reminded");
  };
  const remove = async (x) => {
    try { const { data } = await api.delete(`/refills/${x.id}`); load(); quickUndoToast("Reminder deleted", data.quick_undo, load); } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const due = (items || []).filter((x) => x.active && x.next_due <= today);
  return (
    <>
      <Sheet open={adding} onClose={() => setAdding(false)} title="New refill reminder" testid="refill-sheet">
        <RefillForm onSaved={() => { load(); setAdding(false); }} />
      </Sheet>
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <h2 className="font-serif text-2xl text-[#1A2E2C]">Regular customers</h2>
        <button type="button" className={`${primaryBtn} ml-auto`} onClick={() => setAdding(true)} data-testid="refill-new"><Plus size={15} /> New reminder</button>
      </div>
      {due.length > 0 && <p className="mb-3 text-sm text-[#B04A3A]" data-testid="refills-due">{due.length} customer{due.length > 1 ? "s are" : " is"} due today or late — send them a reminder.</p>}
      {items && items.length === 0 && <EmptyState icon={CalendarHeart} title="No reminders yet" text="Add customers who buy the same medicines every month. Stockbook tells you when they are due."
        action="Add a regular customer" onAction={() => setAdding(true)} testid="refills-empty" />}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3" data-testid="refills-list">
        {(items || []).map((x) => {
          const late = x.active && x.next_due <= today;
          return (
            <Card key={x.id} className={`${late ? "border-[#B04A3A]" : ""} ${x.active ? "" : "opacity-60"}`} data-testid="refill-row">
              <div className="flex items-start gap-2">
                <div className="min-w-0">
                  <div className="font-medium text-[#1A2E2C]">{x.customer}{x.phone && <span className="text-[#5B6F6B] font-normal text-sm"> · {x.phone}</span>}</div>
                  {x.medicines && <div className="text-sm text-[#1A2E2C]">{x.medicines}</div>}
                  <div className="text-xs text-[#5B6F6B] mt-1">
                    Every {x.every_days} days{x.last_done && <> · last given {shortDate(x.last_done)}</>}{x.reminded_at && <> · reminded {shortDate(x.reminded_at)}</>}{x.note && <> · {x.note}</>}
                  </div>
                </div>
                <span className={`ml-auto shrink-0 text-xs font-medium ${late ? "text-[#B04A3A]" : "text-[#5B6F6B]"}`}>
                  {x.active ? (late ? "Due " : "Next ") + shortDate(x.next_due) : "Paused"}
                </span>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {x.active && <button type="button" className={lightBtn} onClick={() => remind(x)} data-testid="refill-remind"><MessageCircle size={13} /> Remind on WhatsApp</button>}
                {x.active && <button type="button" className={lightBtn} onClick={() => act(x, "done", "Next reminder set")} data-testid="refill-done"><Check size={13} /> Medicines given</button>}
                <button type="button" className={lightBtn} onClick={() => patch(x, { active: !x.active })}>{x.active ? <><Pause size={13} /> Pause</> : <><Play size={13} /> Start again</>}</button>
                <button type="button" className={`${lightBtn} ml-auto`} onClick={() => remove(x)} aria-label="Delete"><Trash2 size={13} /></button>
              </div>
            </Card>
          );
        })}
      </div>
    </>
  );
}

export default function Customers() {
  const [tab, setTab] = useState("orders");
  return (
    <AppShell>
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-8 md:py-12">
        <PageHeader kicker="Customers" title="Customer orders & refills">
          Note medicines a customer asked for that aren't in stock, tell them on WhatsApp when they arrive, and remind regular customers when their monthly medicines are due.
        </PageHeader>
        <Tabs value={tab} onChange={setTab} tabs={[{ id: "orders", label: "Special orders" }, { id: "refills", label: "Refill reminders" }]} />
        {tab === "orders" ? <Orders /> : <Refills />}
      </div>
    </AppShell>
  );
}

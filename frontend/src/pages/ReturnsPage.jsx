import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import AppShell from "../components/AppShell";
import { seenOf } from "../lib/conflict";
import { sendOrKeep } from "../lib/offlineQueue";
import WaitingHere from "../components/WaitingHere";
import { EmptyState } from "../components/Sheet";
import { focusMainInput } from "../lib/quickAdd";
import FindBox from "../components/FindBox";
import MedicineAutocomplete, { forgetReturnSuggestions } from "../components/MedicineAutocomplete";
import QtyInput from "../components/QtyInput";
import { tallyKeys, focusStep } from "../lib/tally";
import { api, formatApiError } from "../lib/api";
import { useAuth } from "../context/AuthContext";
import SupplierNameInput from "../components/SupplierNameInput";
import UnsortedReturns from "../components/UnsortedReturns";
import { confirmQtyMrp } from "../components/ConfirmDialog";
import { joinQty, splitQty } from "../lib/returnsQty";
import { fillPicked, fillDetails } from "../lib/returnFill";
import { useLiveRefresh } from "../lib/live";
import { whatsappUrl, openExternal, saveDownload, printPdf } from "../lib/device";
import { byDay, dayLabel, returnText, datesShown, saveDatesShown } from "../lib/returnText";
import { toast } from "sonner";
import { Undo2, Plus, Pencil, Trash2, Copy, MessageCircle, Check, PackageOpen, X, FileText, Printer, ChevronDown, Combine, QrCode } from "lucide-react";
import { smartMatch } from "../lib/search";
import CompanyInput from "../components/CompanyInput";
import { editOnDoubleClick } from "../lib/dblclick";
import { useFindParam } from "../lib/findParam";
import ReturnLinksSheet from "../components/ReturnLinksSheet";
import { lineProblem, lineTotal, typedCount } from "../lib/money";
import { useVoiceBoxes } from "../lib/useVoiceBoxes";
import { groupReturns, NO_SUPPLIER } from "../lib/returnGroups";
import MedName from "../components/MedName";
import { medText } from "../lib/medIndex";

const emptyForm = { supplier_name: "", medicine_id: null, medicine_name: "", company: "", quantity: "", mrp: "", pack: "" };

function withPack({ pack, ...f }) {
  return { ...f, quantity: joinQty(f.quantity, pack) };
}
// Which box is which for the voice keyboard (each box's data-step)
const GROUP_STEPS = { quantity: 1, medicine_name: 2, company: 3, pack: 4, mrp: 5 };
const FORM_STEPS = { quantity: 2, medicine_name: 3, company: 4, pack: 5, mrp: 6 };
const packCls = "w-full px-3 py-2 rounded-lg bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40";

const RETURN_SEEN = ["supplier_name", "medicine_name", "company", "quantity", "mrp"];
const money = (n) => n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** A list's total at MRP. What can't be counted for sure is said, never guessed. */
function ListTotal({ items, className = "" }) {
  const { amount, notCounted } = lineTotal(items);
  return (
    <>
      <span className={className}>₹{money(amount)}</span>
      {notCounted > 0 && <span className="block text-[0.6875rem] font-normal text-[#B04A3A]" data-testid="return-not-counted">
        {notCounted} item{notCounted === 1 ? "" : "s"} not counted</span>}
    </>
  );
}

/** Small add-row at the bottom of a supplier's card: keeps adding to that party. */
function GroupAddRow({ supplier, listNo, listId, onAdded, onClose }) {
  const [f, setF] = useState({ medicine_id: null, medicine_name: "", company: "", quantity: "", mrp: "", pack: "" });
  const [k, setK] = useState(0);
  const [saving, setSaving] = useState(false);
  const rowRef = useRef(null);
  const voice = useVoiceBoxes({ formRef: rowRef, form: f, setForm: setF, steps: GROUP_STEPS });
  const cls = "w-full px-3 py-2 rounded-lg bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40";
  const submit = async (e) => {
    e.preventDefault();
    if (!f.medicine_name.trim()) { toast.error("Type the item name"); return; }
    if (saving || !(await confirmQtyMrp(f.quantity, f.mrp))) return;
    setSaving(true);
    try {
      const body = withPack(f);
      const data = await sendOrKeep("post", "/returns", listNo ? { ...body, list_no: listNo, ...(listId ? { list_id: listId } : {}) }
        : { ...body, supplier_name: supplier === NO_SUPPLIER ? "" : supplier }, undefined, { first: true }); // same list as the card
      forgetReturnSuggestions();
      if (data) onAdded(data);
      setF({ medicine_id: null, medicine_name: "", company: "", quantity: "", mrp: "", pack: "" });
      setK((x) => x + 1);
      focusStep(rowRef, 1); // next item: back to QTY
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setSaving(false); }
  };
  return (
    <form ref={rowRef} {...voice} onSubmit={submit} onKeyDown={tallyKeys({ onSubmit: (f) => f.requestSubmit() })} className="grid gap-2 grid-cols-6 md:grid-cols-12 items-center px-4 py-2.5 bg-[#F5FAF9] border-t border-[#D9E6E3]" data-testid={`return-group-form-${supplier}`}>
      <QtyInput kind="return" autoFocus data-step="1" enterKeyHint="next" value={f.quantity} onChange={(v) => setF((x) => ({ ...x, quantity: v }))} placeholder="QTY" aria-label="QTY"
        wrapClassName="col-span-2 md:col-span-1 order-1" className={cls} testid={`return-group-qty-${supplier}`} />
      <input value={f.pack} inputMode="numeric" data-step="4" enterKeyHint="next" onChange={(e) => setF((x) => ({ ...x, pack: e.target.value }))} placeholder="Packing" aria-label="Packing"
        className={`${packCls} col-span-3 md:col-span-2 order-4`} data-testid={`return-group-pack-${supplier}`} />
      <div className="col-span-4 md:col-span-3 order-2">
        <MedicineAutocomplete key={k} chosen={f.medicine_id ? f.medicine_name : null} step="2" enterKeyHint="next" returns value={f.medicine_name} compact placeholder="Item name…" testid={`return-group-item-${supplier}`}
          onChange={(v) => setF((x) => ({ ...x, medicine_name: v, medicine_id: null }))}
          onSelect={(m) => setF((x) => fillPicked(x, m))}
          onDetails={(name, d, m) => setF((x) => fillDetails(x, name, d, m))} />
      </div>
      <CompanyInput data-step="3" enterKeyHint="next" value={f.company} onChange={(v) => setF((x) => ({ ...x, company: v }))}
        wrapClassName="col-span-6 md:col-span-2 order-3" className={cls} testid={`return-group-company-${supplier}`} />
      <input value={f.mrp} inputMode="decimal" data-step="5" enterKeyHint="go" onChange={(e) => setF((x) => ({ ...x, mrp: e.target.value }))} placeholder="MRP" aria-label="MRP"
        className={`${cls} col-span-3 md:col-span-2 order-5`} data-testid={`return-group-mrp-${supplier}`} />
      <div className="col-span-6 md:col-span-2 order-6 flex gap-2">
        <button type="submit" disabled={saving} data-testid={`return-group-add-${supplier}`}
          className="flex-1 pill-btn inline-flex items-center justify-center gap-1.5 px-3 py-2 bg-[#0F766E] text-white text-xs disabled:opacity-60">
          <Plus size={14} /> {saving ? "Adding…" : "Add"}</button>
        <button type="button" onClick={onClose} title="Done" className="pill-btn px-3 py-2 border border-[#D9E6E3] bg-white text-xs">Done</button>
      </div>
    </form>
  );
}


const inputCls = "w-full px-4 py-2.5 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40";
/** The "add an item" form. Its own component: typing here doesn't redraw all the lists (smooth on phones). */
function ReturnAddForm({ isAdmin, suppliers, onAdded }) {
  const [form, setForm] = useState(emptyForm);
  const [formKey, setFormKey] = useState(0); // remount the item box after adding
  const formRef = useRef(null);
  const [saving, setSaving] = useState(false);
  const [newList, setNewList] = useState(false); // employee: the next item starts a new list
  const pickMedicine = (m) => {
    setForm((f) => {
      // Remembered from earlier returns: MRP and packing (only where nothing is typed yet)
      const next = fillPicked(f, m);
      // Admin: fill in the medicine's usual supplier if none typed yet
      if (!f.supplier_name.trim() && m.default_supplier_id) {
        const s = suppliers.find((x) => x.id === m.default_supplier_id);
        if (s) next.supplier_name = s.name;
      }
      return next;
    });
  };
  const voice = useVoiceBoxes({ formRef, form, setForm, steps: FORM_STEPS, onPick: pickMedicine });
  const add = async (e) => {
    e?.preventDefault();
    if (!form.medicine_name.trim()) { toast.error("Type the item name"); return; }
    if (saving || !(await confirmQtyMrp(form.quantity, form.mrp))) return;
    setSaving(true);
    try {
      const data = await sendOrKeep("post", "/returns", { ...withPack(form), ...(!isAdmin && newList ? { new_list: true } : {}) }, undefined, { first: true });
      forgetReturnSuggestions();
      setNewList(false);
      if (data) onAdded(data, newList);
      if (data) toast.success(isAdmin ? `Added to ${data.supplier_name || "the list"}` : `${medText(data.medicine_name, data.medicine_id)} added to List ${data.list_no}`);
      // Keep the supplier: usually several items go back to the same party
      setForm({ ...emptyForm, supplier_name: data?.supplier_name || form.supplier_name });
      setFormKey((k) => k + 1);
      focusStep(formRef, 2); // next item: back to QTY (the supplier stays)
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setSaving(false); }
  };
  return (
    <form ref={formRef} {...voice} onSubmit={add} onKeyDown={tallyKeys({ onSubmit: (f) => f.requestSubmit() })} className="mt-4 bg-white rounded-2xl border border-[#D9E6E3] p-3 sm:p-4" data-testid="return-form" data-main-input>
      {!isAdmin && (
        <label className="mb-3 inline-flex items-center gap-2 text-sm text-[#1A2E2C] cursor-pointer select-none" data-testid="return-new-list">
          <input type="checkbox" checked={newList} onChange={(e) => setNewList(e.target.checked)} className="w-[18px] h-[18px] accent-[#0F766E]" />
          Start a new list with this item
        </label>
      )}
      <div className="grid gap-3 md:grid-cols-12">
        {isAdmin && (
          <div className="md:col-span-4">
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Supplier</label>
            <SupplierNameInput value={form.supplier_name} onChange={(v) => setForm((f) => ({ ...f, supplier_name: v }))}
              suppliers={suppliers} placeholder="Party name (empty = usual supplier)" testid="return-supplier" step="1" />
          </div>
        )}
        <div className={`grid grid-cols-3 sm:grid-cols-5 gap-3 ${isAdmin ? "md:col-span-8" : "md:col-span-12"}`}>
          <div>
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">QTY</label>
            <QtyInput kind="return" testid="return-qty" data-step="2" enterKeyHint="next" value={form.quantity} onChange={(v) => setForm((f) => ({ ...f, quantity: v }))}
              placeholder="e.g. 2" className={inputCls} />
          </div>
          <div className="col-span-2">
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Item name</label>
            <MedicineAutocomplete key={formKey} chosen={form.medicine_id ? form.medicine_name : null} step="3" enterKeyHint="next" returns value={form.medicine_name}
              onChange={(v) => setForm((f) => ({ ...f, medicine_name: v, medicine_id: null }))}
              onDetails={(name, d, m) => setForm((f) => fillDetails(f, name, d, m))}
              onSelect={pickMedicine} testid="return-item" placeholder="Type the medicine…" compact />
          </div>
          <div className="col-span-3 sm:col-span-2">
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Company</label>
            <CompanyInput testid="return-company" data-step="4" enterKeyHint="next" value={form.company} onChange={(v) => setForm((f) => ({ ...f, company: v }))}
              placeholder="e.g. Cipla" className={inputCls} />
          </div>
        </div>
        <div className="md:col-span-4">
          <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Packing</label>
          <input data-testid="return-pack" data-step="5" enterKeyHint="next" value={form.pack} inputMode="numeric" onChange={(e) => setForm((f) => ({ ...f, pack: e.target.value }))}
            placeholder="e.g. 15" className={inputCls} />
        </div>
        <div className="md:col-span-4">
          <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">MRP</label>
          <input data-testid="return-mrp" data-step="6" enterKeyHint="go" value={form.mrp} inputMode="decimal" onChange={(e) => setForm((f) => ({ ...f, mrp: e.target.value }))}
            placeholder="e.g. 120.00" className={inputCls} />
        </div>
        <div className="md:col-span-4 flex items-end">
          <button type="submit" disabled={saving} data-testid="return-add"
            className="w-full pill-btn inline-flex items-center justify-center gap-2 px-5 py-3 bg-[#0F766E] text-white text-sm disabled:opacity-60">
            <Plus size={16} /> {saving ? "Adding…" : "Add to return list"}
          </button>
        </div>
      </div>
    </form>
  );
}

// Edit one return item: its own small form, so typing here doesn't redraw every list
function ReturnEditDialog({ initial, isAdmin, suppliers, onSave, onCancel }) {
  const [editing, setEditing] = useState(initial);
  return (
    <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/50 px-0 sm:px-4" data-testid="return-edit-dialog">
      <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8 max-h-[95vh] overflow-y-auto"
        onKeyDown={(e) => { if (e.key === "Enter" && !e.defaultPrevented && e.target.tagName === "INPUT") { e.preventDefault(); onSave(editing); } }}>
        <div className="flex items-center justify-between">
          <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Edit return item</div>
          <button onClick={onCancel} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
        </div>
        {isAdmin && (<>
          <label className="block mt-4 text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Supplier</label>
          <SupplierNameInput value={editing.supplier_name} onChange={(v) => setEditing((x) => ({ ...x, supplier_name: v }))}
            suppliers={suppliers} placeholder="Party name" testid="return-edit-supplier" />
        </>)}
        <div className="grid grid-cols-3 gap-3 mt-4">
          <div>
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">QTY</label>
            <QtyInput kind="return" value={editing.quantity} onChange={(v) => setEditing((x) => ({ ...x, quantity: v }))} className={inputCls} testid="return-edit-qty" />
          </div>
          <div className="col-span-2">
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Item name</label>
            <MedicineAutocomplete returns value={editing.medicine_name} onChange={(v) => setEditing((x) => ({ ...x, medicine_name: v }))}
              onDetails={(name, d) => setEditing((x) => fillDetails(x, name, d))} // only empty boxes: the item keeps its own MRP
              onSelect={(m) => setEditing((x) => ({ ...x, medicine_name: m.name, company: x.company || m.company || "" }))} testid="return-edit-item" compact />
          </div>
        </div>
        <label className="block mt-4 text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Company</label>
        <CompanyInput value={editing.company || ""} onChange={(v) => setEditing((x) => ({ ...x, company: v }))} placeholder="e.g. Cipla"
          className={inputCls} testid="return-edit-company" />
        <div className="grid grid-cols-2 gap-3 mt-4">
          <div>
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Packing</label>
            <input value={editing.pack || ""} inputMode="numeric" onChange={(e) => { const v = e.target.value; setEditing((x) => ({ ...x, pack: v })); }} className={inputCls} data-testid="return-edit-pack" />
          </div>
          <div>
            <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">MRP</label>
            <input value={editing.mrp} inputMode="decimal" onChange={(e) => { const v = e.target.value; setEditing((x) => ({ ...x, mrp: v })); }} className={inputCls} data-testid="return-edit-mrp" />
          </div>
        </div>
        <div className="mt-6 flex justify-end gap-3">
          <button onClick={onCancel} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
          <button onClick={() => onSave(editing)} data-testid="return-edit-save" data-save-shortcut className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#0F766E] text-white"><Check size={16} /> Save</button>
        </div>
      </div>
    </div>
  );
}

export default function ReturnsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [tab, setTab] = useState("pending");
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [suppliers, setSuppliers] = useState([]); // admin: with phone numbers
  const [editing, setEditing] = useState(null);
  const [addingTo, setAddingTo] = useState(null); // supplier whose card shows the add row
  const [moving, setMoving] = useState(null); // admin: { from, ids, name } — change a whole list's supplier
  const [view, setView] = useState(() => localStorage.getItem("stockbook-returns-view") || "lists");
  const [poolCount, setPoolCount] = useState(0); // items in "Unsorted items"
  const changeView = (v) => { setView(v); localStorage.setItem("stockbook-returns-view", v); };
  const [showDates, setShowDates] = useState(datesShown); // print / PDF / Word / copy: with each day's date or not
  const changeShowDates = (v) => { setShowDates(v); saveDatesShown(v); };
  const countPool = useCallback(() => { api.get("/returns/pool").then((r) => setPoolCount(r.data.length)).catch(() => {}); }, []);
  useEffect(() => { countPool(); }, [countPool]);
  // Items added on other phones show within seconds
  useLiveRefresh(() => { if (view === "lists") { load(true); countPool(); } });

  const load = useCallback(async (quiet = false) => {
    if (quiet !== true) setLoading(true);
    try {
      const { data } = await api.get("/returns", { params: { status: tab } });
      setItems(data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { if (quiet !== true) setLoading(false); }
  }, [tab]);
  useEffect(() => { load(); setAddingTo(null); }, [load]);
  useEffect(() => {
    if (isAdmin) api.get("/suppliers").then((r) => setSuppliers(r.data)).catch(() => {});
  }, [isAdmin]);

  const groups = useMemo(() => groupReturns(items, { isAdmin, tab }), [items, isAdmin, tab]);
  // Cards and lists are closed until tapped: only the names to scroll through
  const [open, setOpen] = useState(() => new Set());
  const toggle = (key) => setOpen((p) => { const n = new Set(p); if (!n.delete(key)) n.add(key); return n; });
  const [reveal, setReveal] = useState(null); // item whose card and list open once it is on the page
  useEffect(() => {
    if (!reveal) return;
    const card = groups.find((g) => g.items.some((r) => r.id === reveal));
    if (!card) return;
    const list = card.lists.find((l) => l.items.some((r) => r.id === reveal));
    setOpen((p) => new Set(p).add(card.key).add(list.key));
    setReveal(null);
  }, [reveal, groups]);

  // "Find an item" (like Ctrl+F): which list is it in? Looks everywhere: the lists, Returned (admin) and Unsorted items
  const [findQ, setFindQ] = useState("");
  useFindParam(setFindQ); // opened from the one search box
  const [findAll, setFindAll] = useState({ pending: null, returned: [], pool: [] });
  const findFetched = useRef(0);
  const fetchFindAll = useCallback(async (force = false) => {
    if (!force && Date.now() - findFetched.current < 15000) return;
    findFetched.current = Date.now();
    const [pending, returned, pool] = await Promise.all([
      api.get("/returns", { params: { status: "pending" } }).then((r) => r.data).catch(() => null),
      isAdmin ? api.get("/returns", { params: { status: "returned", days: 365 } }).then((r) => r.data).catch(() => []) : Promise.resolve([]),
      api.get("/returns/pool").then((r) => r.data).catch(() => []),
    ]);
    setFindAll({ pending, returned, pool });
  }, [isAdmin]);
  useEffect(() => { if (findQ.trim()) fetchFindAll(); }, [findQ, fetchFindAll]);
  const titleOf = useCallback((r) => (isAdmin ? r.supplier_name || NO_SUPPLIER : `List ${r.list_no || "?"}`), [isAdmin]);
  const found = useMemo(() => {
    if (!findQ.trim()) return [];
    const hit = (r) => smartMatch(r.medicine_name || "", findQ) || smartMatch(r.company || "", findQ);
    const pending = findAll.pending || (tab === "pending" ? items : []);
    return [
      ...pending.filter(hit).map((r) => ({ r, where: "pending", title: titleOf(r), listNo: r.list_no || null })),
      ...findAll.pool.filter(hit).map((r) => ({ r, where: "pool", title: isAdmin ? r.supplier_name || "" : "", listNo: null })),
      ...findAll.returned.filter(hit).map((r) => ({ r, where: "returned", title: r.supplier_name || NO_SUPPLIER, listNo: null })),
    ];
  }, [findQ, findAll, items, tab, isAdmin, titleOf]);
  const [jumpTo, setJumpTo] = useState(null); // row to scroll to once its view / tab has loaded
  const showRow = ({ r, where }) => {
    setFindQ("");
    if (where === "pool") changeView("unsorted");
    else { changeView("lists"); setTab(where); }
    if (where !== "pool") setReveal(r.id);
    setJumpTo({ id: r.id, where, tries: 0 });
  };
  useEffect(() => {
    if (!jumpTo) return undefined;
    const t = setTimeout(() => {
      const el = document.querySelector(jumpTo.where === "pool" ? `[data-testid="pool-item-${jumpTo.id}"]` : `[data-testid="return-row-${jumpTo.id}"]`);
      if (!el) { setJumpTo(jumpTo.tries < 25 ? { ...jumpTo, tries: jumpTo.tries + 1 } : null); return; }
      setJumpTo(null);
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("!bg-[#FFF6D6]");
      setTimeout(() => el.classList.remove("!bg-[#FFF6D6]"), 2500);
    }, jumpTo.tries ? 120 : 80);
    return () => clearTimeout(t);
  }, [jumpTo, items, loading]);

  const setStatus = async (ids, status, message, undoStatus) => {
    try {
      await api.post("/returns/status", { ids, status });
      setItems((p) => p.filter((r) => !ids.includes(r.id)));
      load(true); // list numbers move up when a list is finished
      toast.success(message, {
        duration: 8000,
        action: { label: "Undo", onClick: async () => { await api.post("/returns/status", { ids, status: undoStatus }); load(); } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const remove = async (r) => {
    try {
      const { data } = await api.delete(`/returns/${r.id}`, { seen: seenOf(r, "status", ...RETURN_SEEN) });
      setItems((p) => p.filter((x) => x.id !== r.id));
      load(true);
      toast.success(`${medText(r.medicine_name, r.medicine_id)} removed`, {
        duration: 8000,
        action: { label: "Undo", onClick: async () => { await api.post("/returns/status", { ids: [r.id], status: data.previous || "pending" }); load(); } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const saveEdit = async (editing) => {
    if (!(await confirmQtyMrp(editing.quantity, editing.mrp))) return;
    try {
      const change = {
        ...(isAdmin ? { supplier_name: editing.supplier_name } : {}),
        medicine_name: editing.medicine_name, company: editing.company || "", quantity: joinQty(editing.quantity, editing.pack), mrp: editing.mrp,
      };
      const data = await sendOrKeep("put", `/returns/${editing.id}`, change, undefined, { seen: editing.seen, about: editing.medicine_name, first: true });
      setItems((p) => p.map((r) => (r.id === editing.id ? data || { ...r, ...change } : r)));
      if (!data) { setEditing(null); return; } // no internet: kept on this phone
      forgetReturnSuggestions();
      setEditing(null);
      load(true);
      toast.success("Changed");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const copyList = async (supplier, list) => {
    const text = returnText(supplier, list, showDates);
    try {
      if (window.StockbookAndroid) { window.StockbookAndroid.copyText(text); toast.success("Copied"); return; }
      await navigator.clipboard.writeText(text);
      toast.success("Copied — paste into WhatsApp");
    } catch { toast.error("Copy failed"); }
  };
  const sendList = (supplier, list) => {
    const phone = suppliers.find((s) => s.name === supplier)?.phone || "";
    openExternal(whatsappUrl(phone, returnText(supplier, list, showDates)));
  };

  // Admin: the whole list as a Word file (table: Quantity | Item Name | MRP)
  // Export one list as a table (Quantity | Item Name | MRP, no total): a tiny PDF or a Word file.
  // In the Android app the file is saved straight to the phone.
  const exportList = async (supplier, list, fmt) => {
    const name = `return-list-${supplier.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "") || "list"}.${fmt}`;
    const mime = fmt === "pdf" ? "application/pdf" : "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
    try {
      const res = await api.post(`/returns/export/${fmt}`, { ids: list.map((r) => r.id), show_dates: showDates }, { responseType: "blob" });
      await saveDownload(res.data, name, mime);
    } catch { toast.error(`${fmt === "pdf" ? "PDF" : "Word"} export failed`); }
  };
  const printList = async (supplier, list) => {
    const name = `return-list-${supplier.replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "") || "list"}.pdf`;
    try {
      const res = await api.post("/returns/export/pdf", { ids: list.map((r) => r.id), show_dates: showDates, for_print: true }, { responseType: "blob" });
      await printPdf(res.data, name);
    } catch { toast.error("Couldn't make the list for printing"); }
  };

  // Admin: give a whole list to another supplier (any supplier, or a new name)
  const moveList = async () => {
    const { from, ids, name } = moving;
    try {
      const { data } = await api.post("/returns/move", { ids, supplier_name: name });
      setMoving(null);
      await load(true);
      toast.success(`List given to ${data.supplier_name || NO_SUPPLIER}`
        + (data.learned ? ` — ${data.learned} medicine${data.learned === 1 ? "" : "s"} saved in the Medicine Database` : ""), {
        duration: 10000,
        action: { label: "Undo", onClick: async () => {
          try { await api.post(`/activity/${data.activity_id}/undo`, null, { params: { force: true } }); } catch { /* shown below */ }
          load(true);
        } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); if (from) load(true); }
  };

  // Admin: one list of all the lists of a supplier (Undo separates them again)
  const [linksOf, setLinksOf] = useState(null); // admin: the list whose QR codes are shown
  const [qrLists, setQrLists] = useState(() => new Set()); // lists whose print / PDF / Word gets a QR code
  const [qrBusy, setQrBusy] = useState(false);
  useEffect(() => { if (isAdmin) api.get("/returns/qr-lists").then((r) => setQrLists(new Set(r.data))).catch(() => {}); }, [isAdmin, items]);
  const switchQr = async (listId, on) => {
    setQrBusy(true);
    try {
      await api.put(`/returns/qr-lists/${encodeURIComponent(listId)}`, { on });
      setQrLists((p) => { const n = new Set(p); if (on) n.add(listId); else n.delete(listId); return n; });
      toast.success(on ? "QR code on: print or export this list to get it" : "QR code off for this list");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setQrBusy(false); }
  };
  const closeLinks = useCallback(() => setLinksOf(null), []);
  const [merging, setMerging] = useState(false);
  const mergeLists = async (card) => {
    if (merging) return;
    setMerging(true);
    try {
      const { data } = await api.post("/returns/merge", { ids: card.items.map((r) => r.id) });
      setOpen((p) => new Set(p).add(card.key).add(data.list_id));
      await load(true);
      toast.success(`${card.title}: ${data.merged} lists merged into one`, {
        duration: 15000,
        action: { label: "Undo", onClick: async () => {
          try { await api.post(`/activity/${data.activity_id}/undo`, null, { params: { force: true } }); }
          catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
          load(true);
        } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); load(true); }
    finally { setMerging(false); }
  };

  // Admin: delete a whole list (Undo puts it back)
  const deleteList = async (supplier, list) => {
    const ids = list.map((r) => r.id);
    try {
      const { data } = await api.post("/returns/bulk-delete", { ids });
      setItems((p) => p.filter((r) => !ids.includes(r.id)));
      load(true);
      toast.success(`${supplier}: list deleted`, {
        duration: 15000,
        action: { label: "Undo", onClick: async () => { await api.post("/returns/status", { ids, status: data.previous || "pending" }); load(); } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const canChange = () => true; // shared team list: anyone can edit / remove (Undo + Activity)

  // One list: its buttons (admin), the items under the day they were noted, "Add items" and the total
  const listBody = (supplier, { key: lkey, items: list, listNo }, id, several = false) => (
    <>
      {isAdmin && (
        <div className="flex flex-wrap items-center justify-end gap-1 px-4 py-1.5 border-b border-[#D9E6E3] bg-[#F5FAF9]">
          {several && tab === "pending" && (
            <button onClick={() => setMoving({ from: supplier, ids: list.map((r) => r.id), name: supplier })} title="Change the supplier of this list" data-testid={`return-move-${id}`}
              className="p-2 rounded-full text-[#5B6F6B] hover:bg-white hover:text-[#1A2E2C]"><Pencil size={15} /></button>
          )}
          <button onClick={() => copyList(supplier, list)} title="Copy this list" data-testid={`return-copy-${id}`}
            className="p-2 rounded-full text-[#5B6F6B] hover:bg-white hover:text-[#1A2E2C]"><Copy size={15} /></button>
          <button onClick={() => sendList(supplier, list)} title="Send this list on WhatsApp" data-testid={`return-whatsapp-${id}`}
            className="p-2 rounded-full text-[#1F8F4E] hover:bg-white"><MessageCircle size={15} /></button>
          <button onClick={() => printList(supplier, list)} title="Print this list" data-testid={`return-print-${id}`}
            className="p-2 rounded-full text-[#5B6F6B] hover:bg-white hover:text-[#1A2E2C]"><Printer size={15} /></button>
          <button onClick={() => exportList(supplier, list, "pdf")} title="Export this list as PDF (small file)" data-testid={`return-pdf-${id}`}
            className="px-2 py-1 rounded-full text-[0.6875rem] font-bold text-[#B23A2E] hover:bg-white inline-flex items-center gap-0.5"><FileText size={13} />PDF</button>
          <button onClick={() => exportList(supplier, list, "docx")} title="Export this list to Word" data-testid={`return-word-${id}`}
            className="px-2 py-1 rounded-full text-[0.6875rem] font-bold text-[#2B579A] hover:bg-white inline-flex items-center gap-0.5"><FileText size={13} />Word</button>
          <button onClick={() => setLinksOf({ supplier, ids: list.map((r) => r.id) })} title="QR codes: open, extend or stop the QR codes of this list" data-testid={`return-links-${id}`}
            className="px-2 py-1 rounded-full text-[0.6875rem] font-bold text-[#0F766E] hover:bg-white inline-flex items-center gap-0.5"><QrCode size={13} />QR</button>
          <button onClick={() => deleteList(supplier, list)} title="Delete this whole list" data-testid={`return-delete-list-${id}`}
            className="p-2 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"><Trash2 size={15} /></button>
          {tab === "pending" ? (
            <button onClick={() => setStatus(list.map((r) => r.id), "returned", `${supplier}: marked as returned`, "pending")}
              data-testid={`return-done-${id}`} title="All given back to this party"
              className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-[#0F766E] text-white"><Check size={13} /> Returned</button>
          ) : (
            <button onClick={() => setStatus(list.map((r) => r.id), "pending", `${supplier}: back on the list`, "returned")}
              className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#D9E6E3] bg-white"><Undo2 size={13} /> Put back</button>
          )}
        </div>
      )}
      {isAdmin && list[0].list_id && (
        <div className="flex items-center gap-2.5 px-4 py-2 border-b border-[#D9E6E3]" data-testid={`return-qr-${id}`}>
          <button type="button" role="switch" aria-checked={qrLists.has(list[0].list_id)} disabled={qrBusy} aria-label="QR code on this list"
            onClick={() => switchQr(list[0].list_id, !qrLists.has(list[0].list_id))} data-testid={`return-qr-switch-${id}`}
            className={`relative shrink-0 w-11 h-6 rounded-full disabled:opacity-60 ${qrLists.has(list[0].list_id) ? "bg-[#0F766E]" : "bg-[#B7CBC7]"}`}>
            <span className={`absolute top-0.5 left-0.5 w-5 h-5 rounded-full bg-white shadow ${qrLists.has(list[0].list_id) ? "translate-x-5" : ""}`} />
          </button>
          <span className="shrink-0 text-sm text-[#1A2E2C]">QR code: <b>{qrLists.has(list[0].list_id) ? "On" : "Off"}</b></span>
          <span className="text-xs text-[#5B6F6B]">{qrLists.has(list[0].list_id) ? "Print, PDF and Word get a QR code" : "Print, PDF and Word stay plain"}</span>
        </div>
      )}
      <table className="w-full text-sm">
        <thead className="text-left text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B]">
          <tr className="border-b border-[#D9E6E3]">
            <th className="px-4 py-1.5 w-[22%]">Quantity</th>
            <th className="px-2 py-1.5">Item name</th>
            <th className="px-2 py-1.5 text-right w-[20%]">MRP</th>
            <th className="w-0" />
          </tr>
        </thead>
        <tbody>
          {byDay(list).flatMap(([day, rows]) => [
            <tr key={`day-${day}`} className="border-b border-[#D9E6E3]/60" data-testid={`return-day-${day}`}>
              <td colSpan={4} className="px-4 pt-3 pb-1.5 text-xs font-semibold tracking-wide text-[#0F766E]">{dayLabel(day)}</td>
            </tr>,
            ...rows.map((r) => (
            <tr key={r.id} className="border-b border-[#D9E6E3]/60 last:border-0 align-top" data-testid={`return-row-${r.id}`}
              onDoubleClick={tab === "pending" && canChange(r) ? editOnDoubleClick(() => { const [qty, pack] = splitQty(r.quantity); setEditing({ ...r, seen: seenOf(r, ...RETURN_SEEN), quantity: qty, pack }); }) : undefined}>
              <td className="px-4 py-2 text-[#1A2E2C] whitespace-nowrap">{r.quantity || "—"}</td>
              <td className="px-2 py-2">
                <div className="font-medium text-[#1A2E2C] [overflow-wrap:anywhere]"><MedName name={r.medicine_name} id={r.medicine_id} /></div>
                {r.company && <div className="text-xs text-[#5B6F6B] [overflow-wrap:anywhere]">{r.company}</div>}
                <div className="text-[0.6875rem] text-[#8BA09B]">
                  by {r.added_by_name}{tab === "returned" && r.returned_at ? ` · returned ${new Date(r.returned_at).toLocaleDateString()}` : ""}
                </div>
              </td>
              <td className="px-2 py-2 text-right text-[#1A2E2C] whitespace-nowrap">
                {r.mrp || "—"}
                {lineProblem(r) ? <div className="text-[0.6875rem] text-[#B04A3A]" data-testid="return-problem">{lineProblem(r)}</div>
                  : typedCount(r.quantity) !== "1" && (
                    <div className="text-[0.6875rem] text-[#8BA09B]">× {typedCount(r.quantity)} = {money(lineTotal([r]).amount)}</div>
                  )}
              </td>
              <td className="pr-2 sm:pr-3 py-1.5 whitespace-nowrap text-right">
                {tab === "pending" && canChange(r) && (
                  <>
                    <button onClick={() => { const [qty, pack] = splitQty(r.quantity); setEditing({ ...r, seen: seenOf(r, ...RETURN_SEEN), quantity: qty, pack }); }} title="Edit" data-testid={`return-edit-${r.id}`}
                      className="p-1.5 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><Pencil size={14} /></button>
                    <button onClick={() => remove(r)} title="Remove" data-testid={`return-delete-${r.id}`}
                      className="p-1.5 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"><Trash2 size={14} /></button>
                  </>
                )}
              </td>
            </tr>
          ))])}
        </tbody>
      </table>
      {tab === "pending" && addingTo === lkey && (
        <GroupAddRow supplier={supplier} listNo={listNo} listId={list[0]?.list_id} onClose={() => setAddingTo(null)}
          onAdded={(data) => {
            setReveal(data.id);
            setItems((p) => [...p, data]);
            toast.success(`${medText(data.medicine_name, data.medicine_id)} added to ${isAdmin ? data.supplier_name || "the list" : `List ${data.list_no}`}`);
          }} />
      )}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2 rounded-b-2xl border-t border-[#D9E6E3] bg-[#EAF3F1]/50">
        {tab === "pending" && addingTo !== lkey ? (
          <button onClick={() => setAddingTo(lkey)} data-testid={`return-group-open-${id}`}
            className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-xs border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1]">
            <Plus size={13} /> Add items</button>
        ) : <span />}
        <div className="text-sm text-[#1A2E2C]" data-testid={`return-total-${id}`}>
          <span className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B] mr-2">Total amount</span>
          <ListTotal items={list} className="font-semibold" />
        </div>
      </div>
    </>
  );

  return (
    <AppShell>
      <div className={`px-3 sm:px-4 md:px-10 pt-5 md:pt-7 pb-72 ${view === "unsorted" && isAdmin ? "max-w-6xl" : "max-w-4xl"}`}>
        <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Returns</div>
        <h1 className="font-serif text-3xl md:text-4xl mt-1 text-[#1A2E2C]">Item Return List</h1>
        <p className="mt-2 text-[#5B6F6B] text-sm hidden sm:block">
          {isAdmin ? "Items to give back to a party, listed under each supplier. Each item is saved in the Medicine Database with its MRP and packing."
            : "Note items that have to go back: item name, quantity, packing and MRP. Your items stay on your list; the admin picks the party."}
        </p>

        {/* Find an item: at the top, so it's seen without scrolling past the form */}
        {(
          <FindBox value={findQ} onChange={setFindQ} testid="returns-find" onFocus={() => fetchFindAll()} className="mt-4 sm:max-w-md"
            iconSize={17} iconClassName="left-4"
            placeholder={isAdmin ? "Find an item (lists, unsorted, returned)…" : "Find an item in the lists…"}
            inputClassName="w-full pl-11 pr-10 py-3 rounded-full bg-white border border-[#B7CBC7] text-base focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
        )}
        {findQ.trim() && (
          <div className="mt-3 bg-white rounded-2xl border border-[#D9E6E3] overflow-hidden" data-testid="returns-find-results">
            <div className="px-4 py-2 text-xs uppercase tracking-wider text-[#5B6F6B] bg-[#F5FAF9] border-b border-[#D9E6E3]">
              {found.length ? `Found (${found.length})` : "Not in any list"}
            </div>
            {found.length === 0 && <p className="px-4 py-4 text-sm text-[#5B6F6B]">No item matches “{findQ.trim()}”.</p>}
            <ul className="divide-y divide-[#D9E6E3]">
              {found.slice(0, 60).map((f) => { const { r, title, listNo, where } = f; return (
                <li key={`${where}-${r.id}`}>
                  <button type="button" onClick={() => showRow(f)} data-testid={`returns-found-${r.id}`}
                    className="w-full text-left flex items-start gap-3 px-4 py-2.5 hover:bg-[#F5FAF9]">
                    <div className="min-w-0 flex-1">
                      <div className="font-medium text-[#1A2E2C] [overflow-wrap:anywhere]"><MedName name={r.medicine_name} id={r.medicine_id} /></div>
                      <div className="text-xs text-[#5B6F6B] mt-0.5">
                        {r.quantity || "—"}{r.mrp ? ` · MRP ${r.mrp}` : ""}{r.created_at ? ` · ${new Date(r.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : ""}{r.added_by_name ? ` · by ${r.added_by_name}` : ""}
                      </div>
                    </div>
                    <div className="shrink-0 max-w-[45%] text-right text-xs leading-snug">
                      {where === "pending" && listNo && <div className="font-semibold text-[#0F766E]">List {listNo}</div>}
                      {where === "pool" && <div className="font-semibold text-[#9A6B1F]">Unsorted items</div>}
                      {where === "returned" && <div className="font-semibold text-[#5B6F6B]">Returned{r.returned_at ? ` · ${new Date(r.returned_at).toLocaleDateString(undefined, { day: "numeric", month: "short" })}` : ""}</div>}
                      {where === "pending" && (isAdmin || !listNo) && <div className="text-[#1A2E2C] [overflow-wrap:anywhere]">{title === NO_SUPPLIER ? "No supplier yet" : title}</div>}
                      {where !== "pending" && isAdmin && title && <div className="text-[#1A2E2C] [overflow-wrap:anywhere]">{title === NO_SUPPLIER ? "No supplier" : title}</div>}
                    </div>
                  </button>
                </li>
              ); })}
            </ul>
          </div>
        )}

        {/* Supplier lists | Unsorted items (supplier not known yet) */}
        <div className="flex flex-wrap gap-2 mt-4" role="tablist" data-testid="returns-view">
          {[["lists", "Supplier lists"], ["unsorted", `Unsorted items${poolCount ? ` (${poolCount})` : ""}`]].map(([k, label]) => (
            <button key={k} role="tab" aria-selected={view === k} data-testid={`returns-view-${k}`} onClick={() => changeView(k)}
              className={`pill-btn px-4 py-2 text-sm border ${view === k ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#EAF3F1]"}`}>
              {label}
            </button>
          ))}
        </div>

        {view === "unsorted" ? (
          <div className="mt-4">
            <UnsortedReturns isAdmin={isAdmin} suppliers={suppliers} onCount={setPoolCount} onSaved={() => load(true)} />
          </div>
        ) : (<>

        <WaitingHere match={/^\/returns/} />
        <ReturnAddForm isAdmin={isAdmin} suppliers={suppliers} onAdded={(data, startedNewList) => {
          setReveal(data.id);
          if (tab === "pending") { if (!isAdmin && startedNewList) load(true); else setItems((p) => [...p, data]); }
        }} />

        {/* Tabs */}
        <div className="flex flex-wrap gap-2 mt-5 mb-3" role="tablist">
          {(isAdmin ? [["pending", "To return"], ["returned", "Returned"]] : [["pending", "To return"]]).map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} data-testid={`returns-tab-${k}`} onClick={() => setTab(k)}
              className={`pill-btn px-4 py-2 text-sm border ${tab === k ? "bg-[#1A2E2C] text-white border-[#1A2E2C]" : "bg-white border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#EAF3F1]"}`}>
              {label}{tab === k && !loading ? ` (${items.length})` : ""}
            </button>
          ))}
          {isAdmin && (
            <button type="button" onClick={() => setLinksOf({ all: true })} data-testid="returns-all-qr"
              className="ml-auto pill-btn inline-flex items-center gap-1.5 px-3 py-2 text-sm border border-[#D9E6E3] bg-white text-[#0F766E] hover:bg-[#EAF3F1]"><QrCode size={15} /> All QR codes</button>
          )}
        </div>

        {isAdmin && groups.length > 0 && (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 mb-3" data-testid="returns-dates">
            <span className="text-sm text-[#1A2E2C]" id="returns-dates-label">Item dates</span>
            <div className="inline-flex rounded-full border border-[#D9E6E3] bg-white p-0.5" role="group" aria-labelledby="returns-dates-label">
              {[[false, "Hide"], [true, "Show"]].map(([v, label]) => (
                <button key={label} type="button" aria-pressed={showDates === v} onClick={() => changeShowDates(v)} data-testid={`returns-dates-${label.toLowerCase()}`}
                  className={`px-3.5 py-1.5 rounded-full text-xs font-medium ${showDates === v ? "bg-[#0F766E] text-white" : "text-[#1A2E2C] hover:bg-[#EAF3F1]"}`}>{label}</button>
              ))}
            </div>
            <span className="text-xs text-[#5B6F6B]">
              {showDates ? "Print, PDF, Word, Copy and WhatsApp show the day each item was noted" : "Print, PDF, Word, Copy and WhatsApp show only today's date"}
            </span>
          </div>
        )}

        {loading ? (
          <div className="text-[#5B6F6B] font-serif text-2xl py-16 text-center">Loading…</div>
        ) : groups.length === 0 ? (
          tab === "pending"
            ? <EmptyState icon={PackageOpen} title="Nothing to return" testid="returns-empty"
                text="Expired, damaged or extra stock? Type the item in the box above and it goes on the right supplier's return list."
                action="Add an item to return" onAction={() => focusMainInput()} />
            : <EmptyState icon={PackageOpen} title="Nothing returned yet" text="Items you send back in the last 60 days show here." testid="returns-empty" />
        ) : (
          <div className="space-y-3">
            {groups.map((card) => {
              const { key: gkey, title: supplier, items: all, lists } = card;
              const isOpen = open.has(gkey);
              const several = lists.length > 1;
              return (
              <section key={gkey} className="bg-white rounded-2xl border border-[#D9E6E3]" data-testid={`return-group-${supplier}`}>
                <header className={`flex items-center gap-1 pr-2 bg-[#EAF3F1] ${isOpen ? "rounded-t-2xl border-b border-[#D9E6E3]" : "rounded-2xl"}`}>
                  <button type="button" onClick={() => toggle(gkey)} aria-expanded={isOpen} data-testid={`return-toggle-${supplier}`}
                    className="flex-1 min-w-0 flex items-center gap-3 pl-4 pr-2 py-3 text-left rounded-2xl">
                    <span className="min-w-0 flex-1">
                      {isAdmin && (several || card.listNo) && (
                        <span className="block text-[0.625rem] uppercase tracking-[0.25em] font-semibold text-[#0F766E]" data-testid={`return-listno-${supplier}`}>
                          {several ? `${lists.length} lists` : `List ${card.listNo}`}
                        </span>
                      )}
                      <span className={`block ${isAdmin ? "font-serif text-lg sm:text-xl" : "text-base sm:text-lg font-semibold tabular-nums"} text-[#1A2E2C] [overflow-wrap:anywhere]`}>{supplier}</span>
                    </span>
                    <span className="shrink-0 text-right text-xs text-[#5B6F6B] leading-snug">
                      <span className="block">{all.length} item{all.length === 1 ? "" : "s"}</span>
                      <ListTotal items={all} className="block font-semibold text-[#1A2E2C]" />
                    </span>
                    <ChevronDown size={20} className={`shrink-0 text-[#0F766E] ${isOpen ? "rotate-180" : ""}`} />
                  </button>
                  {isAdmin && tab === "pending" && supplier !== NO_SUPPLIER && !several && (
                    <button onClick={() => setMoving({ from: supplier, ids: all.map((r) => r.id), name: supplier })}
                      title="Change the supplier of this list" data-testid={`return-move-${supplier}`}
                      className="shrink-0 p-2 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-white"><Pencil size={14} /></button>
                  )}
                  {isAdmin && tab === "pending" && supplier === NO_SUPPLIER && (
                    <button onClick={() => setMoving({ from: supplier, ids: all.map((r) => r.id), name: "", assign: true })}
                      data-testid={`return-assign-${card.listNo}`}
                      className="shrink-0 pill-btn inline-flex items-center gap-1 px-3 py-1 text-xs bg-[#0F766E] text-white [font-family:Manrope,sans-serif]">
                      Choose supplier</button>
                  )}
                </header>
                {isOpen && several && tab === "pending" && isAdmin && (
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 px-4 py-2 border-b border-[#D9E6E3]">
                    <button type="button" onClick={() => mergeLists(card)} disabled={merging} data-testid={`return-merge-${supplier}`}
                      className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-[#0F766E] text-white disabled:opacity-60"><Combine size={13} /> Merge lists</button>
                    <span className="text-xs text-[#5B6F6B]">Makes one list. Each item keeps its date here.</span>
                  </div>
                )}
                {isOpen && !several && listBody(supplier, lists[0], supplier)}
                {isOpen && several && lists.map((l, i) => (
                  <div key={l.key} className="border-b border-[#D9E6E3] last:border-0" data-testid={`return-sublist-${supplier}-${i + 1}`}>
                    <button type="button" onClick={() => toggle(l.key)} aria-expanded={open.has(l.key)} data-testid={`return-subtoggle-${supplier}-${i + 1}`}
                      className="w-full flex items-center gap-3 px-4 py-2.5 text-left hover:bg-[#F5FAF9]">
                      <span className="min-w-0 flex-1">
                        <span className="block text-sm font-semibold text-[#1A2E2C]">{l.listNo ? `List ${l.listNo} · ` : ""}{dayLabel(l.day)}</span>
                        {l.returnedAt && <span className="block text-xs text-[#5B6F6B]">Returned {new Date(l.returnedAt).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}</span>}
                      </span>
                      <span className="shrink-0 text-xs text-[#5B6F6B]">{l.items.length} item{l.items.length === 1 ? "" : "s"} · <ListTotal items={l.items} /></span>
                      <ChevronDown size={18} className={`shrink-0 text-[#0F766E] ${open.has(l.key) ? "rotate-180" : ""}`} />
                    </button>
                    {open.has(l.key) && listBody(supplier, l, `${supplier}-${i + 1}`, true)}
                  </div>
                ))}
              </section>
              );
            })}
          </div>
        )}
        </>)}
      </div>

      {moving && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/50 px-0 sm:px-4" data-testid="return-move-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8 min-h-[22rem] sm:min-h-0"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.defaultPrevented && e.target.tagName === "INPUT") { e.preventDefault(); moveList(); } }}>
            <div className="flex items-center justify-between">
              <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">{moving.assign ? "Choose supplier" : "Change supplier"}</div>
              <button onClick={() => setMoving(null)} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
            </div>
            <p className="text-sm text-[#41524F] mt-2">
              {moving.assign ? <>Which party do these {moving.ids.length} item{moving.ids.length === 1 ? "" : "s"} go back to?</>
                : <>Move all {moving.ids.length} item{moving.ids.length === 1 ? "" : "s"} of <b>{moving.from}</b> to:</>}
            </p>
            <div className="mt-3">
              <SupplierNameInput value={moving.name} onChange={(v) => setMoving((m) => ({ ...m, name: v }))}
                suppliers={suppliers} placeholder="Type or pick a supplier" testid="return-move-supplier" />
            </div>
            <p className="text-xs text-[#5B6F6B] mt-2">
              Pick from the list, or type a new party name. Saved in the Medicine Database with MRP and packing: new items get
              this supplier as <b>default supplier</b>; items that already have one get it under <b>Also available from</b>.
            </p>
            <div className="mt-6 flex justify-end gap-3">
              <button onClick={() => setMoving(null)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button onClick={moveList} data-testid="return-move-save" data-save-shortcut className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#0F766E] text-white"><Check size={16} /> Save</button>
            </div>
          </div>
        </div>
      )}

      <ReturnLinksSheet list={linksOf} onClose={closeLinks} />
      {editing && <ReturnEditDialog initial={editing} isAdmin={isAdmin} suppliers={suppliers} onSave={saveEdit} onCancel={() => setEditing(null)} />}
    </AppShell>
  );
}

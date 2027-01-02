import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { DragDropContext, Droppable, Draggable } from "@hello-pangea/dnd";
import { toast } from "sonner";
import { quickUndoToast } from "../lib/undo";
import { rangeIds } from "../lib/range";
import { Plus, Pencil, Trash2, X, Save, ClipboardPaste, Wand2, Search, ArrowRight, PackageOpen, GripVertical } from "lucide-react";
import MedicineAutocomplete from "./MedicineAutocomplete";
import QtyInput from "./QtyInput";
import { tallyKeys, focusStep } from "../lib/tally";
import SupplierNameInput from "./SupplierNameInput";
import { confirmQtyMrp } from "./ConfirmDialog";
import { api, formatApiError } from "../lib/api";
import { seenOf } from "../lib/conflict";
import { smartMatch } from "../lib/search";
import { fillPicked, fillDetails } from "../lib/returnFill";
import { useVoiceBoxes } from "../lib/useVoiceBoxes";
import { joinQty, splitQty } from "../lib/returnsQty";
import { useLiveRefresh } from "../lib/live";
import CompanyInput from "./CompanyInput";
import { capFirst } from "../lib/text";
import { editOnDoubleClick } from "../lib/dblclick";
import MedName from "./MedName";
import { medText } from "../lib/medIndex";
import NameForm from "./NameForm";

const UNSORTED = "unsorted";
const emptyForm = { medicine_id: null, medicine_name: "", company: "", quantity: "", pack: "", mrp: "" };
const inputCls = "w-full px-3 py-2.5 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40";
const STEPS = { quantity: 1, medicine_name: 2, company: 3, pack: 4, mrp: 5 }; // each box's data-step, for the voice keyboard
const supplierOf = (i) => i.supplier_name || "";
const bucketId = (name) => `b:${name}`;

/**
 * Item Return List → "Unsorted items": anyone notes items without knowing the supplier (no limit).
 * The admin sorts them under suppliers (drag & drop, or tick + "Move to supplier"); nothing is saved
 * in the return lists or the Medicine Database until the admin presses Save.
 */
export default function UnsortedReturns({ isAdmin, suppliers, onCount, onSaved }) {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [form, setForm] = useState(emptyForm);
  const [formKey, setFormKey] = useState(0);
  const poolFormRef = useRef(null);
  const [adding, setAdding] = useState(false);
  const [pasteOpen, setPasteOpen] = useState(false);
  const [pasteText, setPasteText] = useState("");
  const [selected, setSelected] = useState(() => new Set());
  const [moveTo, setMoveTo] = useState("");
  // Ticking an item puts the cursor in the supplier box (type the name, Enter moves the ticked items).
  // On computers only: on a phone the keyboard would cover the list while ticking more items.
  const moveBox = useRef(null);
  const tickedBefore = useRef(0);
  useEffect(() => {
    const more = selected.size > tickedBefore.current;
    tickedBefore.current = selected.size;
    if (more && window.matchMedia?.("(pointer: fine)").matches) setTimeout(() => moveBox.current?.focus({ preventScroll: true }), 0);
  }, [selected]);
  const [boxes, setBoxes] = useState([]); // admin: empty supplier boxes added to drop items into
  const [newBox, setNewBox] = useState("");
  const [find, setFind] = useState("");
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/returns/pool");
      setItems(data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { load(); }, [load]);
  const dragging = useRef(false);
  useLiveRefresh(load, { paused: () => dragging.current }); // items added on other phones show within seconds
  useEffect(() => { onCount?.(items.length); }, [items.length, onCount]);

  const unsorted = useMemo(() => items.filter((i) => !supplierOf(i)), [items]);
  const shown = useMemo(() => (find.trim() ? unsorted.filter((i) => smartMatch(i.medicine_name, find)) : unsorted), [unsorted, find]);
  const sorted = items.length - unsorted.length;
  const buckets = useMemo(() => {
    const map = new Map();
    items.forEach((i) => {
      const k = supplierOf(i);
      if (!k) return;
      if (!map.has(k)) map.set(k, { name: k, isNew: !i.supplier_id, items: [] });
      map.get(k).items.push(i);
    });
    boxes.forEach((b) => { if (!map.has(b)) map.set(b, { name: b, isNew: !suppliers.some((s) => s.name === b), items: [] }); });
    return Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name));
  }, [items, boxes, suppliers]);
  const suggestedCount = useMemo(() => unsorted.filter((i) => i.suggested_name).length, [unsorted]);

  // ---------- Noting items ----------
  const pickMedicine = (m) => setForm((f) => fillPicked(f, m));
  const voice = useVoiceBoxes({ formRef: poolFormRef, form, setForm, steps: STEPS });
  const add = async (e) => {
    e?.preventDefault();
    if (!form.medicine_name.trim()) { toast.error("Type the item name"); return; }
    if (adding || !(await confirmQtyMrp(form.quantity, form.mrp))) return;
    setAdding(true);
    try {
      const { data } = await api.post("/returns/pool", {
        medicine_id: form.medicine_id, medicine_name: form.medicine_name, company: form.company, quantity: joinQty(form.quantity, form.pack), mrp: form.mrp,
      });
      setItems((p) => [...p, data]);
      setForm(emptyForm);
      setFormKey((k) => k + 1);
      focusStep(poolFormRef, 1); // next item: back to QTY
      toast.success(`${medText(data.medicine_name, data.medicine_id)} added`);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setAdding(false); }
  };
  const paste = async () => {
    if (!pasteText.trim()) return;
    setBusy(true);
    try {
      const { data } = await api.post("/returns/pool/paste", { text: pasteText });
      toast.success(`${data.added} item${data.added === 1 ? "" : "s"} added`);
      setPasteText(""); setPasteOpen(false);
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const saveEdit = async () => {
    if (!(await confirmQtyMrp(editing.quantity, editing.mrp))) return;
    try {
      const { data } = await api.put(`/returns/pool/${editing.id}`, {
        medicine_name: editing.medicine_name, company: editing.company || "", quantity: joinQty(editing.quantity, editing.pack), mrp: editing.mrp,
      }, { seen: editing.seen });
      setItems((p) => p.map((i) => (i.id === data.id ? data : i)));
      setEditing(null);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const remove = async (ids) => {
    try {
      const { data } = await api.post("/returns/pool/delete", {
        ids, seen: Object.fromEntries(items.filter((i) => ids.includes(i.id)).map((i) => [i.id, seenOf(i, "quantity", "mrp")])),
      });
      setItems((p) => p.filter((i) => !ids.includes(i.id)));
      setSelected((s) => { const n = new Set(s); ids.forEach((id) => n.delete(id)); return n; });
      quickUndoToast(ids.length === 1 ? "Removed" : `${ids.length} items removed`, data?.quick_undo, () => load());
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  // ---------- Sorting (admin) ----------
  const assign = async (ids, name) => {
    if (!ids.length) return;
    const before = items;
    setItems((p) => p.map((i) => (ids.includes(i.id) ? { ...i, supplier_name: name, supplier_id: suppliers.find((s) => s.name === name)?.id || null } : i)));
    setSelected(new Set());
    try {
      const { data } = await api.post("/returns/pool/assign", { ids, supplier_name: name });
      if (name && data.supplier_name !== name) {
        setItems((p) => p.map((i) => (ids.includes(i.id) ? { ...i, supplier_name: data.supplier_name, supplier_id: data.supplier_id } : i)));
      }
    } catch (err) { setItems(before); toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const moveTicked = (picked) => {
    const name = (typeof picked === "string" ? picked : moveTo).trim();
    if (!name) { toast.error("Choose or type a supplier"); return; }
    assign(Array.from(selected), name);
    setMoveTo("");
  };
  const useSuggestions = async () => {
    try {
      const { data } = await api.post("/returns/pool/suggested");
      toast.success(`${data.moved} item${data.moved === 1 ? "" : "s"} put under their usual supplier. Check them, then Save.`);
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const onDragEnd = ({ draggableId, destination, source }) => {
    if (!destination || destination.droppableId === source.droppableId) return;
    const name = destination.droppableId === UNSORTED ? "" : destination.droppableId.slice(2);
    // Dragging a ticked item moves all the ticked items together
    const ids = selected.has(draggableId) ? Array.from(selected) : [draggableId];
    assign(ids, name);
  };
  const addBox = () => {
    const name = newBox.trim().replace(/\s+/g, " ");
    if (!name) return;
    const known = suppliers.find((s) => s.name.toLowerCase() === name.toLowerCase());
    const label = known ? known.name : name.toUpperCase();
    setBoxes((b) => (b.includes(label) ? b : [...b, label]));
    setNewBox("");
  };

  const save = async () => {
    if (!sorted) return;
    const n = buckets.filter((b) => b.items.length).length;
    if (!window.confirm(`Save ${sorted} sorted item${sorted === 1 ? "" : "s"}?\n\nThey go on ${n} supplier${n === 1 ? "'s" : "s'"} return list${n === 1 ? "" : "s"} and are saved in the Medicine Database (supplier, MRP, packing). Unsorted items stay here.`)) return;
    setBusy(true);
    try {
      const { data } = await api.post("/returns/pool/save");
      setBoxes([]);
      await load();
      onSaved?.();
      toast.success(`Saved ${data.saved} items to ${data.suppliers} supplier list${data.suppliers === 1 ? "" : "s"}. Medicine Database: ${data.new} new, ${data.updated} updated.`, {
        duration: 12000,
        action: { label: "Undo", onClick: async () => {
          try { await api.post(`/activity/${data.activity_id}/undo`, null, { params: { force: true } }); toast.success("Save undone"); }
          catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
          load(); onSaved?.();
        } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  // ---------- Pieces ----------
  const lastTick = useRef(null);
  // Shift + click: every item between the last box clicked and this one follows it
  const toggle = (id, e) => {
    const range = rangeIds(e, shown.map((i) => i.id), lastTick, id);
    setSelected((s) => {
      const n = new Set(s);
      const on = !n.has(id);
      (range || [id]).forEach((x) => (on ? n.add(x) : n.delete(x)));
      return n;
    });
  };
  const allShownTicked = shown.length > 0 && shown.every((i) => selected.has(i.id));
  const details = (i) => [i.company, i.quantity && `Qty ${i.quantity}`, i.mrp && `MRP ₹${i.mrp}`].filter(Boolean).join(" · ");

  const editRow = (
    editing && (
      <div className="grid grid-cols-6 sm:grid-cols-12 gap-2 p-3 bg-[#F5FAF9]" data-testid="pool-edit"
        onKeyDown={(e) => { if (e.key === "Enter" && !e.defaultPrevented && e.target.tagName === "INPUT") { e.preventDefault(); saveEdit(); } }}>
        <QtyInput kind="return" value={editing.quantity} onChange={(v) => setEditing((x) => ({ ...x, quantity: v }))} placeholder="QTY" wrapClassName="col-span-2 sm:col-span-2" className={inputCls} aria-label="QTY" testid="pool-edit-qty" />
        <NameForm value={editing.medicine_name} onChange={(v) => setEditing((x) => ({ ...x, medicine_name: v }))} placeholder="Item name" wrapClassName="col-span-6 sm:col-span-4" formClassName="rounded-xl" className={inputCls} aria-label="Item name" />
        <CompanyInput value={editing.company || ""} onChange={(v) => setEditing((x) => ({ ...x, company: v }))} wrapClassName="col-span-6 sm:col-span-2" className={inputCls} testid="pool-edit-company" />
        <input value={editing.pack} onChange={(e) => setEditing((x) => ({ ...x, pack: e.target.value }))} placeholder="Packing" className={`${inputCls} col-span-3 sm:col-span-2`} aria-label="Packing" />
        <input value={editing.mrp} onChange={(e) => setEditing((x) => ({ ...x, mrp: e.target.value }))} placeholder="MRP" inputMode="decimal" className={`${inputCls} col-span-3 sm:col-span-2`} aria-label="MRP" />
        <div className="col-span-6 sm:col-span-12 flex gap-2">
          <button type="button" onClick={saveEdit} data-testid="pool-edit-save" data-save-shortcut className="pill-btn px-4 py-1.5 bg-[#0F766E] text-white text-sm">Save</button>
          <button type="button" onClick={() => setEditing(null)} data-esc-close className="pill-btn px-4 py-1.5 border border-[#D9E6E3] bg-white text-sm">Cancel</button>
        </div>
      </div>
    )
  );

  const itemRow = (i, index, inBucket) => {
    const body = (prov, snap) => (
      <li ref={prov?.innerRef} {...(prov?.draggableProps || {})}
        className={`bg-white ${snap?.isDragging ? "shadow-lg rounded-xl ring-2 ring-[#0F766E]/40" : ""}`} data-testid={`pool-item-${i.id}`}>
        {editing?.id === i.id ? editRow : (
          <div className="flex items-start gap-2 px-3 py-2.5"
            onDoubleClick={inBucket ? undefined : editOnDoubleClick(() => { const [qty, pack] = splitQty(i.quantity); setEditing({ ...i, quantity: qty, pack, seen: seenOf(i, "medicine_name", "company", "quantity", "mrp") }); })}>
            {isAdmin && (
              <span {...(prov?.dragHandleProps || {})} className="mt-0.5 text-[#B5B9B4] cursor-grab shrink-0" title="Drag to a supplier"><GripVertical size={16} /></span>
            )}
            {isAdmin && !inBucket && (
              <input type="checkbox" checked={selected.has(i.id)} onChange={(e) => toggle(i.id, e)} aria-label={`Tick ${i.medicine_name}`}
                className="mt-0.5 w-[18px] h-[18px] shrink-0 accent-[#0F766E]" data-testid={`pool-tick-${i.id}`} />
            )}
            <div className="min-w-0 flex-1">
              <div className="text-sm font-medium text-[#1A2E2C] break-words"><MedName name={i.medicine_name} id={i.medicine_id} /></div>
              <div className="text-xs text-[#5B6F6B]">{details(i) || "No quantity / MRP"}{i.added_by_name ? ` · by ${i.added_by_name}` : ""}</div>
              {isAdmin && !inBucket && i.suggested_name && (
                <button type="button" onClick={() => assign([i.id], i.suggested_name)} data-testid={`pool-suggest-${i.id}`}
                  title="Put it under this supplier" className="mt-1 inline-flex items-center gap-1 text-xs text-[#0F766E] hover:underline">
                  Usual: <b>{i.suggested_name}</b> <ArrowRight size={12} />
                </button>
              )}
            </div>
            <div className="flex shrink-0">
              {inBucket ? (
                <button type="button" onClick={() => assign([i.id], "")} title="Back to unsorted" data-testid={`pool-unsort-${i.id}`}
                  className="p-1.5 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={14} /></button>
              ) : (<>
                <button type="button" onClick={() => { const [qty, pack] = splitQty(i.quantity); setEditing({ ...i, quantity: qty, pack, seen: seenOf(i, "medicine_name", "company", "quantity", "mrp") }); }} title="Edit"
                  data-testid={`pool-edit-${i.id}`} className="p-1.5 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><Pencil size={14} /></button>
                <button type="button" onClick={() => remove([i.id])} title="Delete" data-testid={`pool-delete-${i.id}`}
                  className="p-1.5 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"><Trash2 size={14} /></button>
              </>)}
            </div>
          </div>
        )}
      </li>
    );
    if (!isAdmin) return <React.Fragment key={i.id}>{body(null, null)}</React.Fragment>;
    return (
      <Draggable key={i.id} draggableId={i.id} index={index}>{(prov, snap) => body(prov, snap)}</Draggable>
    );
  };

  const list = (droppableId, rows, inBucket, empty) => {
    const inner = (prov, snap) => (
      <ul ref={prov?.innerRef} {...(prov?.droppableProps || {})}
        className={`divide-y divide-[#E5EFED] min-h-[52px] rounded-b-2xl ${snap?.isDraggingOver ? "bg-[#E8F3F0]" : ""}`}>
        {rows.length === 0 && <li className="px-3 py-3 text-xs text-[#5B6F6B]">{empty}</li>}
        {rows.map((i, n) => itemRow(i, n, inBucket))}
        {prov?.placeholder}
      </ul>
    );
    if (!isAdmin) return inner(null, null);
    return <Droppable droppableId={droppableId}>{(prov, snap) => inner(prov, snap)}</Droppable>;
  };

  const unsortedCard = (
    <section className="bg-white rounded-2xl border border-[#D9E6E3]" data-testid="pool-unsorted">
      <header className="px-3 sm:px-4 py-2.5 rounded-t-2xl bg-[#EAF3F1] border-b border-[#D9E6E3]">
        <div className="flex flex-wrap items-center gap-2">
          {isAdmin && shown.length > 0 && (
            <input type="checkbox" checked={allShownTicked} aria-label="Tick all" data-testid="pool-tick-all"
              onChange={() => setSelected(allShownTicked ? new Set() : new Set(shown.map((i) => i.id)))} className="w-[18px] h-[18px] accent-[#0F766E]" />
          )}
          <h2 className="font-serif text-lg text-[#1A2E2C]">{isAdmin ? "Not sorted yet" : "Unsorted items"}</h2>
          <span className="inline-flex items-center justify-center min-w-[24px] h-6 px-2 rounded-full bg-white text-[0.6875rem] font-medium text-[#0F766E] border border-[#D9E6E3]" data-testid="pool-unsorted-count">
            {isAdmin ? unsorted.length : items.length}
          </span>
          {isAdmin && suggestedCount > 0 && (
            <button type="button" onClick={useSuggestions} data-testid="pool-use-suggestions"
              className="ml-auto pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-white border border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#F5FAF9]">
              <Wand2 size={13} /> Put {suggestedCount} under their usual supplier
            </button>
          )}
        </div>
        {(isAdmin ? unsorted.length : items.length) > 8 && (
          <div className="relative mt-2">
            <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
            <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find an item…" data-testid="pool-find"
              className="w-full pl-8 pr-3 py-2 rounded-full bg-white border border-[#D9E6E3] text-sm focus:outline-none" />
          </div>
        )}
        {isAdmin && selected.size > 0 && (
          <div className="mt-2 flex flex-wrap items-center gap-2" data-testid="pool-move-bar">
            <span className="text-xs text-[#1A2E2C]"><b>{selected.size}</b> ticked →</span>
            <div className="flex-1 min-w-[180px]">
              <SupplierNameInput value={moveTo} onChange={setMoveTo} suppliers={suppliers} placeholder="Supplier name" testid="pool-move-supplier"
                inputRef={moveBox} onEnter={moveTicked} />
            </div>
            <button type="button" onClick={() => moveTicked()} data-testid="pool-move"
              className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm">Move to supplier</button>
            <button type="button" onClick={() => remove(Array.from(selected))} data-testid="pool-delete-ticked"
              className="pill-btn px-3 py-2 border border-[#D9E6E3] bg-white text-sm text-[#B04A3A]">Delete</button>
          </div>
        )}
      </header>
      {list(UNSORTED, isAdmin ? shown : (find.trim() ? items.filter((i) => smartMatch(i.medicine_name, find)) : items), false,
        isAdmin && sorted ? "All items are sorted. Press Save." : "No items yet. Add them above.")}
    </section>
  );

  return (
    <div data-testid="pool">
      {/* Title row: Save on the right (admin) */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="text-sm text-[#5B6F6B] max-w-xl flex-1 min-w-[220px]">
          {isAdmin
            ? "Items whose supplier isn't known yet. Drag each item to a supplier (or tick items → Move to supplier). Nothing is saved in the return lists or the Medicine Database until you press Save."
            : "Note every item to return, even if you don't know the supplier. The admin sorts them later."}
        </p>
        {isAdmin && (
          <button type="button" onClick={save} disabled={!sorted || busy} data-testid="pool-save" data-save-shortcut
            className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm font-medium disabled:opacity-40 shadow-sm">
            <Save size={16} /> Save{sorted ? ` (${sorted})` : ""}
          </button>
        )}
      </div>

      {/* Add items: one by one, or paste a whole list */}
      <form ref={poolFormRef} {...voice} onSubmit={add} onKeyDown={tallyKeys({ onSubmit: (f) => f.requestSubmit() })} className="mt-3 bg-white rounded-2xl border border-[#D9E6E3] p-3 sm:p-4" data-testid="pool-form" data-main-input>
        <div className="grid gap-2 grid-cols-6 sm:grid-cols-12">
          <QtyInput kind="return" data-step="1" enterKeyHint="next" value={form.quantity} onChange={(v) => setForm((f) => ({ ...f, quantity: v }))} placeholder="QTY" aria-label="QTY"
            testid="pool-qty" wrapClassName="col-span-2 sm:col-span-2" className={inputCls} />
          <div className="col-span-4 sm:col-span-4">
            <MedicineAutocomplete key={formKey} chosen={form.medicine_id ? form.medicine_name : null} step="2" enterKeyHint="next" returns value={form.medicine_name} compact placeholder="Item name…" testid="pool-item"
              onChange={(v) => setForm((f) => ({ ...f, medicine_name: v, medicine_id: null }))} onSelect={pickMedicine}
              onDetails={(name, d, m) => setForm((f) => fillDetails(f, name, d, m))} />
          </div>
          <CompanyInput data-step="3" enterKeyHint="next" value={form.company} onChange={(v) => setForm((f) => ({ ...f, company: v }))}
            testid="pool-company" wrapClassName="col-span-6 sm:col-span-2" className={inputCls} />
          <input value={form.pack} inputMode="numeric" data-step="4" enterKeyHint="next" onChange={(e) => setForm((f) => ({ ...f, pack: e.target.value }))} placeholder="Packing" aria-label="Packing"
            data-testid="pool-pack" className={`${inputCls} col-span-3 sm:col-span-2`} />
          <input value={form.mrp} inputMode="decimal" data-step="5" enterKeyHint="go" onChange={(e) => setForm((f) => ({ ...f, mrp: e.target.value }))} placeholder="MRP" aria-label="MRP"
            data-testid="pool-mrp" className={`${inputCls} col-span-3 sm:col-span-2`} />
        </div>
        <div className="mt-2 flex flex-wrap gap-2">
          <button type="submit" disabled={adding} data-testid="pool-add"
            className="pill-btn inline-flex items-center gap-2 px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-60">
            <Plus size={15} /> {adding ? "Adding…" : "Add item"}
          </button>
          <button type="button" onClick={() => setPasteOpen((o) => !o)} data-testid="pool-paste-open"
            className="pill-btn inline-flex items-center gap-2 px-4 py-2 border border-[#D9E6E3] bg-white text-sm text-[#1A2E2C]">
            <ClipboardPaste size={15} /> Paste a list
          </button>
        </div>
        {pasteOpen && (
          <div className="mt-3" data-testid="pool-paste">
            <div className="text-xs text-[#5B6F6B] mb-1.5">
              One item per line: <b>Name, QTY, Packing, MRP</b> (only the name is needed). Copying rows from Excel works too. No limit.
            </div>
            <textarea value={pasteText} onChange={(e) => setPasteText(e.target.value)} rows={8} data-testid="pool-paste-text"
              placeholder={"DOLO 650, 2, 15, 33.50\nBERBERIS VULGARIS Q, 1, , 95\nPAN 40"}
              className="w-full text-sm bg-white rounded-xl border border-[#D9E6E3] p-3 focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
            <button type="button" onClick={paste} disabled={busy || !pasteText.trim()} data-testid="pool-paste-add"
              className="mt-2 pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">
              Add {pasteText.split("\n").filter((l) => l.trim()).length || ""} items
            </button>
          </div>
        )}
      </form>

      {loading ? (
        <div className="text-[#5B6F6B] font-serif text-2xl py-16 text-center">Loading…</div>
      ) : !isAdmin ? (
        <div className="mt-4">{items.length === 0 ? (
          <div className="text-center text-[#5B6F6B] py-12"><PackageOpen size={22} className="mx-auto mb-2 opacity-70" />No unsorted items.</div>
        ) : unsortedCard}</div>
      ) : (
        <DragDropContext onDragStart={() => { dragging.current = true; }} onDragEnd={(r) => { dragging.current = false; onDragEnd(r); }}>
          <div className="mt-4 grid gap-4 lg:grid-cols-2 items-start">
            {unsortedCard}
            <div className="space-y-3" data-testid="pool-buckets">
              <div className="bg-white rounded-2xl border border-dashed border-[#B9CCC8] p-3">
                <div className="text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Sorted under suppliers (not saved yet)</div>
                <div className="flex gap-2">
                  <div className="flex-1">
                    <SupplierNameInput value={newBox} onChange={setNewBox} suppliers={suppliers} placeholder="Add a supplier box to drag items into" testid="pool-new-box" />
                  </div>
                  <button type="button" onClick={addBox} data-testid="pool-add-box" className="pill-btn px-4 py-2 border border-[#D9E6E3] bg-white text-sm">Add</button>
                </div>
              </div>
              {buckets.map((b) => (
                <section key={b.name} className="bg-white rounded-2xl border border-[#D9E6E3]" data-testid={`pool-bucket-${b.name}`}>
                  <header className="flex items-center gap-2 px-3 sm:px-4 py-2 rounded-t-2xl bg-[#EAF3F1] border-b border-[#D9E6E3]">
                    <h3 className="font-serif text-base sm:text-lg text-[#1A2E2C] break-words flex-1 min-w-0">{b.name}</h3>
                    {b.isNew && <span className="text-[0.625rem] uppercase tracking-wider text-[#8A5A1E] bg-[#F6EBDD] rounded-full px-2 py-0.5">New supplier</span>}
                    <span className="inline-flex items-center justify-center min-w-[24px] h-6 px-2 rounded-full bg-white text-[0.6875rem] font-medium text-[#0F766E] border border-[#D9E6E3]">{b.items.length}</span>
                    {b.items.length === 0 && (
                      <button type="button" onClick={() => setBoxes((x) => x.filter((n) => n !== b.name))} title="Remove this box"
                        className="p-1 rounded-full text-[#5B6F6B] hover:bg-white"><X size={14} /></button>
                    )}
                  </header>
                  {list(bucketId(b.name), b.items, true, "Drag items here")}
                </section>
              ))}
            </div>
          </div>
        </DragDropContext>
      )}
    </div>
  );
}

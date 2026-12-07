import React, { useEffect, useState, useMemo, useCallback, useRef } from "react";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import { DragDropContext, Droppable, Draggable } from "@hello-pangea/dnd";
import { toast } from "sonner";
import { Download, Copy, CopyPlus, Trash2, PackageOpen, Pencil, LayoutGrid, List, Plus, Check, Camera, MessageCircle, AlertTriangle, Pin, PinOff, Search, X, ImagePlus, Send } from "lucide-react";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import QtyInput from "../components/QtyInput";
import DateField from "../components/DateField";
import { useLiveRefresh } from "../lib/live";
import { useFeatures } from "../lib/features";
import PhotoViewer from "../components/PhotoViewer";
import ScanVoice from "../components/ScanVoice";
import SupplierMultiPicker from "../components/SupplierMultiPicker";
import { undoToast } from "../lib/undo";
import { rangeIds } from "../lib/range";
import { checkAlreadyNoted } from "../lib/duplicate";
import { smartMatch } from "../lib/search";
import { shrinkPhoto, uploadLogPhoto } from "../lib/photo";
import { whatsappUrl, openExternal, saveDownload } from "../lib/device";
import { askConfirm } from "../components/ConfirmDialog";
import { CATEGORIES, SectionSwitch } from "../lib/categories";
import { tallyKeys, focusField } from "../lib/tally";
import CompanyInput from "../components/CompanyInput";
import { capFirst } from "../lib/text";
import { editOnDoubleClick } from "../lib/dblclick";

const UNASSIGNED = "unassigned";
const SEP = "__"; // draggable id = <logId>__<supplierId | unassigned>

const todayLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

// Small "Order" box on a card: type how much to order, saved when you leave the box or press Enter
function OrderQty({ log, onSave, testid }) {
  const [v, setV] = useState(log.order_qty || "");
  useEffect(() => { setV(log.order_qty || ""); }, [log.order_qty]);
  return (
    <div className="flex items-center gap-2 mt-1.5" onMouseDown={(e) => e.stopPropagation()} onTouchStart={(e) => e.stopPropagation()}>
      <label className="text-[11px] uppercase tracking-wider text-[#4A5D4E] font-semibold" htmlFor={testid}>Required</label>
      <QtyInput
        id={testid}
        name="order_qty"
        kind="order"
        testid={testid}
        value={v}
        onChange={setV}
        onBlur={() => onSave(v.trim())}
        onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
        placeholder="qty required"
        className="w-28 px-2 py-1 rounded-lg border border-[#E5E1DB] bg-[#F9F8F6] text-sm text-[#2C312E] placeholder:text-[#B5B9B5] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/30 focus:bg-white"
      />
    </div>
  );
}


/**
 * Quick note for the admin (item box + Quantity / Company dialog). Kept in its own component so typing
 * here only redraws this part, not the whole board (much smoother on phones).
 */
function AdminQuickAdd({ onSaved }) {
  const { urgent: urgentOn } = useFeatures();
  // Admin quick add
  const [name, setName] = useState("");
  const [selected, setSelected] = useState(null);
  const [quantity, setQuantity] = useState("");
  const [showQty, setShowQty] = useState(false);
  const [urgent, setUrgent] = useState(false);
  const [company, setCompany] = useState(""); // company name typed with the item
  const [photo, setPhoto] = useState(null); // File
  const [photoPreview, setPhotoPreview] = useState(null);
  const [saving, setSaving] = useState(false);
  const fileRef = useRef(null);
  const setPhotoFile = (file) => {
    if (photoPreview) URL.revokeObjectURL(photoPreview);
    setPhoto(file || null);
    setPhotoPreview(file ? URL.createObjectURL(file) : null);
    if (!file && fileRef.current) fileRef.current.value = "";
  };
  const closeQty = () => { setShowQty(false); setUrgent(false); setCompany(""); setPhotoFile(null); };
  const [quickCategory, setQuickCategory] = useState("");
  const onAdminScan = async (code) => {
    try {
      const { data } = await api.get(`/barcodes/${encodeURIComponent(code)}`);
      handleSelect({ id: data.medicine_id, name: data.medicine_name });
    } catch { toast("New barcode — type the medicine name"); }
  };

  const handleSelect = (m) => { setSelected(m); setName(m.name); setQuantity(""); setCompany(m.company || ""); setShowQty(true); };
  // Typed a medicine that isn't in the database yet: note it as typed
  // Esc / Backspace from the Quantity box: back to the item box (its name is still there) to change it
  const backToItem = () => { closeQty(); setTimeout(() => focusField(document.querySelector('[data-testid="admin-medicine-input"]')), 60); };
  const addTyped = () => { if (!name.trim()) return; setSelected(null); setQuantity(""); setCompany(""); setShowQty(true); };
  const submitAdd = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const verdict = await checkAlreadyNoted({ medicineId: selected?.id, name: selected?.name || name.trim(), quantity, isAdmin: true });
      if (verdict === "cancel") return;
      if (verdict === "updated") {
        toast.success("Quantity changed");
        setName(""); setSelected(null); setQuantity(""); closeQty(); onSaved();
        return;
      }
      const { data } = await api.post("/logs", {
        medicine_id: selected?.id || null, medicine_name: selected?.name || name.trim(),
        quantity: quantity.trim(), category: quickCategory || null, urgent: urgentOn && urgent, company: company.trim() || null,
      });
      if (photo) {
        try { await uploadLogPhoto(data.id, await shrinkPhoto(photo)); }
        catch { toast.error("Saved, but the photo didn't upload"); }
      }
      toast.success(urgentOn && urgent ? "Added as urgent" : "Added");
      setName(""); setSelected(null); setQuantity("");
      closeQty();
      onSaved();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  return (
    <>
        {/* Quick add for admin */}
        <div className="mb-8 max-w-2xl">
          <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C] mb-2">Quick note</div>
          <div className="flex gap-2">
            <div className="flex-1" data-main-input>
              <MedicineAutocomplete value={name} onChange={(v) => { setName(v); setSelected(null); }} onSelect={handleSelect} onEnter={() => addTyped()} testid="admin-medicine-input" />
            </div>
            <div className="flex items-center gap-1.5">
              <ScanVoice onText={setName} onCode={onAdminScan} testid="-admin" />
            </div>
            <select
              data-testid="admin-category-select"
              value={quickCategory}
              onChange={(e) => setQuickCategory(e.target.value)}
              className="px-3 rounded-2xl border border-[#E5E1DB] bg-white text-sm text-[#2C312E]"
              title="Section"
            >
              <option value="">No section</option>
              {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </select>
          </div>
          {name.trim() && !showQty && (
            <button
              data-testid="admin-add-new-medicine"
              onClick={addTyped}
              className="mt-2 w-full pill-btn px-4 py-2 bg-[#4A5D4E] text-white text-sm hover:bg-[#3D4D40]"
            >
              Not in the list? Add "{name.trim()}"
            </button>
          )}
        </div>

      {showQty && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-0 sm:px-4" data-testid="admin-quantity-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#E5E1DB] max-w-md w-full p-6 sm:p-8 max-h-[95vh] overflow-y-auto">
            <div className="flex flex-wrap gap-1.5" data-testid="admin-quick-section">
              {CATEGORIES.map((c) => (
                <button key={c.id} type="button" onClick={() => setQuickCategory(quickCategory === c.id ? "" : c.id)}
                  data-testid={`admin-quick-section-${c.id}`}
                  className="px-2.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider border"
                  style={quickCategory === c.id ? { color: "white", backgroundColor: c.color, borderColor: c.color }
                    : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}>
                  {c.label}
                </button>
              ))}
            </div>
            <h3 className="font-serif text-3xl mt-2 text-[#2C312E] [overflow-wrap:anywhere]">{selected?.name || name}</h3>
            {selected?.company && <div className="text-sm text-[#6B726C] mt-1">{selected.company}</div>}
            {!selected && <div className="text-xs text-[#B04A3A] mt-1">New medicine — not in the medicine database yet.</div>}

            {/* Quantity left | Company name (side by side); Tally keys: Enter on, Esc/Backspace back */}
            <div className="mt-5 grid grid-cols-2 gap-2" onKeyDown={tallyKeys({ onSubmit: submitAdd, onBackFromFirst: backToItem })}>
              <div>
                <label htmlFor="admin-qty-left" className="block text-xs uppercase tracking-wider text-[#6B726C]">Quantity left</label>
                <QtyInput
                  id="admin-qty-left"
                  name="quantity_left"
                  testid="admin-quantity-input"
                  autoFocus
                  enterKeyHint="next"
                  data-step="1"
                  value={quantity}
                  onChange={setQuantity}
                  placeholder="e.g. 3 strips"
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
                />
              </div>
              <div>
                <label htmlFor="admin-item-company" className="block text-xs uppercase tracking-wider text-[#6B726C]">Company name</label>
                <CompanyInput
                  id="admin-item-company"
                  name="company_name"
                  testid="admin-company-input"
                  enterKeyHint="go"
                  data-step="2"
                  value={company}
                  onChange={setCompany}
                  placeholder="e.g. Cipla"
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
                />
              </div>
            </div>

            {urgentOn && (
            <button
              type="button"
              data-testid="admin-urgent-toggle"
              onClick={() => setUrgent((v) => !v)}
              className={`mt-4 w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border text-sm font-medium ${urgent ? "bg-[#B04A3A] border-[#B04A3A] text-white" : "border-[#E5E1DB] text-[#B04A3A] hover:bg-[#F7E9E4]"}`}
            >
              <AlertTriangle size={16} /> {urgent ? "URGENT — shown at the top of the list" : "Mark as urgent"}
            </button>
            )}

            <label className="block mt-5 text-xs uppercase tracking-wider text-[#6B726C]">Photo (optional)</label>
            <input ref={fileRef} data-testid="admin-photo-input" type="file" accept="image/*" capture="environment"
              className="hidden" onChange={(e) => setPhotoFile(e.target.files?.[0])} />
            {photoPreview ? (
              <div className="mt-2 relative">
                <img src={photoPreview} alt="" className="w-full max-h-56 object-contain rounded-xl border border-[#E5E1DB] bg-[#F9F8F6]" data-testid="admin-photo-preview" />
                <button onClick={() => setPhotoFile(null)} title="Remove photo"
                  className="absolute top-2 right-2 p-1.5 rounded-full bg-white/90 border border-[#E5E1DB]"><X size={14} /></button>
              </div>
            ) : (
              <button data-testid="admin-add-photo-btn" onClick={() => fileRef.current?.click()}
                className="mt-2 w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-dashed border-[#C9C3BA] text-[#4A5D4E] hover:bg-[#F9F8F6]">
                <ImagePlus size={18} /> Take or attach a photo
              </button>
            )}

            <div className="mt-6 flex justify-end gap-3">
              <button onClick={closeQty} data-esc-close className="pill-btn px-5 py-2.5 border border-[#E5E1DB]">Cancel</button>
              <button data-testid="admin-submit-quantity" data-save-shortcut onClick={submitAdd} disabled={saving}
                className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#4A5D4E] text-white disabled:opacity-60">
                <Check size={16} /> {saving ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

export default function AdminHome() {
  const [suppliers, setSuppliers] = useState([]);
  const [logs, setLogs] = useState([]);
  const [date, setDate] = useState(todayLocal);
  const [loading, setLoading] = useState(true);
  const { urgent: urgentOn } = useFeatures();


  // Views: Supplier list (board) / Short item list
  const [view, setView] = useState("board");
  // Pinned suppliers come first on the board, in the order they were pinned
  const [pins, setPins] = useState([]);
  const [boardQ, setBoardQ] = useState(""); // find a supplier column by name
  // With many suppliers, show only columns that have items today unless asked
  const [showAllSuppliers, setShowAllSuppliers] = useState(() => localStorage.getItem("showAllSuppliers") === "1");
  const toggleShowAll = () => {
    setShowAllSuppliers((v) => {
      localStorage.setItem("showAllSuppliers", v ? "0" : "1");
      return !v;
    });
  };
  // Edit dialog
  const [editing, setEditing] = useState(null); // { id, medicine_name, quantity }
  // Card whose "add to another supplier" picker is open: "<logId>__<supplierId>"
  const [addingFor, setAddingFor] = useState(null);
  const [viewing, setViewing] = useState(null); // log whose photo is open
  const [catFilter, setCatFilter] = useState(""); // "" = all categories

  // quiet: refresh the lists in place (no "Loading…" over the board)
  const load = useCallback(async (quiet) => {
    if (quiet !== true) setLoading(true);
    try {
      const [sRes, lRes, pRes] = await Promise.all([
        api.get("/suppliers"),
        api.get("/logs", { params: { date } }),
        api.get("/board/pins").catch(() => ({ data: { ids: [] } })),
      ]);
      setSuppliers(sRes.data);
      setLogs(lRes.data);
      setPins(pRes.data.ids || []);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally { setLoading(false); }
  }, [date]);

  useEffect(() => { load(); }, [load]);
  // Changes from other phones / pages (e.g. a new default supplier in the Medicine Database) show within seconds
  const dragging = useRef(false);
  useLiveRefresh(() => load(true), { paused: () => dragging.current });

  // New items noted by the team (see AppShell alerts): refresh today's board quietly
  useEffect(() => {
    const onNew = () => { if (date === todayLocal()) api.get("/logs", { params: { date } }).then((r) => setLogs(r.data)).catch(() => {}); };
    window.addEventListener("stockbook-new-items", onNew);
    return () => window.removeEventListener("stockbook-new-items", onNew);
  }, [date]);

  const supplierName = useCallback(
    (id) => (id ? suppliers.find((s) => s.id === id)?.name || "Unknown" : "Unassigned"),
    [suppliers]
  );
  const replaceLog = (data) => setLogs((prev) => prev.map((l) => (l.id === data.id ? data : l)));

  const shownLogs = useMemo(() => (catFilter ? logs.filter((l) => l.category === catFilter) : logs), [logs, catFilter]);

  // One card per (item, supplier list). An item from 3 suppliers shows in 3 columns.
  const columns = useMemo(() => {
    const map = new Map();
    map.set(UNASSIGNED, { id: UNASSIGNED, name: "Unassigned", items: [] });
    // In a section (e.g. Ayurvedic) only the suppliers that deal in it show
    // (suppliers with no sections set yet show everywhere). Items always follow their
    // default supplier's section (the server moves them), so nothing gets lost.
    const dealsIn = new Map(suppliers.map((s) => [s.id, s.deals_in || []]));
    const outOfSection = (id) => catFilter && (dealsIn.get(id) || []).length > 0 && !dealsIn.get(id).includes(catFilter);
    suppliers.forEach((s) => {
      if (outOfSection(s.id)) return;
      map.set(s.id, { id: s.id, name: s.name, items: [] });
    });
    shownLogs.forEach((l) => {
      const lists = (l.suppliers || []).filter((s, i) => i === 0 || !outOfSection(s.id));
      if (lists.length === 0) map.get(UNASSIGNED).items.push({ log: l, sid: null });
      lists.forEach((s) => {
        if (!map.has(s.id)) map.set(s.id, { id: s.id, name: s.name, items: [] });
        map.get(s.id).items.push({ log: l, sid: s.id });
      });
    });
    const all = Array.from(map.values());
    all.forEach((c) => {
      // Items still to order on top; ticked (ordered here) ones go down, struck through;
      // items ordered to another supplier at the very bottom
      const crossed = (it) => (it.log.ordered_supplier_id && it.log.ordered_supplier_id !== it.sid ? 1 : 0);
      const done = (it) => (!it.log.ordered_supplier_id ? 0 : crossed(it) ? 2 : 1);
      // Urgent items first (when Urgent is on in Settings)
      c.items.sort((a, b) => done(a) - done(b) || (urgentOn ? (b.log.urgent || 0) - (a.log.urgent || 0) : 0));
      c.active = c.items.filter((it) => !crossed(it)).length;
    });
    const pinRank = (c) => (c.id === UNASSIGNED ? -1 : pins.includes(c.id) ? pins.indexOf(c.id) : pins.length);
    all.sort((a, b) => pinRank(a) - pinRank(b)); // stable: the rest stay A→Z
    // Searching shows every matching supplier (empty ones too) so an item can be dropped in
    if (boardQ.trim()) return all.filter((c) => c.id === UNASSIGNED || smartMatch(c.name, boardQ));
    // Pinned suppliers stay at the front, but an empty list stays hidden like any other
    return showAllSuppliers ? all : all.filter((c) => c.id === UNASSIGNED || c.items.length > 0);
  }, [shownLogs, suppliers, showAllSuppliers, pins, boardQ, catFilter, urgentOn]);
  const sectionSupplierCount = useMemo(
    () => (catFilter ? suppliers.filter((s) => !s.deals_in?.length || s.deals_in.includes(catFilter)).length : suppliers.length),
    [suppliers, catFilter]
  );
  const hiddenSupplierCount = boardQ.trim() ? 0 : Math.max(0, sectionSupplierCount + 1 - columns.length);

  const togglePin = async (sid) => {
    const next = pins.includes(sid) ? pins.filter((x) => x !== sid) : [...pins, sid];
    setPins(next);
    try { const { data } = await api.put("/board/pins", { ids: next }); setPins(data.ids); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const onDragEnd = async (result) => {
    if (!result.destination) return;
    const { draggableId, destination, source } = result;
    if (destination.droppableId === source.droppableId) return;
    const [logId, fromKey] = draggableId.split(SEP);
    const from = fromKey === UNASSIGNED ? null : fromKey;
    const to = destination.droppableId === UNASSIGNED ? null : destination.droppableId;
    // optimistic: swap just the list it was dragged out of
    setLogs((prev) => prev.map((l) => {
      if (l.id !== logId) return l;
      const cur = l.suppliers || [];
      let next;
      if (!to) next = [];
      else if (from && cur.some((s) => s.id === from)) next = cur.map((s) => (s.id === from ? { id: to, name: supplierName(to) } : s));
      else next = [{ id: to, name: supplierName(to) }];
      next = next.filter((s, i, arr) => arr.findIndex((x) => x.id === s.id) === i);
      return { ...l, suppliers: next };
    }));
    try {
      const { data } = await api.put(`/logs/${logId}/assign`, { supplier_id: to, from_supplier_id: from });
      replaceLog(data);
      if (to && data.learned) {
        undoToast(`${data.medicine_name}: remembered — next time it goes to ${supplierName(to)} by itself`, data.undo, () => load(true));
      } else if (!from && to) {
        undoToast(`Moved to ${supplierName(to)} for today`, data.undo, () => load(true), {
          action: { label: "Always use this supplier", onClick: () => assign(logId, to, true) },
        });
      } else {
        undoToast(`Moved to ${supplierName(to)}`, data.undo, () => load(true));
      }
    } catch (err) {
      toast.error("Failed to move");
      load(true);
    }
  };

  const assign = async (logId, supplierId, remember) => {
    try {
      const { data } = await api.put(`/logs/${logId}/assign`, { supplier_id: supplierId, remember });
      replaceLog(data);
      toast.success(remember ? "Saved as default supplier" : "Supplier set for today");
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  // Tick = "ordered to this supplier". Tick again to untick.
  const toggleOrdered = async (log, sid) => {
    const target = log.ordered_supplier_id === sid ? null : sid;
    replaceLog({ ...log, ordered_supplier_id: target, ordered_supplier_name: target ? supplierName(target) : null });
    try {
      const { data } = await api.put(`/logs/${log.id}/order`, { supplier_id: target });
      replaceLog(data);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  // Select all: tick every item in a supplier's column (or untick them all)
  const toggleColumnOrdered = (col) => {
    const mine = col.items.filter((it) => !it.log.ordered_supplier_id || it.log.ordered_supplier_id === col.id);
    if (!mine.length) return;
    orderMany(col, mine.map((it) => it.log.id), !mine.every((it) => it.log.ordered_supplier_id === col.id));
  };
  // Shift + click a tick box: every item between the last one clicked and this one, in the same column
  const lastOrderClick = useRef(null);
  const orderRange = (col, logIds, ordered) => {
    const ok = new Set(col.items.filter((it) => !it.log.ordered_supplier_id || it.log.ordered_supplier_id === col.id).map((it) => it.log.id));
    orderMany(col, logIds.filter((id) => ok.has(id)), ordered);
  };
  const orderMany = async (col, logIdList, ordered) => {
    if (!logIdList.length) return;
    const ids = new Set(logIdList);
    setLogs((prev) => prev.map((l) => {
      if (!ids.has(l.id)) return l;
      if (ordered && !l.ordered_supplier_id) return { ...l, ordered_supplier_id: col.id, ordered_supplier_name: col.name };
      if (!ordered && l.ordered_supplier_id === col.id) return { ...l, ordered_supplier_id: null, ordered_supplier_name: null };
      return l;
    }));
    try {
      const { data } = await api.post("/logs/order-bulk", { supplier_id: col.id, log_ids: [...ids], ordered });
      const byId = new Map(data.logs.map((l) => [l.id, l]));
      setLogs((prev) => prev.map((l) => byId.get(l.id) || l));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  // Copy an item into one or more supplier lists (the first one ticked becomes its default if it had none)
  const addToSupplier = async (log, supplierIds) => {
    setAddingFor(null);
    const ids = (Array.isArray(supplierIds) ? supplierIds : [supplierIds]).filter(Boolean);
    if (!ids.length) return;
    const undos = [];
    let learned = false;
    try {
      for (const sid of ids) {
        const { data } = await api.post(`/logs/${log.id}/suppliers`, { supplier_id: sid });
        replaceLog(data);
        undos.push(data.undo);
        if (data.learned) learned = true;
      }
      const names = ids.map(supplierName).join(", ");
      undoToast(learned
        ? `${log.medicine_name}: remembered — next time it goes to ${supplierName(ids[0])} by itself${ids.length > 1 ? ` (also from ${ids.slice(1).map(supplierName).join(", ")})` : ""}`
        : `Also added to ${names}`, undos, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  // Trash on a card: take the item out of this supplier's list only
  // (if it was in no other list, the item is deleted)
  const removeFromList = async (log, sid) => {
    if (!sid) return removeLog(log.id);
    try {
      const { data } = await api.delete(`/logs/${log.id}/suppliers/${sid}`);
      if (data.deleted) setLogs((p) => p.filter((l) => l.id !== log.id));
      else replaceLog(data);
      undoToast(data.deleted ? `${log.medicine_name} deleted` : `Removed from ${supplierName(sid)}'s list`, data.undo, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  // How much to order: goes into the WhatsApp list for the supplier
  const saveOrderQty = async (log, value) => {
    if ((log.order_qty || "") === value) return;
    replaceLog({ ...log, order_qty: value });
    try {
      const { data } = await api.put(`/logs/${log.id}`, { order_qty: value });
      replaceLog(data);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  // Wrong section (e.g. noted under Ethical but it is Generic): move it
  const changeSection = async (log, cat) => {
    const label = CATEGORIES.find((c) => c.id === cat)?.label || "no section";
    replaceLog({ ...log, category: cat });
    try {
      const { data } = await api.put(`/logs/${log.id}`, { category: cat });
      replaceLog(data);
      if ((data.category || "") !== (cat || "")) {
        const kept = CATEGORIES.find((c) => c.id === data.category)?.label;
        toast.info(`${log.medicine_name} stays in ${kept} — ${data.suppliers?.[0]?.name || "its supplier"} doesn't deal in ${label}. Change "Deals in" in Settings if needed.`);
      } else undoToast(`${log.medicine_name} moved to ${label}`, data.undo, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  const saveEdit = async () => {
    try {
      const { data } = await api.put(`/logs/${editing.id}`, {
        medicine_name: editing.medicine_name,
        quantity: editing.quantity,
        category: editing.category || "",
        order_qty: editing.order_qty || "",
      });
      replaceLog(data);
      setEditing(null);
      undoToast("Updated", data.undo, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  const bulkDelete = async (supplierId = null, message = "Delete all items for this day?") => {
    if (!window.confirm(message)) return;
    try {
      const params = { date };
      if (supplierId) params.supplier_id = supplierId;
      const { data } = await api.delete(`/logs`, { params });
      undoToast(`${supplierId && supplierId !== UNASSIGNED ? "Removed" : "Deleted"} ${data.deleted} item${data.deleted === 1 ? "" : "s"}`, data.undo, () => load(true));
      load(true);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  const removeLog = async (id) => {
    try {
      const { data } = await api.delete(`/logs/${id}`);
      setLogs((p) => p.filter((l) => l.id !== id));
      undoToast("Deleted", data.undo, () => load(true));
    } catch { toast.error("Failed"); }
  };

  const downloadPDF = async () => {
    try {
      const res = await api.get(`/logs/export/pdf`, { params: { date }, responseType: "blob" });
      await saveDownload(res.data, `order-list-${date}.pdf`, "application/pdf");
    } catch { toast.error("PDF export failed"); }
  };

  const copyText = async (supplierId = null) => {
    try {
      const params = { date };
      if (supplierId) params.supplier_id = supplierId;
      const { data } = await api.get(`/logs/export/text`, { params });
      if (window.StockbookAndroid) {
        // Android app: copy, and open the share menu so it can go straight to WhatsApp
        window.StockbookAndroid.copyText(data.text);
        window.StockbookAndroid.shareText(data.text);
        return;
      }
      await navigator.clipboard.writeText(data.text);
      toast.success("Copied — paste into WhatsApp");
    } catch { toast.error("Copy failed"); }
  };

  // Send one supplier's list on WhatsApp straight to that supplier (phone saved in Settings)
  const sendWhatsApp = async (col) => {
    const sup = suppliers.find((s) => s.id === col.id);
    try {
      const { data } = await api.get(`/logs/export/text`, { params: { date, supplier_id: col.id } });
      if (!sup?.phone) toast("Tip: add this supplier's WhatsApp number in Settings → Suppliers to send it straight to them.", { duration: 6000 });
      openExternal(whatsappUrl(sup?.phone || "", data.text));
    } catch { toast.error("Couldn't make the list"); }
  };

  // Two-way Tally: this supplier's list becomes a Purchase Order in Tally (the shop computer puts it in)
  const sendToTally = async (col) => {
    const ids = col.items.filter((it) => !it.log.ordered_supplier_id || it.log.ordered_supplier_id === col.id).map((it) => it.log.id);
    if (!ids.length) return;
    if (!(await askConfirm(`Make a Purchase Order in Tally for ${col.name} with ${ids.length} item${ids.length > 1 ? "s" : ""}? `
      + "The supplier and medicine names must be the same as in Tally.", { yes: "Send to Tally" }))) return;
    try {
      const { data } = await api.post("/tally/send-order", { supplier_id: col.id, log_ids: ids });
      toast.success(`Sent as order ${data.number} — it goes into Tally within a few minutes (Settings → Send to Tally shows when it's done)`, { duration: 7000 });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const renderCard = (log, sid, index, col = null) => {
    const key = `${log.id}${SEP}${sid || UNASSIGNED}`;
    const orderedHere = !!sid && log.ordered_supplier_id === sid;
    const crossed = !!log.ordered_supplier_id && !orderedHere;
    const otherLists = (log.suppliers || []).filter((s) => s.id !== sid);
    const addable = suppliers.filter((s) => !(log.suppliers || []).some((x) => x.id === s.id));
    return (
      <Draggable draggableId={key} index={index} key={key}>
        {(prov, snap) => (
          <div
            ref={prov.innerRef}
            {...prov.draggableProps}
            {...prov.dragHandleProps}
            data-testid={`log-card-${key}`}
            onDoubleClick={editOnDoubleClick(() => setEditing({ id: log.id, medicine_name: log.medicine_name, quantity: log.quantity || "", category: log.category || "", order_qty: log.order_qty || "" }))}
            title="Double-click to edit"
            className={`kanban-card ${snap.isDragging ? "is-dragging" : ""} ${crossed || orderedHere ? "is-ordered" : ""}`}
          >
            <div className="flex items-start gap-2.5">
              {sid && (
                <label className="pt-0.5 cursor-pointer" title={orderedHere ? "Ordered to this supplier — click to untick" : "Tick when ordered to this supplier"}>
                  <input
                    type="checkbox"
                    data-testid={`order-check-${key}`}
                    checked={orderedHere}
                    onChange={(e) => {
                      const range = col ? rangeIds(e, col.items.map((it) => it.log.id), lastOrderClick, log.id) : null;
                      if (range) orderRange(col, range, !orderedHere); else toggleOrdered(log, sid);
                    }}
                    className="w-[18px] h-[18px] accent-[#4A5D4E] cursor-pointer"
                  />
                </label>
              )}
              <div className="min-w-0 flex-1">
                <div
                  data-testid={`item-name-${key}`}
                  className={`font-medium text-[15px] leading-snug ${crossed || orderedHere ? "line-through text-[#8A908B] decoration-[#6B726C] decoration-2" : "text-[#2C312E]"}`}
                >
                  {log.urgent && urgentOn ? <span className="inline-flex items-center gap-0.5 mr-1.5 px-1.5 py-0.5 rounded bg-[#B04A3A] text-white text-[9px] font-bold uppercase tracking-wider align-middle no-underline" data-testid={`urgent-${key}`}><AlertTriangle size={9} /> Urgent</span> : null}
                  {log.medicine_name}
                </div>
                {(
                  <div className={`flex flex-wrap items-center gap-1.5 mt-1 ${crossed ? "opacity-60" : ""}`}>
                    <SectionSwitch id={log.category} onChange={(cat) => changeSection(log, cat)} testid={`-${key}`} />
                    {log.photo && (
                      <button
                        data-testid={`view-photo-${key}`}
                        onClick={() => setViewing(log)}
                        className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#2C312E] text-white text-[10px] font-semibold uppercase tracking-wider hover:bg-[#4A5D4E]"
                        title="This item has a photo — click to view"
                      >
                        <Camera size={11} /> Photo
                      </button>
                    )}
                  </div>
                )}
                {crossed && (
                  <div className="text-[12px] italic text-[#8A908B] mt-0.5" data-testid={`ordered-elsewhere-${key}`}>
                    (this item is ordered to {log.ordered_supplier_name || supplierName(log.ordered_supplier_id)})
                  </div>
                )}
                {orderedHere && (
                  <div className="inline-flex items-center gap-1 mt-1 px-2 py-0.5 rounded-full bg-[#E7EEE8] text-[#3D4D40] text-[11px] font-medium">
                    <Check size={11} /> Ordered{log.ordered_by_name ? ` by ${log.ordered_by_name}` : ""}
                  </div>
                )}
                <div className={crossed ? "opacity-60" : ""}>
                  {log.company && <div className="text-xs text-[#6B726C] mt-0.5">{log.company}</div>}
                  <div className="flex items-center gap-2 mt-2">
                    <span className="text-[11px] uppercase tracking-wider text-[#6B726C]">Left</span>
                    <span className="text-sm text-[#2C312E]">{log.quantity || "—"}</span>
                  </div>
                  <OrderQty log={log} testid={`order-qty-${key}`} onSave={(v) => saveOrderQty(log, v)} />
                  <div className="text-[11px] text-[#6B726C] mt-1.5">by {log.added_by_name}</div>
                  {otherLists.length > 0 && !crossed && (
                    <div className="text-[11px] text-[#6B726C] mt-1">
                      Also in: {otherLists.map((s) => s.name).join(", ")}
                    </div>
                  )}
                </div>
                {!crossed && log.alt_suppliers?.length > 0 && (
                  <div className="mt-2 pt-2 border-t border-[#E5E1DB]/70" data-testid={`alt-suppliers-${key}`}>
                    <div className="text-[10px] uppercase tracking-wider text-[#6B726C] mb-1">Also available from</div>
                    <div className="flex flex-wrap gap-1">
                      {log.alt_suppliers.map((s) => (
                        <button
                          key={s.id}
                          data-testid={`add-to-${key}-${s.id}`}
                          onClick={() => addToSupplier(log, s.id)}
                          title={`Also show this item in ${s.name}'s list`}
                          className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded-full border border-[#E5E1DB] bg-[#F9F8F6] text-[11px] text-[#4A5D4E] hover:bg-[#4A5D4E] hover:text-white"
                        >
                          <Plus size={10} /> {s.name}
                        </button>
                      ))}
                    </div>
                  </div>
                )}
                {addingFor === key && (
                  <SupplierMultiPicker suppliers={addable} className="mt-2"
                    onDone={(ids) => addToSupplier(log, ids)} onCancel={() => setAddingFor(null)}
                    testid={`add-select-${key}`} />
                )}
              </div>
              <div className="flex flex-col">
                <button
                  data-testid={`add-supplier-${key}`}
                  onClick={() => setAddingFor(addingFor === key ? null : key)}
                  className="p-1.5 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-[#F2EFEB]"
                  title="Copy to another supplier's list"
                >
                  <CopyPlus size={14} />
                </button>
                <button
                  data-testid={`edit-log-${key}`}
                  onClick={() => setEditing({ id: log.id, medicine_name: log.medicine_name, quantity: log.quantity || "", category: log.category || "", order_qty: log.order_qty || "" })}
                  className="p-1.5 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-[#F2EFEB]"
                  title="Edit"
                >
                  <Pencil size={14} />
                </button>
                <button
                  data-testid={`delete-log-${key}`}
                  onClick={() => removeFromList(log, sid)}
                  className="p-1.5 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"
                  title={sid && otherLists.length ? "Remove from this supplier's list" : "Delete"}
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          </div>
        )}
      </Draggable>
    );
  };

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8">
        <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-6 mb-8">
          <div>
            <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">Order board</div>
            <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#2C312E]">Today's shortlist</h1>
            <p className="mt-2 text-[#6B726C] text-sm">Tick an item when you order it. It gets crossed out in the other suppliers' lists.</p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <DateField value={date} onChange={(v) => v && setDate(v)} testid="date-picker" />
            <button
              data-testid="copy-all-btn"
              onClick={() => copyText()}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#E5E1DB] bg-white text-sm hover:bg-[#F2EFEB]"
            >
              <Copy size={16} /> Copy for WhatsApp
            </button>
            <button
              data-testid="download-pdf-btn"
              onClick={downloadPDF}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#4A5D4E] text-white text-sm hover:bg-[#3D4D40]"
            >
              <Download size={16} /> Download PDF
            </button>
            <button
              data-testid="delete-all-btn"
              onClick={() => bulkDelete()}
              disabled={logs.length === 0}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#E5E1DB] bg-white text-sm text-[#B04A3A] hover:bg-[#F7E9E4] disabled:opacity-40"
            >
              <Trash2 size={16} /> Delete all
            </button>
          </div>
        </div>

        <AdminQuickAdd onSaved={() => load(true)} />

        {/* Section filter */}
        <div className="flex flex-wrap items-center gap-2 mb-4" data-testid="category-filter">
          <span className="text-xs uppercase tracking-[0.2em] text-[#6B726C] mr-1">Section</span>
          {[{ id: "", label: "All", color: "var(--chip-all)", bg: "var(--surface-alt)" }, ...CATEGORIES].map((c) => {
            const n = c.id ? logs.filter((l) => l.category === c.id).length : logs.length;
            const on = catFilter === c.id;
            return (
              <button
                key={c.id || "all"}
                data-testid={`filter-${c.id || "all"}`}
                onClick={() => setCatFilter(c.id)}
                className="pill-btn px-3 py-1.5 text-xs font-medium border"
                style={on ? { backgroundColor: c.color, color: "white", borderColor: c.color } : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}
              >
                {c.label} <span className="opacity-75">({n})</span>
              </button>
            );
          })}
        </div>

        {/* View tabs */}
        <div className="flex flex-wrap gap-2 mb-6" role="tablist">
          {[
            { id: "board", label: "Supplier list", icon: LayoutGrid, count: null },
            { id: "list", label: "Short item list", icon: List, count: shownLogs.length },
          ].map((t) => (
            <button
              key={t.id}
              role="tab"
              aria-selected={view === t.id}
              data-testid={`view-tab-${t.id}`}
              onClick={() => setView(t.id)}
              className={`pill-btn inline-flex items-center gap-2 px-4 py-2 text-sm border ${
                view === t.id ? "bg-[#2C312E] text-white border-[#2C312E]" : "bg-white border-[#E5E1DB] text-[#2C312E] hover:bg-[#F2EFEB]"
              }`}
            >
              <t.icon size={15} /> {t.label}
              {t.count !== null && <span className="text-xs opacity-70">({t.count})</span>}
            </button>
          ))}
          {view === "board" && suppliers.length > 0 && (
            <div className="relative w-full sm:w-64 sm:ml-auto order-last sm:order-none">
              <Search size={15} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#9AA09B] pointer-events-none" />
              <input
                data-testid="board-supplier-search"
                value={boardQ}
                onChange={(e) => setBoardQ(e.target.value)}
                placeholder="Find supplier…"
                className="w-full pl-9 pr-8 py-2 rounded-full bg-white border border-[#E5E1DB] text-sm focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
              />
              {boardQ && (
                <button onClick={() => setBoardQ("")} title="Clear" className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded-full text-[#6B726C] hover:bg-[#F2EFEB]">
                  <X size={13} />
                </button>
              )}
            </div>
          )}
          {view === "board" && suppliers.length > 0 && !boardQ.trim() && (
            <button
              data-testid="toggle-all-suppliers"
              onClick={toggleShowAll}
              className="pill-btn inline-flex items-center gap-2 px-4 py-2 text-sm border border-dashed border-[#C9C3BA] text-[#4A5D4E] bg-white hover:bg-[#F2EFEB]"
              title="Show empty supplier columns too, so you can drag items into them"
            >
              {showAllSuppliers
                ? "Hide empty suppliers"
                : `Show all suppliers${hiddenSupplierCount > 0 ? ` (+${hiddenSupplierCount} empty)` : ""}`}
            </button>
          )}
        </div>

        {loading ? (
          <div className="text-[#6B726C] font-serif text-2xl py-20 text-center">Loading…</div>
        ) : view === "list" ? (
          <div className="bg-white rounded-2xl border border-[#E5E1DB] overflow-x-auto" data-testid="short-item-list">
            <table className="w-full text-sm">
              <thead className="bg-[#F2EFEB] text-left text-[11px] uppercase tracking-wider text-[#6B726C]">
                <tr>
                  <th className="px-4 py-3">Item name</th>
                  <th className="px-4 py-3">Quantity left</th>
                  <th className="px-4 py-3">Supplier lists</th>
                  <th className="px-4 py-3">Ordered to</th>
                  <th className="px-4 py-3">Added by</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3"></th>
                </tr>
              </thead>
              <tbody>
                {shownLogs.length === 0 && (
                  <tr><td colSpan={7} className="px-4 py-10 text-center text-[#6B726C]">No items noted on this day.</td></tr>
                )}
                {shownLogs.map((l) => (
                  <tr key={l.id} className="border-t border-[#E5E1DB]" data-testid={`list-row-${l.id}`}
                    onDoubleClick={editOnDoubleClick(() => setEditing({ id: l.id, medicine_name: l.medicine_name, quantity: l.quantity || "", category: l.category || "", order_qty: l.order_qty || "" }))}>
                    <td className="px-4 py-3">
                      <div className="font-medium text-[#2C312E]">{l.medicine_name}</div>
                      {l.company && <div className="text-xs text-[#6B726C]">{l.company}</div>}
                      <div className="flex items-center gap-1.5 mt-1">
                        <SectionSwitch id={l.category} onChange={(cat) => changeSection(l, cat)} testid={`-list-${l.id}`} />
                        {l.photo && (
                          <button onClick={() => setViewing(l)} className="inline-flex items-center gap-1 text-[11px] text-[#4A5D4E] underline" data-testid={`list-photo-${l.id}`}>
                            <Camera size={12} /> Photo
                          </button>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3">{l.quantity || "—"}</td>
                    <td className="px-4 py-3">{(l.suppliers || []).length ? l.suppliers.map((s) => s.name).join(", ") : "Unassigned"}</td>
                    <td className="px-4 py-3">
                      {l.ordered_supplier_id
                        ? <span className="inline-flex items-center gap-1 text-[#3D4D40]"><Check size={13} /> {l.ordered_supplier_name}</span>
                        : <span className="text-[#6B726C]">—</span>}
                    </td>
                    <td className="px-4 py-3">{l.added_by_name}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      {l.date}
                      {l.created_at && (
                        <span className="text-xs text-[#6B726C] ml-1">
                          {new Date(l.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <button onClick={() => setEditing({ id: l.id, medicine_name: l.medicine_name, quantity: l.quantity || "", category: l.category || "", order_qty: l.order_qty || "" })} className="p-1.5 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-[#F2EFEB]" title="Edit"><Pencil size={14} /></button>
                      <button onClick={() => removeLog(l.id)} className="p-1.5 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-[#F7E9E4]" title="Delete"><Trash2 size={14} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <DragDropContext onDragStart={() => { dragging.current = true; }} onDragEnd={(r) => { dragging.current = false; onDragEnd(r); }}>
            <div className="flex gap-5 overflow-x-auto pb-6" data-testid="kanban-board">
              {columns.map((col) => (
                <Droppable droppableId={col.id} key={col.id}>
                  {(provided, snapshot) => (
                    <div
                      ref={provided.innerRef}
                      {...provided.droppableProps}
                      className={`kanban-column ${snapshot.isDraggingOver ? "is-drop-target" : ""} flex-shrink-0`}
                      data-testid={`column-${col.id}`}
                    >
                      <div className="px-4 pt-4 pb-3 sticky top-0 bg-[#F2EFEB] rounded-t-2xl z-10 border-b border-[#E5E1DB]/70">
                        <div className="flex items-center justify-between">
                          <div className="flex items-start gap-2.5 min-w-0">
                          {col.id !== UNASSIGNED && (() => {
                            const mine = col.items.filter((it) => !it.log.ordered_supplier_id || it.log.ordered_supplier_id === col.id);
                            const done = mine.filter((it) => it.log.ordered_supplier_id === col.id).length;
                            const all = mine.length > 0 && done === mine.length;
                            return (
                              <label className="pt-[18px] cursor-pointer shrink-0" title={all ? "Untick all — not ordered" : "Select all — tick every item as ordered to this supplier"}>
                                <input type="checkbox" data-testid={`select-all-${col.id}`} disabled={!mine.length}
                                  checked={all} ref={(el) => { if (el) el.indeterminate = done > 0 && !all; }}
                                  onChange={() => toggleColumnOrdered(col)}
                                  className="w-[18px] h-[18px] accent-[#4A5D4E] cursor-pointer disabled:opacity-30 disabled:cursor-default" />
                              </label>
                            );
                          })()}
                          <div className="min-w-0">
                            <div className="text-[10px] uppercase tracking-[0.25em] text-[#6B726C] flex items-center gap-1">
                              {col.id === UNASSIGNED ? "Not in any list" : pins.includes(col.id) ? <><Pin size={10} className="text-[#4A5D4E]" /> Pinned</> : "Supplier"}
                            </div>
                            <h3 className="font-serif text-xl text-[#2C312E] mt-0.5 break-words">{col.name}</h3>
                          </div>
                          </div>
                          <div className="flex items-center gap-2">
                            <span
                              className="inline-flex items-center justify-center min-w-[24px] h-6 px-2 rounded-full bg-white text-[11px] font-medium text-[#4A5D4E] border border-[#E5E1DB]"
                              title={col.active !== col.items.length ? `${col.items.length - col.active} already ordered to another supplier` : undefined}
                            >
                              {col.active}{col.active !== col.items.length ? `/${col.items.length}` : ""}
                            </span>
                            {col.id !== UNASSIGNED && (
                              <button
                                data-testid={`pin-column-${col.id}`}
                                onClick={() => togglePin(col.id)}
                                className={`p-1.5 rounded-full hover:bg-white ${pins.includes(col.id) ? "text-[#4A5D4E]" : "text-[#9AA09B]"}`}
                                title={pins.includes(col.id) ? "Unpin" : "Pin — keep this supplier at the front"}
                              >
                                {pins.includes(col.id) ? <PinOff size={14} /> : <Pin size={14} />}
                              </button>
                            )}
                            {col.id !== UNASSIGNED && (
                              <button
                                data-testid={`whatsapp-column-${col.id}`}
                                onClick={() => sendWhatsApp(col)}
                                disabled={col.active === 0}
                                className={`p-1.5 rounded-full hover:bg-white disabled:opacity-30 ${suppliers.find((s) => s.id === col.id)?.phone ? "text-[#1F8F4E]" : "text-[#6B726C]"}`}
                                title={suppliers.find((s) => s.id === col.id)?.phone ? `Send this list to ${col.name} on WhatsApp` : "Send this list on WhatsApp (add the supplier's number in Settings to send it straight to them)"}
                              >
                                <MessageCircle size={14} />
                              </button>
                            )}
                            {col.id !== UNASSIGNED && (
                              <button
                                data-testid={`tally-column-${col.id}`}
                                onClick={() => sendToTally(col)}
                                disabled={col.active === 0}
                                className="p-1.5 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-white disabled:opacity-30"
                                title="Send to Tally as a Purchase Order"
                              >
                                <Send size={14} />
                              </button>
                            )}
                            <button
                              data-testid={`copy-column-${col.id}`}
                              onClick={() => copyText(col.id)}
                              className="p-1.5 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-white"
                              title="Copy this supplier's list for WhatsApp"
                            >
                              <Copy size={14} />
                            </button>
                            <button
                              data-testid={`clear-column-${col.id}`}
                              onClick={() => bulkDelete(
                                col.id,
                                col.id === UNASSIGNED
                                  ? `Delete all ${col.items.length} unassigned item(s)?`
                                  : `Remove all ${col.items.length} item(s) from ${col.name}'s list? Items that are in no other supplier's list will be deleted.`
                              )}
                              disabled={col.items.length === 0}
                              className="p-1.5 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-white disabled:opacity-30"
                              title="Clear this column"
                            >
                              <Trash2 size={14} />
                            </button>
                          </div>
                        </div>
                      </div>
                      <div className="p-3 space-y-2 overflow-y-auto flex-1 min-h-[100px]">
                        {col.items.length === 0 && (
                          <div className="text-xs text-[#6B726C] text-center py-8 opacity-70">
                            <PackageOpen size={20} className="mx-auto mb-2" />
                            No items
                          </div>
                        )}
                        {col.items.map((it, index) => renderCard(it.log, it.sid, index, col))}
                        {provided.placeholder}
                      </div>
                    </div>
                  )}
                </Droppable>
              ))}
            </div>
          </DragDropContext>
        )}
      </div>

      {viewing && <PhotoViewer log={viewing} onClose={() => setViewing(null)} />}
      {editing && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-3xl border border-[#E5E1DB] max-w-md w-full p-8" data-testid="edit-log-dialog"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.defaultPrevented && e.target.tagName === "INPUT") { e.preventDefault(); saveEdit(); } }}>
            <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">Edit entry</div>
            <label className="block mt-6 text-xs text-[#6B726C]">Quantity left</label>
            <QtyInput
              testid="edit-log-quantity"
              value={editing.quantity}
              onChange={(v) => setEditing({ ...editing, quantity: v })}
              className="mt-1 w-full px-4 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
            />
            <label className="block mt-4 text-xs text-[#6B726C]">Medicine name</label>
            <input
              data-testid="edit-log-name"
              value={editing.medicine_name}
              onChange={(e) => setEditing({ ...editing, medicine_name: capFirst(e.target.value) })}
              className="mt-1 w-full px-4 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
            />
            <label className="block mt-4 text-xs text-[#6B726C]">Quantity required (goes in the WhatsApp list)</label>
            <QtyInput
              testid="edit-log-order"
              kind="order"
              value={editing.order_qty}
              onChange={(v) => setEditing({ ...editing, order_qty: v })}
              placeholder="e.g. 10 strips"
              className="mt-1 w-full px-4 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
            />
            <label className="block mt-4 text-xs text-[#6B726C]">Section</label>
            <div className="mt-1 grid grid-cols-2 gap-2" data-testid="edit-log-section">
              {CATEGORIES.map((c) => (
                <button key={c.id} type="button" onClick={() => setEditing({ ...editing, category: c.id })}
                  data-testid={`edit-section-${c.id}`}
                  className="px-3 py-2 rounded-xl text-sm font-medium border-2 transition-colors"
                  style={editing.category === c.id ? { color: "white", backgroundColor: c.color, borderColor: c.color }
                    : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}>
                  {c.label}
                </button>
              ))}
            </div>
            <div className="mt-6 flex justify-end gap-3">
              <button onClick={() => setEditing(null)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#E5E1DB]">Cancel</button>
              <button data-testid="edit-log-save" data-save-shortcut onClick={saveEdit} className="pill-btn px-6 py-2.5 bg-[#4A5D4E] text-white">Save</button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

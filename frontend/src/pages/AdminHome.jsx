import React, { useEffect, useState, useMemo, useCallback, useRef } from "react";
import { seenOf } from "../lib/conflict";
import { Link } from "react-router-dom";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import FindBox from "../components/FindBox";
import { noteEntry, tellAboutNote, sendOrKeep, withPendingChanges } from "../lib/offlineQueue";
import { DragDropContext, Droppable, Draggable } from "@hello-pangea/dnd";
import { toast } from "sonner";
import { Download, Copy, CopyPlus, Trash2, PackageOpen, Pencil, LayoutGrid, List, Plus, Check, Camera, MessageCircle, AlertTriangle, Pin, PinOff, Search, X, ImagePlus, Send, Link2, ChevronDown, ChevronUp, Forward, Eye, EyeOff, MoreHorizontal, MoreVertical } from "lucide-react";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import QtyInput from "../components/QtyInput";
import DateField from "../components/DateField";
import { useLiveRefresh } from "../lib/live";
import { useFeatures } from "../lib/features";
import PhotoViewer from "../components/PhotoViewer";
import Sheet from "../components/Sheet";
import { useQuickAdd } from "../lib/quickAdd";
import TodayCard from "../components/TodayCard";
import SetupChecklist from "../components/SetupChecklist";
import RatesSheet, { BestRate } from "../components/RatesSheet";
import TallyNotice from "../components/TallyNotice";
import SupplierLinkSheet from "../components/SupplierLinkSheet";
import { PasteListButton } from "../components/PasteListDialog";
import ScanVoice from "../components/ScanVoice";
import { takeSpokenQty } from "../lib/voiceParse";
import SupplierMultiPicker from "../components/SupplierMultiPicker";
import SupplierPicker from "../components/SupplierPicker";
import { undoToast } from "../lib/undo";
import { rangeIds } from "../lib/range";
import { checkAlreadyNoted } from "../lib/duplicate";
import { smartMatch } from "../lib/search";
import { shrinkPhoto } from "../lib/photo";
import { whatsappUrl, openExternal, saveDownload } from "../lib/device";
import { askConfirm } from "../components/ConfirmDialog";
import { CATEGORIES, SectionSwitch } from "../lib/categories";
import { tallyKeys, focusField } from "../lib/tally";
import LateNote from "../components/LateNote";
import CompanyInput from "../components/CompanyInput";
import { capFirst } from "../lib/text";
import { editOnDoubleClick } from "../lib/dblclick";
import { useFindParam } from "../lib/findParam";
import { useIsPhone } from "../lib/phone";
import PhoneBoard, { MenuLine, UNASSIGNED } from "../components/PhoneBoard";
import MedName from "../components/MedName";
import { medText } from "../lib/medIndex";
import NameForm from "../components/NameForm";

const SEP = "__"; // draggable id = <logId>__<supplierId | unassigned>

const todayLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

// "Required" box on a card: type how much to order, saved when you leave the box or press Enter
function OrderQty({ log, onSave, testid }) {
  const [v, setV] = useState(log.order_qty || "");
  useEffect(() => { setV(log.order_qty || ""); }, [log.order_qty]);
  return (
    <div className="min-w-0" onMouseDown={(e) => e.stopPropagation()} onTouchStart={(e) => e.stopPropagation()}>
      <label className="block text-[0.6875rem] uppercase tracking-wider font-semibold text-[#0F766E]" htmlFor={testid}>Required</label>
      <QtyInput
        id={testid}
        name="order_qty"
        kind="order"
        testid={testid}
        value={v}
        onChange={setV}
        onBlur={() => onSave(v.trim())}
        onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
        placeholder="add qty"
        className="mt-0.5 w-full px-2 py-1 rounded-lg border border-[#D9E6E3] bg-[#F5FAF9] text-base font-semibold text-[#1A2E2C] placeholder:font-normal placeholder:text-[#A9BAB6] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30 focus:bg-white"
      />
    </div>
  );
}


/**
 * Quick note for the admin (item box + Quantity / Company dialog). Kept in its own component so typing
 * here only redraws this part, not the whole board (much smoother on phones).
 * With `supplier` it is the "Add item" window of that supplier's card: every item goes in that list, and the
 * supplier becomes the medicine's default. The window stays open for the next item.
 */
function AdminQuickAdd({ onSaved, supplier = null, logs = [], onClose }) {
  useQuickAdd(supplier ? () => {} : undefined);
  const inputId = supplier ? "card-medicine-input" : "admin-medicine-input";
  const focusItem = () => setTimeout(() => focusField(document.querySelector(`[data-testid="${inputId}"]`)), 60);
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

  const handleSelect = (m) => { setSelected(m); setName(m.name); setQuantity(takeSpokenQty()); setCompany(m.company || ""); setShowQty(true); };
  // Typed a medicine that isn't in the database yet: note it as typed
  // Esc / Backspace from the Quantity box: back to the item box (its name is still there) to change it
  const backToItem = () => { closeQty(); focusItem(); };
  const addTyped = () => { if (!name.trim()) return; setSelected(null); setQuantity(takeSpokenQty()); setCompany(""); setShowQty(true); };
  const clearItem = () => { setName(""); setSelected(null); setQuantity(""); closeQty(); if (supplier) focusItem(); };
  const submitAdd = async () => {
    if (saving) return;
    setSaving(true);
    try {
      const verdict = await checkAlreadyNoted({ medicineId: selected?.id, name: selected?.name || name.trim(), quantity, isAdmin: true, supplier, logs });
      if (verdict === "cancel") return;
      if (verdict === "updated") {
        toast.success(supplier ? `Now in ${supplier.name}'s list, and saved as its default supplier` : "Quantity changed");
        clearItem(); onSaved();
        return;
      }
      const body = {
        medicine_id: selected?.id || null, medicine_name: selected?.name || name.trim(),
        quantity: quantity.trim(), category: quickCategory || null, urgent: urgentOn && urgent, company: company.trim() || null,
        ...(supplier ? { supplier_id: supplier.id } : {}),
      };
      // Written on this phone first, then sent: no internet, a restart or a closed app loses nothing
      const result = await noteEntry(body, photo ? shrinkPhoto(photo) : null);
      if (result.status === "sent") {
        toast.success(!supplier ? (urgentOn && urgent ? "Added as urgent" : "Added")
          : result.data?.learned ? `Added to ${supplier.name}, now its default supplier` : `Added to ${supplier.name}`);
      }
      tellAboutNote(result);
      clearItem();
      if (result.status === "sent") onSaved();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail), { duration: err.notSaved ? 12000 : undefined });
    }
    finally { setSaving(false); }
  };

  const addTypedButton = name.trim() && !showQty && (
    <button
      data-testid={supplier ? "card-add-new-medicine" : "admin-add-new-medicine"}
      onClick={addTyped}
      className="mt-2 w-full pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59]"
    >
      Not in the list? Add "{name.trim()}"
    </button>
  );

  return (
    <>
      {supplier ? (
        <Sheet open={!showQty} onClose={onClose} title={`Add item to ${supplier.name}`} testid="card-add-sheet">
          {/* Tall enough for the suggestions to open inside the window */}
          <div className="min-h-[26rem]">
            <div className="flex gap-2">
              <div className="flex-1 min-w-0">
                <MedicineAutocomplete value={name} onChange={(v) => { setName(v); setSelected(null); }} onSelect={handleSelect} onEnter={() => addTyped()} testid={inputId} autoFocus />
              </div>
              <div className="flex items-center gap-1.5">
                <ScanVoice onText={setName} onCode={onAdminScan} testid="-card" />
              </div>
            </div>
            {addTypedButton}
            <p className="mt-3 text-sm text-[#5B6F6B]">
              This supplier becomes the medicine's default. If it had another one, that stays as "Also from".
            </p>
          </div>
        </Sheet>
      ) : (
        /* Quick add for admin */
        <div className="mb-3 md:mb-8 max-w-2xl flex flex-col md:block">
          <div className="order-last md:order-none flex items-center gap-2 mt-2 md:mt-0 md:mb-2">
            <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B] hidden md:block flex-1">Quick note</div>
            <PasteListButton onAdded={onSaved} className="max-md:flex-1 max-md:justify-center max-md:min-h-[2.5rem] max-md:!text-sm" />
          </div>
          <div className="flex flex-wrap sm:flex-nowrap gap-2">
            <div className="flex-1 min-w-0" data-main-input>
              <MedicineAutocomplete value={name} onChange={(v) => { setName(v); setSelected(null); }} onSelect={handleSelect} onEnter={() => addTyped()} testid="admin-medicine-input" />
            </div>
            <div className="flex items-center gap-1.5">
              <ScanVoice onText={setName} onCode={onAdminScan} testid="-admin" />
            </div>
            <select
              data-testid="admin-category-select"
              value={quickCategory}
              onChange={(e) => setQuickCategory(e.target.value)}
              className="hidden sm:block w-full sm:w-auto px-3 py-2 sm:py-0 rounded-2xl border border-[#D9E6E3] bg-white text-sm text-[#1A2E2C]"
              title="Section" aria-label="Section"
            >
              <option value="">No section</option>
              {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
            </select>
          </div>
          {addTypedButton}
        </div>
      )}

      {showQty && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/50 px-0 sm:px-4" data-testid="admin-quantity-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8 max-h-[95vh] overflow-y-auto">
            <div className="flex flex-wrap gap-1.5" data-testid="admin-quick-section">
              {CATEGORIES.map((c) => (
                <button key={c.id} type="button" onClick={() => setQuickCategory(quickCategory === c.id ? "" : c.id)}
                  data-testid={`admin-quick-section-${c.id}`}
                  className="px-2.5 py-0.5 rounded-full text-[0.625rem] font-semibold uppercase tracking-wider border"
                  style={quickCategory === c.id ? { color: "white", backgroundColor: c.color, borderColor: c.color }
                    : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}>
                  {c.label}
                </button>
              ))}
            </div>
            <h3 className="font-serif text-3xl mt-2 text-[#1A2E2C] [overflow-wrap:anywhere]">{selected?.name || name}</h3>
            {selected?.company && <div className="text-sm text-[#5B6F6B] mt-1">{selected.company}</div>}
            {supplier && <div className="text-sm font-semibold text-[#0F766E] mt-1 [overflow-wrap:anywhere]" data-testid="card-add-for">For {supplier.name}</div>}
            {!selected && <div className="text-xs text-[#B04A3A] mt-1">New medicine — not in the medicine database yet.</div>}

            {/* Quantity left | Company name (side by side); Tally keys: Enter on, Esc/Backspace back */}
            <div className="mt-5 grid grid-cols-2 gap-2" onKeyDown={tallyKeys({ onSubmit: submitAdd, onBackFromFirst: backToItem })}>
              <div>
                <label htmlFor="admin-qty-left" className="block text-xs uppercase tracking-wider text-[#5B6F6B]">Quantity left</label>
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
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
                />
              </div>
              <div>
                <label htmlFor="admin-item-company" className="block text-xs uppercase tracking-wider text-[#5B6F6B]">Company name</label>
                <CompanyInput
                  id="admin-item-company"
                  name="company_name"
                  testid="admin-company-input"
                  enterKeyHint="go"
                  data-step="2"
                  value={company}
                  onChange={setCompany}
                  placeholder="e.g. Cipla"
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
                />
              </div>
            </div>

            {urgentOn && (
            <button
              type="button"
              data-testid="admin-urgent-toggle"
              onClick={() => setUrgent((v) => !v)}
              className={`mt-4 w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border text-sm font-medium ${urgent ? "bg-[#B04A3A] border-[#B04A3A] text-white" : "border-[#D9E6E3] text-[#B04A3A] hover:bg-[#F7E9E4]"}`}
            >
              <AlertTriangle size={16} /> {urgent ? "URGENT — shown at the top of the list" : "Mark as urgent"}
            </button>
            )}

            <label className="block mt-5 text-xs uppercase tracking-wider text-[#5B6F6B]">Photo (optional)</label>
            <input ref={fileRef} data-testid="admin-photo-input" type="file" accept="image/*" capture="environment"
              className="hidden" onChange={(e) => setPhotoFile(e.target.files?.[0])} />
            {photoPreview ? (
              <div className="mt-2 relative">
                <img src={photoPreview} alt="" className="w-full max-h-56 object-contain rounded-xl border border-[#D9E6E3] bg-[#F5FAF9]" data-testid="admin-photo-preview" />
                <button onClick={() => setPhotoFile(null)} title="Remove photo"
                  className="absolute top-2 right-2 p-1.5 rounded-full bg-white/90 border border-[#D9E6E3]"><X size={14} /></button>
              </div>
            ) : (
              <button data-testid="admin-add-photo-btn" onClick={() => fileRef.current?.click()}
                className="mt-2 w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-dashed border-[#B7CBC7] text-[#0F766E] hover:bg-[#F5FAF9]">
                <ImagePlus size={18} /> Take or attach a photo
              </button>
            )}

            <div className="mt-6 flex justify-end gap-3">
              <button onClick={supplier ? backToItem : closeQty} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button data-testid="admin-submit-quantity" data-save-shortcut onClick={submitAdd} disabled={saving}
                className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#0F766E] text-white disabled:opacity-60">
                <Check size={16} /> {saving ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

// The supplier lists an item is in, as shown here (see lib/conflict.js)
const listsOf = (log) => ({ supplier_ids: (log?.suppliers || []).map((s) => s.id) });

// Edit one item: its own small form, so typing here doesn't redraw the whole board
function EditLogDialog({ initial, onSave, onCancel, onRates }) {
  const [editing, setEditing] = useState(initial);
  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1A2E2C]/50 px-4">
      <div className="bg-white rounded-3xl border border-[#D9E6E3] max-w-md w-full p-8" data-testid="edit-log-dialog"
        onKeyDown={(e) => { if (e.key === "Enter" && !e.defaultPrevented && e.target.tagName === "INPUT") { e.preventDefault(); onSave(editing); } }}>
        <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Edit entry</div>
        <label className="block mt-6 text-xs text-[#5B6F6B]">Quantity left</label>
        <QtyInput
          testid="edit-log-quantity"
          value={editing.quantity}
          onChange={(v) => setEditing((ed) => ({ ...ed, quantity: v }))}
          className="mt-1 w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
        />
        <label className="block mt-4 text-xs text-[#5B6F6B]">Medicine name</label>
        <NameForm testid="edit-log-name" wrapClassName="mt-1" formClassName="py-3 rounded-xl"
          value={editing.medicine_name}
          onChange={(v) => setEditing((ed) => ({ ...ed, medicine_name: v }))}
          className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
        />
        <label className="block mt-4 text-xs text-[#5B6F6B]">Quantity required (goes in the WhatsApp list)</label>
        <QtyInput
          testid="edit-log-order"
          kind="order"
          value={editing.order_qty}
          onChange={(v) => setEditing((ed) => ({ ...ed, order_qty: v }))}
          placeholder="e.g. 10 strips"
          className="mt-1 w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
        />
        <label className="block mt-4 text-xs text-[#5B6F6B]">Section</label>
        <div className="mt-1 grid grid-cols-2 gap-2" data-testid="edit-log-section">
          {CATEGORIES.map((c) => (
            <button key={c.id} type="button" onClick={() => setEditing((ed) => ({ ...ed, category: c.id }))}
              data-testid={`edit-section-${c.id}`}
              className="px-3 py-2 rounded-xl text-sm font-medium border-2 transition-colors"
              style={editing.category === c.id ? { color: "white", backgroundColor: c.color, borderColor: c.color }
                : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}>
              {c.label}
            </button>
          ))}
        </div>
        <div className="mt-6 flex justify-end gap-3">
          <button type="button" data-testid="edit-log-rates" onClick={() => onRates(editing.id)}
            className="pill-btn mr-auto px-4 py-2.5 border border-[#F1DDB0] bg-[#FFF7E6] text-[#7A5310] text-sm">₹ Rates</button>
          <button onClick={onCancel} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
          <button data-testid="edit-log-save" data-save-shortcut onClick={() => onSave(editing)} className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white">Save</button>
        </div>
      </div>
    </div>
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
  const [moreOpen, setMoreOpen] = useState(false); // the "⋯" menu at the top
  // Card whose "add to another supplier" picker is open: "<logId>__<supplierId>"
  const [addingFor, setAddingFor] = useState(null);
  // Card whose "Send to" picker is open: "<logId>__<supplierId>"
  const [sendingFor, setSendingFor] = useState(null);
  const [viewing, setViewing] = useState(null); // log whose photo is open
  const [ratesFor, setRatesFor] = useState(null); // log whose supplier rates are open
  const [addFor, setAddFor] = useState(null); // supplier whose "Add item" window is open
  const closeAddFor = useCallback(() => setAddFor(null), []);
  const isPhone = useIsPhone();
  const [openLists, setOpenLists] = useState({ [UNASSIGNED]: true }); // phones: the one list that is open (and "done:<id>", its ordered part)
  const [linkFor, setLinkFor] = useState(null); // supplier whose link sheet is open
  const [catFilter, setCatFilter] = useState(""); // "" = all categories
  // Suppliers whose "Items that are ordered" part is folded away (remembered on this device)
  const [hideOrdered, setHideOrdered] = useState(() => { try { return JSON.parse(localStorage.getItem("boardHideOrdered") || "[]"); } catch { return []; } });
  const toggleOrderedPart = (id) => setHideOrdered((v) => {
    const next = v.includes(id) ? v.filter((x) => x !== id) : [...v, id];
    try { localStorage.setItem("boardHideOrdered", JSON.stringify(next)); } catch { /* full */ }
    return next;
  });

  // Settings → "Hide ordered items on the board": ticked items leave the lists
  const [hideOrderedItems, setHideOrderedItems] = useState(false);
  // "Hide ordered suppliers": lists where everything is ordered step aside (remembered on this device)
  const [hideDoneSuppliers, setHideDoneSuppliers] = useState(() => localStorage.getItem("boardHideDoneSuppliers") === "1");
  const toggleDoneSuppliers = () => setHideDoneSuppliers((v) => {
    try { localStorage.setItem("boardHideDoneSuppliers", v ? "0" : "1"); } catch { /* full */ }
    return !v;
  });

  // quiet: refresh the lists in place (no "Loading…" over the board)
  const load = useCallback(async (quiet) => {
    if (quiet !== true) setLoading(true);
    try {
      const [sRes, lRes, pRes, bRes] = await Promise.all([
        api.get("/suppliers"),
        api.get("/logs", { params: { date } }),
        api.get("/board/pins").catch(() => ({ data: { ids: [] } })),
        api.get("/board-settings").catch(() => ({ data: {} })),
      ]);
      setSuppliers(sRes.data);
      setLogs(withPendingChanges(lRes.data));
      setPins(pRes.data.ids || []);
      setHideOrderedItems(!!bRes.data.hide_ordered_items);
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
    const onNew = () => { if (date === todayLocal()) api.get("/logs", { params: { date } }).then((r) => setLogs(withPendingChanges(r.data))).catch(() => {}); };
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
  const allColumns = useMemo(() => {
    const map = new Map();
    map.set(UNASSIGNED, { id: UNASSIGNED, name: "Unassigned", items: [] });
    // In a section (e.g. Ethical) only the suppliers that deal in it show (set in the Supplier Database).
    // An item still shows under its own (first) supplier even if that supplier has no section yet,
    // so nothing gets lost.
    const dealsIn = new Map(suppliers.map((s) => [s.id, s.deals_in || []]));
    const outOfSection = (id) => catFilter && !(dealsIn.get(id) || []).includes(catFilter);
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
    // Pinned suppliers stay at the front (after Unassigned), but an empty list stays hidden like any other
    // "Unassigned" always shows first, in every section (even when empty), so new items have a place
    return showAllSuppliers ? all : all.filter((c) => c.id === UNASSIGNED || c.items.length > 0);
  }, [shownLogs, suppliers, showAllSuppliers, pins, boardQ, catFilter, urgentOn]);
  const sectionSupplierCount = useMemo(
    () => (catFilter ? suppliers.filter((s) => (s.deals_in || []).includes(catFilter)).length : suppliers.length),
    [suppliers, catFilter]
  );
  const noSectionSuppliers = useMemo(() => suppliers.filter((s) => !(s.deals_in || []).length).length, [suppliers]);
  const hiddenSupplierCount = boardQ.trim() ? 0 : Math.max(0, sectionSupplierCount - allColumns.filter((c) => c.id !== UNASSIGNED).length);
  // A supplier list where every item is ordered (nothing left to order there)
  const isDoneColumn = (c) => c.id !== UNASSIGNED && c.items.length > 0 && c.items.every((it) => it.log.ordered_supplier_id);
  const doneSupplierCount = allColumns.filter(isDoneColumn).length;
  const pendingSupplierCount = allColumns.filter((c) => c.id !== UNASSIGNED && c.items.some((it) => !it.log.ordered_supplier_id)).length;
  const [findOpen, setFindOpen] = useState(false); // phones: the two find boxes open from a search button
  const columns = hideDoneSuppliers && !boardQ.trim() ? allColumns.filter((c) => !isDoneColumn(c)) : allColumns;

  // "Find item" (like Ctrl+F): which supplier list(s) is a noted item in?
  const [itemQ, setItemQ] = useState("");
  // Opened from the one search box: /admin?find=dolo&date=… or /admin?supplier=…
  useFindParam((v) => { setItemQ(v); setFindOpen(true); });
  useFindParam((v) => setDate(v), "date");
  useFindParam((v) => { setView("board"); setBoardQ(v); setFindOpen(true); }, "supplier");
  // Phones: looking for one supplier opens its list
  const onlyFound = boardQ.trim() ? columns.filter((c) => c.id !== UNASSIGNED) : [];
  const onlyFoundId = onlyFound.length === 1 ? onlyFound[0].id : null;
  useEffect(() => { if (onlyFoundId) setOpenLists({ [onlyFoundId]: true }); }, [onlyFoundId]);
  const foundItems = useMemo(
    () => (itemQ.trim() ? logs.filter((l) => smartMatch(l.medicine_name || "", itemQ) || smartMatch(l.company || "", itemQ)) : []),
    [logs, itemQ]
  );
  const showCard = (l) => {
    setItemQ("");
    setView("board");
    // Phones: open the item's list (and its "Ordered" part) first
    const first = l.suppliers?.[0]?.id || UNASSIGNED;
    setOpenLists({ [first]: true, ...(l.ordered_supplier_id ? { [`done:${first}`]: true } : {}) });
    setTimeout(() => {
      const el = document.querySelector(`[data-testid^="log-card-${l.id}"]`);
      if (!el) {
        toast(l.ordered_supplier_id ? "This item is ordered, so it's hidden on the board right now." : "This item is hidden by a filter on the board.");
        return;
      }
      el.scrollIntoView({ behavior: "smooth", block: "center", inline: "center" });
      el.classList.add("ring-2", "ring-[#C8A24A]");
      setTimeout(() => el.classList.remove("ring-2", "ring-[#C8A24A]"), 2500);
    }, 120);
  };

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
      const { data } = await api.put(`/logs/${logId}/assign`, { supplier_id: to, from_supplier_id: from }, { seen: listsOf(logs.find((l) => l.id === logId)) });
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
      toast.error(err.keptTheirs ? err.response.data.detail : "Failed to move");
      load(true);
    }
  };

  const assign = async (logId, supplierId, remember) => {
    try {
      const { data } = await api.put(`/logs/${logId}/assign`, { supplier_id: supplierId, remember }, { seen: listsOf(logs.find((l) => l.id === logId)) });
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
      const data = await sendOrKeep("put", `/logs/${log.id}/order`, { supplier_id: target }, undefined, { seen: seenOf(log, "ordered_supplier_id") });
      if (data) replaceLog(data);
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
      const data = await sendOrKeep("post", "/logs/order-bulk", { supplier_id: col.id, log_ids: [...ids], ordered });
      if (data) {
        const byId = new Map(data.logs.map((l) => [l.id, l]));
        setLogs((prev) => prev.map((l) => byId.get(l.id) || l));
      }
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
        ? `${medText(log.medicine_name, log.medicine_id)}: remembered — next time it goes to ${supplierName(ids[0])} by itself${ids.length > 1 ? ` (also from ${ids.slice(1).map(supplierName).join(", ")})` : ""}`
        : `Also added to ${names}`, undos, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  // "Send to" on a card (it was in the wrong list): move it from this list to another supplier's,
  // and that supplier becomes the medicine's usual one (the wrong one is forgotten for this medicine)
  const sendTo = async (log, from, to) => {
    setSendingFor(null);
    if (!to || to === from) return;
    const prev = log;
    setLogs((p) => p.map((l) => {
      if (l.id !== log.id) return l;
      const cur = l.suppliers || [];
      const next = (from && cur.some((s) => s.id === from) ? cur.map((s) => (s.id === from ? { id: to, name: supplierName(to) } : s)) : [{ id: to, name: supplierName(to) }])
        .filter((s, i, arr) => arr.findIndex((x) => x.id === s.id) === i);
      return { ...l, suppliers: next };
    }));
    try {
      const { data } = await api.put(`/logs/${log.id}/assign`, { supplier_id: to, from_supplier_id: from, remember: true, forget_from: true }, { seen: listsOf(log) });
      replaceLog(data);
      undoToast(`${medText(log.medicine_name, log.medicine_id)} sent to ${supplierName(to)} — from now on it goes there by itself`, data.undo, () => load(true));
    } catch (err) {
      replaceLog(prev);
      toast.error(formatApiError(err.response?.data?.detail));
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
      undoToast(data.deleted ? `${medText(log.medicine_name, log.medicine_id)} deleted` : `Removed from ${supplierName(sid)}'s list`, data.undo, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  // How much to order: goes into the WhatsApp list for the supplier
  const saveOrderQty = async (log, value) => {
    if ((log.order_qty || "") === value) return;
    replaceLog({ ...log, order_qty: value });
    try {
      const data = await sendOrKeep("put", `/logs/${log.id}`, { order_qty: value }, undefined, { seen: seenOf(log, "order_qty") });
      if (data) replaceLog(data);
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
      const data = await sendOrKeep("put", `/logs/${log.id}`, { category: cat }, undefined, { seen: seenOf(log, "category") });
      if (!data) return; // no internet: kept on this phone
      replaceLog(data);
      if ((data.category || "") !== (cat || "")) {
        const kept = CATEGORIES.find((c) => c.id === data.category)?.label;
        toast.info(`${medText(log.medicine_name, log.medicine_id)} stays in ${kept} — ${data.suppliers?.[0]?.name || "its supplier"} doesn't deal in ${label}. Change "Deals in" in the Supplier Database if needed.`);
      } else undoToast(`${medText(log.medicine_name, log.medicine_id)} moved to ${label}`, data.undo, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load(true);
    }
  };

  const saveEdit = async (editing) => {
    try {
      const change = {
        medicine_name: editing.medicine_name,
        quantity: editing.quantity,
        category: editing.category || "",
        order_qty: editing.order_qty || "",
      };
      const data = await sendOrKeep("put", `/logs/${editing.id}`, change, undefined, { seen: editing.seen });
      if (!data) { setLogs((p) => p.map((l) => (l.id === editing.id ? { ...l, ...change } : l))); setEditing(null); return; }
      replaceLog(data);
      setEditing(null);
      undoToast("Updated", data.undo, () => load(true));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  // No "Are you sure?": Undo puts everything back
  const bulkDelete = async (supplierId = null) => {
    try {
      const params = { date };
      if (supplierId) params.supplier_id = supplierId;
      const { data } = await api.delete(`/logs`, { params });
      undoToast(`${supplierId && supplierId !== UNASSIGNED ? "Removed" : "Deleted"} ${data.deleted} item${data.deleted === 1 ? "" : "s"}`, data.undo, () => load(true), { duration: 15000 });
      load(true);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  const removeLog = async (id) => {
    try {
      const data = await sendOrKeep("delete", `/logs/${id}`, undefined, undefined, { seen: seenOf(logs.find((l) => l.id === id), "medicine_name", "quantity", "category", "order_qty", "ordered_supplier_id") });
      setLogs((p) => p.filter((l) => l.id !== id));
      if (data) undoToast("Deleted", data.undo, () => load(true));
    } catch (err) { toast.error(err.keptTheirs ? err.response.data.detail : "Failed"); load(true); }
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
      if (data.count === 0) { toast(data.ordered ? "Everything here is already ordered — nothing new to send" : "No items to send"); return; }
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
      if (data.count === 0) { toast("Everything here is already ordered — nothing new to send"); return; }
      if (!sup?.phone) toast("Tip: add this supplier's WhatsApp number in the Supplier Database to send it straight to them.", { duration: 6000 });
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

  const openEdit = (log) => setEditing({ seen: seenOf(log, "medicine_name", "quantity", "category", "order_qty"), id: log.id, medicine_name: log.medicine_name, quantity: log.quantity || "", category: log.category || "", order_qty: log.order_qty || "" });
  const iconBtn = "p-2 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-[#EAF3F1]";

  // The parts of an item that computers and phones both show: best rate, who can bring it, the two supplier pickers
  const cardExtras = (log, sid, key, pad = sid ? "ml-8" : "") => {
    const addable = suppliers.filter((s) => !(log.suppliers || []).some((x) => x.id === s.id));
    return (
      <>
        {log.rates && (
          <div className={`mt-2.5 ${pad}`}>
            <BestRate rates={log.rates} onOpen={() => setRatesFor(log)} testid={`rates-${key}`} />
          </div>
        )}
        {log.offers?.length > 0 && (
          <div className={`mt-3 ${pad}`} data-testid={`offers-${key}`}>
            <div className="text-[0.6875rem] uppercase tracking-wider font-semibold text-[#1F8F4E] mb-1">Can bring (told by the supplier)</div>
            <div className="flex flex-wrap gap-1.5">
              {log.offers.map((s) => {
                const listed = (log.suppliers || []).some((x) => x.id === s.id);
                return (
                  <button key={s.id} type="button" disabled={listed} data-testid={`offer-${key}-${s.id}`}
                    onClick={() => addToSupplier(log, s.id)}
                    title={listed ? `Already in ${s.name}'s list` : `Put it in ${s.name}'s list too`}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-[#E3F3E8] border border-[#BFE3CB] text-[0.8125rem] font-medium text-[#1F6B3B] hover:bg-[#1F8F4E] hover:text-white disabled:hover:bg-[#E3F3E8] disabled:hover:text-[#1F6B3B] disabled:cursor-default">
                    {listed ? <Check size={12} /> : <Plus size={12} />} {s.name}
                  </button>
                );
              })}
            </div>
          </div>
        )}
        {log.alt_suppliers?.some((s) => !(log.offers || []).some((o) => o.id === s.id)) && (
          <div className={`mt-3 ${pad}`} data-testid={`alt-suppliers-${key}`}>
            <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B] mb-1">Also available from</div>
            <div className="flex flex-wrap gap-1.5">
              {log.alt_suppliers.filter((s) => !(log.offers || []).some((o) => o.id === s.id)).map((s) => (
                <button
                  key={s.id}
                  data-testid={`add-to-${key}-${s.id}`}
                  onClick={() => addToSupplier(log, s.id)}
                  title={`Also show this item in ${s.name}'s list`}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full border border-[#D9E6E3] bg-[#F5FAF9] text-[0.8125rem] text-[#0F766E] hover:bg-[#0F766E] hover:text-white"
                >
                  <Plus size={12} /> {s.name}
                </button>
              ))}
            </div>
          </div>
        )}
        {sendingFor === key && (
          <div className={`mt-3 ${pad}`} onMouseDown={(e) => e.stopPropagation()} onTouchStart={(e) => e.stopPropagation()}>
            <div className="text-[0.8125rem] text-[#1A2E2C] mb-1">Send to which supplier? It becomes this medicine's usual supplier.</div>
            <SupplierPicker suppliers={suppliers} exclude={sid} autoFocus value=""
              onChange={(id) => sendTo(log, sid, id)} onDismiss={() => setSendingFor(null)}
              testid={`send-select-${key}`} />
          </div>
        )}
        {addingFor === key && (
          <SupplierMultiPicker suppliers={addable} className={`mt-2 ${pad}`}
            onDone={(ids) => addToSupplier(log, ids)} onCancel={() => setAddingFor(null)}
            testid={`add-select-${key}`} />
        )}
      </>
    );
  };

  // One item card. Still to order: big name, Left and Required side by side, readable from a distance.
  // Already ordered: a short, struck-through line (it is in the "Ordered" part of the list).
  const renderCard = (log, sid, index, col = null) => {
    const key = `${log.id}${SEP}${sid || UNASSIGNED}`;
    const orderedHere = !!sid && log.ordered_supplier_id === sid;
    const crossed = !!log.ordered_supplier_id && !orderedHere;
    const done = orderedHere || crossed;
    const otherLists = (log.suppliers || []).filter((s) => s.id !== sid);
    const tick = sid && (
      <label className="pt-1 shrink-0 cursor-pointer" title={orderedHere ? "Ordered to this supplier — click to untick" : crossed ? "Ordered to another supplier" : "Tick when ordered to this supplier"}>
        <input
          type="checkbox"
          data-testid={`order-check-${key}`}
          checked={orderedHere}
          onChange={(e) => {
            const range = col ? rangeIds(e, col.items.map((it) => it.log.id), lastOrderClick, log.id) : null;
            if (range) orderRange(col, range, !orderedHere); else toggleOrdered(log, sid);
          }}
          className="w-5 h-5 accent-[#0F766E] cursor-pointer"
        />
      </label>
    );
    return (
      <Draggable draggableId={key} index={index} key={key}>
        {(prov, snap) => (
          <div
            ref={prov.innerRef}
            {...prov.draggableProps}
            {...prov.dragHandleProps}
            data-testid={`log-card-${key}`}
            onDoubleClick={editOnDoubleClick(() => openEdit(log))}
            title="Double-click to edit"
            className={`kanban-card ${snap.isDragging ? "is-dragging" : ""} ${done ? "is-ordered" : ""}`}
          >
            {done ? (
              <div className="flex items-start gap-3">
                {tick}
                <div className="min-w-0 flex-1">
                  <div data-testid={`item-name-${key}`} className="text-base font-medium leading-snug [overflow-wrap:anywhere] line-through decoration-[#5B6F6B] text-[#5B6F6B]">
                    <MedName name={log.medicine_name} id={log.medicine_id} />
                  </div>
                  <div className="mt-0.5 text-[0.8125rem] text-[#5B6F6B]">
                    {crossed ? (
                      <span data-testid={`ordered-elsewhere-${key}`}>Ordered to {log.ordered_supplier_name || supplierName(log.ordered_supplier_id)}</span>
                    ) : (
                      <span className="inline-flex items-center gap-1 text-[#115E59] font-medium"><Check size={13} /> Ordered{log.ordered_by_name ? ` by ${log.ordered_by_name}` : ""}</span>
                    )}
                    {log.order_qty ? <span> · {log.order_qty}</span> : null}
                  </div>
                </div>
                <button data-testid={`edit-log-${key}`} onClick={() => openEdit(log)} className={iconBtn} title="Edit"><Pencil size={15} /></button>
              </div>
            ) : (
              <>
                <div className="flex items-start gap-3">
                  {tick}
                  <div className="min-w-0 flex-1">
                    {log.urgent && urgentOn ? (
                      <span className="inline-flex items-center gap-1 mb-1 px-2 py-0.5 rounded bg-[#B04A3A] text-white text-[0.6875rem] font-bold uppercase tracking-wider" data-testid={`urgent-${key}`}>
                        <AlertTriangle size={11} /> Urgent
                      </span>
                    ) : null}
                    <div data-testid={`item-name-${key}`} className="text-[1.1875rem] font-semibold leading-snug text-[#1A2E2C] [overflow-wrap:anywhere]">
                      <MedName name={log.medicine_name} id={log.medicine_id} />
                    </div>
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1 mt-1.5">
                      <SectionSwitch id={log.category} onChange={(cat) => changeSection(log, cat)} testid={`-${key}`} />
                      {log.company && <span className="text-sm text-[#5B6F6B]">{log.company}</span>}
                      {log.photo && (
                        <button
                          data-testid={`view-photo-${key}`}
                          onClick={() => setViewing(log)}
                          className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#1A2E2C] text-white text-[0.6875rem] font-semibold uppercase tracking-wider hover:bg-[#0F766E]"
                          title="This item has a photo — click to view"
                        >
                          <Camera size={12} /> Photo
                        </button>
                      )}
                    </div>
                  </div>
                </div>
                <div className={`grid grid-cols-2 gap-3 mt-3 ${sid ? "pl-8" : ""}`}>
                  <div className="min-w-0">
                    <div className="text-[0.6875rem] uppercase tracking-wider font-semibold text-[#5B6F6B]">Left</div>
                    <div className="mt-0.5 py-1 text-base font-semibold text-[#1A2E2C] [overflow-wrap:anywhere]">{log.quantity || "—"}</div>
                  </div>
                  <OrderQty log={log} testid={`order-qty-${key}`} onSave={(v) => saveOrderQty(log, v)} />
                </div>
                {cardExtras(log, sid, key)}
                <div className={`mt-3 pt-2 border-t border-[#D9E6E3]/70 ${sid ? "pl-8" : ""}`}>
                  <div className="text-[0.8125rem] text-[#5B6F6B] leading-snug">
                    by {log.added_by_name}
                    {otherLists.length > 0 && <span className="block">Also in: {otherLists.map((s) => s.name).join(", ")}</span>}
                    <LateNote log={log} />
                  </div>
                  <div className="flex items-center gap-1.5 mt-2">
                    <button data-testid={`send-to-${key}`} onClick={() => { setAddingFor(null); setSendingFor(sendingFor === key ? null : key); }}
                      className={`inline-flex items-center gap-1 whitespace-nowrap shrink-0 px-2.5 py-1.5 rounded-full border text-[0.8125rem] font-medium ${sendingFor === key ? "bg-[#0F766E] border-[#0F766E] text-white" : "border-[#D9E6E3] text-[#0F766E] hover:bg-[#EAF3F1]"}`}
                      title="Wrong supplier? Send it to the right one — that supplier becomes its usual one">
                      <Forward size={15} /> Send to
                    </button>
                    <button data-testid={`add-supplier-${key}`} onClick={() => { setSendingFor(null); setAddingFor(addingFor === key ? null : key); }}
                      className={`inline-flex items-center gap-1 whitespace-nowrap shrink-0 px-2.5 py-1.5 rounded-full border text-[0.8125rem] font-medium ${addingFor === key ? "bg-[#0F766E] border-[#0F766E] text-white" : "border-[#D9E6E3] text-[#0F766E] hover:bg-[#EAF3F1]"}`}
                      title="Also put it in another supplier's list (it stays here too)">
                      <CopyPlus size={15} /> Copy to
                    </button>
                    <span className="flex-1" />
                    <button data-testid={`edit-log-${key}`} onClick={() => openEdit(log)} className={iconBtn} title="Edit">
                      <Pencil size={16} />
                    </button>
                    <button
                      data-testid={`delete-log-${key}`}
                      onClick={() => removeFromList(log, sid)}
                      className="p-2 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"
                      title={sid && otherLists.length ? "Remove from this supplier's list" : "Delete"}
                    >
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        )}
      </Draggable>
    );
  };

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8">
        <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-3 md:gap-6 mb-4 md:mb-8">
          <div className="hidden md:block">
            <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Order board</div>
            <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#1A2E2C]">Today's shortlist</h1>
            <p className="mt-2 text-[#5B6F6B] text-base hidden sm:block">Tick an item when you order it — it moves to "Ordered" and isn't sent on WhatsApp again.</p>
          </div>
          <div className="flex flex-nowrap md:flex-wrap items-center gap-2 sm:gap-3 overflow-x-auto no-scrollbar -mx-3 px-3 sm:mx-0 sm:px-0">
            <DateField value={date} onChange={(v) => v && setDate(v)} testid="date-picker" />
            {isPhone ? (
              <>
                <span className="flex-1" />
                <button type="button" onClick={() => setFindOpen((v) => !v)} aria-label="Find on the board" aria-pressed={findOpen} data-testid="board-find-toggle"
                  className={`w-11 h-11 inline-flex items-center justify-center rounded-full ${findOpen || itemQ || boardQ ? "bg-[#1A2E2C] text-white" : "text-[#5B6F6B]"}`}><Search size={19} /></button>
                <button type="button" onClick={() => setMoreOpen((o) => !o)} aria-label="More" aria-expanded={moreOpen} data-testid="board-more-btn"
                  className={`w-11 h-11 inline-flex items-center justify-center rounded-full text-[#5B6F6B] ${moreOpen ? "bg-[#EAF3F1]" : ""}`}><MoreVertical size={20} /></button>
              </>
            ) : <>
            <button
              data-testid="copy-all-btn"
              onClick={() => copyText()}
              className="pill-btn inline-flex items-center gap-1.5 sm:gap-2 px-3 sm:px-5 py-2.5 border border-[#D9E6E3] bg-white text-sm hover:bg-[#EAF3F1]"
            >
              <Copy size={16} /> <span className="sm:hidden">Copy</span><span className="hidden sm:inline">Copy for WhatsApp</span>
            </button>
            <button
              data-testid="download-pdf-btn"
              onClick={downloadPDF}
              className="pill-btn inline-flex items-center gap-1.5 sm:gap-2 px-3 sm:px-5 py-2.5 bg-[#0F766E] text-white text-sm hover:bg-[#115E59]"
            >
              <Download size={16} /> <span className="sm:hidden">PDF</span><span className="hidden sm:inline">Download PDF</span>
            </button>
            {logs.length > 0 && <button
              data-testid="board-more-btn"
              onClick={() => setMoreOpen((o) => !o)}
              aria-label="More" title="More"
              className={`pill-btn inline-flex items-center px-3 py-2.5 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1] ${moreOpen ? "bg-[#EAF3F1]" : "bg-white"}`}
            >
              <MoreHorizontal size={18} />
            </button>}
            </>}
          </div>
        </div>
        {isPhone && moreOpen && (
          <>
            <div className="fixed inset-0 z-30" onClick={() => setMoreOpen(false)} />
            <div className="relative z-40 h-0">
              <div className="absolute right-0 -top-3 w-64 bg-white rounded-2xl border border-[#D9E6E3] shadow-lg p-1.5" data-testid="board-more-menu" onClick={() => setMoreOpen(false)}>
                <MenuLine icon={Copy} data-testid="copy-all-btn" onClick={() => copyText()}>Copy for WhatsApp</MenuLine>
                <MenuLine icon={Download} data-testid="download-pdf-btn" onClick={downloadPDF}>Download PDF</MenuLine>
                {view === "board"
                  ? <MenuLine icon={List} data-testid="view-tab-list" onClick={() => setView("list")}>Short item list</MenuLine>
                  : <MenuLine icon={LayoutGrid} data-testid="view-tab-board" onClick={() => setView("board")}>Supplier list</MenuLine>}
                {view === "board" && suppliers.length > 0 && (
                  <MenuLine icon={showAllSuppliers ? EyeOff : Eye} data-testid="toggle-all-suppliers" onClick={toggleShowAll}>
                    {showAllSuppliers ? "Hide empty suppliers" : `Show all suppliers${hiddenSupplierCount > 0 ? ` (+${hiddenSupplierCount})` : ""}`}
                  </MenuLine>
                )}
                {view === "board" && (doneSupplierCount > 0 || hideDoneSuppliers) && (
                  <MenuLine icon={hideDoneSuppliers ? Eye : EyeOff} data-testid="toggle-done-suppliers" onClick={toggleDoneSuppliers}>
                    {hideDoneSuppliers ? "Show ordered suppliers" : `Hide ordered suppliers (${doneSupplierCount})`}
                  </MenuLine>
                )}
                <MenuLine icon={Trash2} danger disabled={!logs.length} data-testid="delete-all-btn" onClick={() => bulkDelete()}>{date === todayLocal() ? "Clear today's list" : "Clear this day's list"}{logs.length > 0 && ` (${logs.length})`}</MenuLine>
              </div>
            </div>
          </>
        )}
        {!isPhone && moreOpen && logs.length > 0 && (
          <>
            <div className="fixed inset-0 z-30" onClick={() => setMoreOpen(false)} />
            <div className="relative z-40 -mt-2 mb-4 md:-mt-6 flex md:justify-end">
              <div className="w-full md:w-auto bg-white rounded-2xl border border-[#D9E6E3] shadow-lg p-1.5" data-testid="board-more-menu">
                <button data-testid="delete-all-btn" onClick={() => { setMoreOpen(false); bulkDelete(); }}
                  className="w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-sm text-[#B04A3A] hover:bg-[#F7E9E4] text-left">
                  <Trash2 size={16} /> Delete this day's whole list ({logs.length})
                </button>
              </div>
            </div>
          </>
        )}

        <TallyNotice className="mb-4" />

        <AdminQuickAdd onSaved={() => load(true)} />

        {!loading && <SetupChecklist suppliers={suppliers} className="mb-5 md:mb-6" />}

        {!loading && <TodayCard logs={logs} pendingSuppliers={pendingSupplierCount} urgentOn={urgentOn}
          onShowUrgent={() => setView("list")} className="mb-3 md:mb-6" compact={isPhone} />}

        {/* Section filter: every section (one sideways-scrolling row on phones). In a section only its suppliers show. */}
        {(
        <div className="flex sm:flex-wrap items-center gap-2 mb-4 overflow-x-auto no-scrollbar -mx-3 px-3 sm:mx-0 sm:px-0" data-testid="category-filter">
          <span className="hidden sm:inline text-xs uppercase tracking-[0.2em] text-[#5B6F6B] mr-1">Section</span>
          {[{ id: "", label: "All", color: "var(--chip-all)", bg: "var(--surface-alt)" }, ...CATEGORIES].map((c) => {
            const n = c.id ? logs.filter((l) => l.category === c.id).length : logs.length;
            const on = catFilter === c.id;
            return (
              <button
                key={c.id || "all"}
                data-testid={`filter-${c.id || "all"}`}
                onClick={() => setCatFilter(c.id)}
                className="pill-btn shrink-0 whitespace-nowrap px-3.5 py-1.5 text-sm font-medium border"
                style={on ? { backgroundColor: c.color, color: "white", borderColor: c.color } : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}
              >
                {c.label} <span className="opacity-75">({n})</span>
              </button>
            );
          })}
        </div>
        )}
        {catFilter && view === "board" && noSectionSuppliers > 0 && (
          <p className="-mt-2 mb-4 text-xs text-[#5B6F6B]" data-testid="no-section-note">
            Showing only {CATEGORIES.find((c) => c.id === catFilter)?.label || ""} suppliers. {noSectionSuppliers} supplier{noSectionSuppliers === 1 ? " has" : "s have"} no section yet —{" "}
            <Link to="/admin/suppliers" className="underline text-[#0F766E]">set them in the Supplier Database</Link>.
          </p>
        )}

        {/* View tabs */}
        <div className={`flex flex-wrap gap-2 ${isPhone ? (findOpen || itemQ || boardQ || view === "list" ? "mb-3" : "hidden") : "mb-6"}`} role={isPhone ? undefined : "tablist"}>
          {isPhone && view === "list" && (
            <button type="button" data-testid="back-to-suppliers" onClick={() => setView("board")}
              className="pill-btn inline-flex items-center gap-2 px-4 py-2 text-sm border border-[#D9E6E3] bg-white text-[#0F766E]"><LayoutGrid size={15} /> Back to supplier list</button>
          )}
          {!isPhone && [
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
                view === t.id ? "bg-[#1A2E2C] text-white border-[#1A2E2C]" : "bg-white border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#EAF3F1]"
              }`}
            >
              <t.icon size={15} /> {t.label}
              {t.count !== null && <span className="text-xs opacity-70">({t.count})</span>}
            </button>
          ))}
          {logs.length > 0 && (
            <FindBox value={itemQ} onChange={setItemQ} placeholder="Find item…" testid="board-item-search"
              className={`w-full sm:w-64 sm:ml-auto order-last sm:order-none ${findOpen || itemQ || boardQ ? "" : "hidden md:block"}`} />
          )}
          {view === "board" && suppliers.length > 0 && (
            <FindBox value={boardQ} onChange={setBoardQ} placeholder="Find supplier…" testid="board-supplier-search"
              className={`w-full sm:w-64 order-last sm:order-none ${findOpen || itemQ || boardQ ? "" : "hidden md:block"}`} />
          )}
          {!isPhone && view === "board" && suppliers.length > 0 && !boardQ.trim() && (
            <button
              data-testid="toggle-all-suppliers"
              onClick={toggleShowAll}
              className="pill-btn inline-flex items-center gap-2 px-3 sm:px-4 py-2 text-sm border border-dashed border-[#B7CBC7] text-[#0F766E] bg-white hover:bg-[#EAF3F1]"
              title="Show empty supplier columns too, so you can drag items into them"
            >
              {showAllSuppliers
                ? "Hide empty suppliers"
                : <><span className="sm:hidden">All suppliers{hiddenSupplierCount > 0 ? ` (+${hiddenSupplierCount})` : ""}</span><span className="hidden sm:inline">{`Show all suppliers${hiddenSupplierCount > 0 ? ` (+${hiddenSupplierCount} empty)` : ""}`}</span></>}
            </button>
          )}
          {!isPhone && view === "board" && !boardQ.trim() && (doneSupplierCount > 0 || hideDoneSuppliers) && (
            <button
              data-testid="toggle-done-suppliers"
              onClick={toggleDoneSuppliers}
              aria-pressed={hideDoneSuppliers}
              className={`pill-btn inline-flex items-center gap-2 px-4 py-2 text-sm border ${hideDoneSuppliers ? "bg-[#1A2E2C] text-white border-[#1A2E2C]" : "bg-white border-[#B7CBC7] text-[#0F766E] hover:bg-[#EAF3F1]"}`}
              title="Suppliers whose whole list is ordered step aside, so the ones still pending come forward"
            >
              {hideDoneSuppliers ? <Eye size={15} /> : <EyeOff size={15} />}
              {hideDoneSuppliers ? `Show ordered suppliers${doneSupplierCount ? ` (${doneSupplierCount})` : ""}` : `Hide ordered suppliers (${doneSupplierCount})`}
            </button>
          )}
        </div>

        {itemQ.trim() && !loading && (
          <div className="mb-5 bg-white rounded-2xl border border-[#D9E6E3] overflow-hidden" data-testid="board-item-results">
            <div className="px-4 py-2.5 text-xs uppercase tracking-wider text-[#5B6F6B] bg-[#F5FAF9] border-b border-[#D9E6E3]">
              {foundItems.length ? `Found (${foundItems.length}) — tap to see it on the board` : "Not noted on this day"}
            </div>
            {foundItems.length === 0 && <p className="px-4 py-4 text-sm text-[#5B6F6B]">No item matches “{itemQ.trim()}”.</p>}
            <ul className="divide-y divide-[#D9E6E3]">
              {foundItems.map((l) => (
                <li key={l.id}>
                  <button type="button" onClick={() => showCard(l)} data-testid={`board-found-${l.id}`}
                    className="w-full text-left px-4 py-3 hover:bg-[#F5FAF9]">
                    <div className="text-[1.0625rem] font-medium text-[#1A2E2C] [overflow-wrap:anywhere]"><MedName name={l.medicine_name} id={l.medicine_id} /></div>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5 text-sm">
                      {(l.suppliers || []).length === 0 && <span className="px-2.5 py-0.5 rounded-full bg-[#F7E9E4] text-[#B04A3A]">Not in any supplier list</span>}
                      {(l.suppliers || []).map((sp) => (
                        <span key={sp.id} className={`px-2.5 py-0.5 rounded-full border ${l.ordered_supplier_id === sp.id ? "bg-[#E3F1EF] border-[#0F766E] text-[#115E59]" : "bg-white border-[#D9E6E3] text-[#1A2E2C]"}`}>
                          {l.ordered_supplier_id === sp.id && "✓ "}{sp.name}
                        </span>
                      ))}
                      <span className="text-xs text-[#5B6F6B]">
                        Left: {l.quantity || "—"}{l.order_qty ? ` · Required: ${l.order_qty}` : ""}{l.added_by_name ? ` · by ${l.added_by_name}` : ""}
                      </span>
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}

        {loading ? (
          <div className="flex gap-4 overflow-hidden" aria-label="Loading" data-testid="board-loading">
            {[0, 1, 2].map((i) => (
              <div key={i} className={`w-[320px] shrink-0 rounded-2xl border border-[#D9E6E3] bg-white p-4 ${i ? "hidden sm:block" : ""}`}>
                <div className="skeleton h-4 w-24" /><div className="skeleton h-6 w-40 mt-2" />
                {[0, 1, 2].map((k) => <div key={k} className="skeleton h-24 w-full mt-4" />)}
              </div>
            ))}
          </div>
        ) : view === "list" ? (
          <div className="bg-white rounded-2xl border border-[#D9E6E3] overflow-x-auto" data-testid="short-item-list">
            <table className="w-full text-sm">
              <thead className="bg-[#EAF3F1] text-left text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B]">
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
                  <tr><td colSpan={7} className="px-4 py-10 text-center text-[#5B6F6B]">No items noted on this day.</td></tr>
                )}
                {shownLogs.map((l) => (
                  <tr key={l.id} className="border-t border-[#D9E6E3]" data-testid={`list-row-${l.id}`}
                    onDoubleClick={editOnDoubleClick(() => openEdit(l))}>
                    <td className="px-4 py-3">
                      <div className="font-medium text-[#1A2E2C]"><MedName name={l.medicine_name} id={l.medicine_id} /></div>
                      {l.company && <div className="text-xs text-[#5B6F6B]">{l.company}</div>}
                      <div className="flex items-center gap-1.5 mt-1">
                        <SectionSwitch id={l.category} onChange={(cat) => changeSection(l, cat)} testid={`-list-${l.id}`} />
                        {l.photo && (
                          <button onClick={() => setViewing(l)} className="inline-flex items-center gap-1 text-[0.6875rem] text-[#0F766E] underline" data-testid={`list-photo-${l.id}`}>
                            <Camera size={12} /> Photo
                          </button>
                        )}
                      </div>
                    </td>
                    <td className="px-4 py-3">{l.quantity || "—"}</td>
                    <td className="px-4 py-3">{(l.suppliers || []).length ? l.suppliers.map((s) => s.name).join(", ") : "Unassigned"}</td>
                    <td className="px-4 py-3">
                      {l.ordered_supplier_id
                        ? <span className="inline-flex items-center gap-1 text-[#115E59]"><Check size={13} /> {l.ordered_supplier_name}</span>
                        : <span className="text-[#5B6F6B]">—</span>}
                    </td>
                    <td className="px-4 py-3">{l.added_by_name}</td>
                    <td className="px-4 py-3 whitespace-nowrap">
                      {l.date}
                      {l.created_at && (
                        <span className="text-xs text-[#5B6F6B] ml-1">
                          {new Date(l.noted_at || l.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                        </span>
                      )}
                      <LateNote log={l} />
                    </td>
                    <td className="px-4 py-3 text-right whitespace-nowrap">
                      <button onClick={() => openEdit(l)} className="p-1.5 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-[#EAF3F1]" title="Edit"><Pencil size={14} /></button>
                      <button onClick={() => removeLog(l.id)} className="p-1.5 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]" title="Delete"><Trash2 size={14} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : isPhone ? (
          <PhoneBoard columns={columns} suppliers={suppliers} pins={pins} urgentOn={urgentOn} hideOrderedItems={hideOrderedItems}
            canAdd={date === todayLocal()} open={openLists} setOpen={setOpenLists} sendingFor={sendingFor} addingFor={addingFor}
            extras={(log, sid, key) => cardExtras(log, sid, key, "")}
            a={{
              supplierName, toggleOrdered, toggleColumnOrdered, saveOrderQty, changeSection, openEdit, removeFromList, bulkDelete,
              sendWhatsApp, copyText, sendToTally, togglePin, viewPhoto: setViewing,
              addItem: (c) => setAddFor({ id: c.id, name: c.name }), openLink: (c) => setLinkFor({ id: c.id, name: c.name }),
              closePickers: () => { setSendingFor(null); setAddingFor(null); },
              toggleSend: (key) => { setAddingFor(null); setSendingFor(sendingFor === key ? null : key); },
              toggleAdd: (key) => { setSendingFor(null); setAddingFor(addingFor === key ? null : key); },
            }} />
        ) : (
          <DragDropContext
            // While dragging, every column is drawn (off-screen columns are skipped otherwise, see index.css)
            onBeforeCapture={() => document.documentElement.classList.add("board-dragging")}
            onDragStart={() => { dragging.current = true; }}
            onDragEnd={(r) => { dragging.current = false; document.documentElement.classList.remove("board-dragging"); onDragEnd(r); }}>
            {columns.length === 0 && hideDoneSuppliers && doneSupplierCount > 0 && (
              <div className="py-16 text-center text-[#5B6F6B]" data-testid="all-suppliers-done">
                <div className="font-serif text-2xl text-[#1A2E2C]">Everything is ordered ✓</div>
                <div className="mt-1 text-sm">{doneSupplierCount} supplier{doneSupplierCount === 1 ? "" : "s"} hidden. Tap “Show ordered suppliers” to see them.</div>
              </div>
            )}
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
                      {(() => {
                        const isSup = col.id !== UNASSIGNED;
                        const todo = isSup ? col.items.filter((it) => !it.log.ordered_supplier_id) : col.items;
                        const done = isSup ? col.items.filter((it) => it.log.ordered_supplier_id) : [];
                        const mine = col.items.filter((it) => !it.log.ordered_supplier_id || it.log.ordered_supplier_id === col.id);
                        const ticked = mine.filter((it) => it.log.ordered_supplier_id === col.id).length;
                        const allTicked = mine.length > 0 && ticked === mine.length;
                        const phone = suppliers.find((s) => s.id === col.id)?.phone;
                        const hb = "p-2 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-white disabled:opacity-30";
                        const showDone = !hideOrdered.includes(col.id);
                        return (
                          <>
                            <div className="px-4 pt-3.5 pb-2.5 sticky top-0 bg-[#EAF3F1] rounded-t-2xl z-10 border-b border-[#D9E6E3]/70">
                              <div className="flex items-center justify-between gap-2 text-[0.6875rem] uppercase tracking-[0.2em] text-[#5B6F6B]">
                                <span className="flex items-center gap-1">
                                  {!isSup ? "Not in any list" : pins.includes(col.id) ? <><Pin size={11} className="text-[#0F766E]" /> Pinned</> : "Supplier"}
                                </span>
                                <span className="normal-case tracking-normal text-[0.8125rem]" data-testid={`column-count-${col.id}`}>
                                  <b className="text-[#1A2E2C]">{todo.length}</b> to order{done.length > 0 && <> · {done.length} ordered</>}
                                </span>
                              </div>
                              <h3 className="font-serif text-2xl font-bold leading-tight text-[#1A2E2C] mt-1 [overflow-wrap:anywhere]">{col.name}</h3>
                              <div className="flex items-center gap-1 mt-1.5 -mx-1">
                                {isSup && (
                                  <label className="inline-flex items-center gap-2 px-1 mr-auto text-[0.8125rem] text-[#0F766E] cursor-pointer" title={allTicked ? "Untick all — not ordered" : "Tick every item as ordered to this supplier"}>
                                    <input type="checkbox" data-testid={`select-all-${col.id}`} disabled={!mine.length}
                                      checked={allTicked} ref={(el) => { if (el) el.indeterminate = ticked > 0 && !allTicked; }}
                                      onChange={() => toggleColumnOrdered(col)}
                                      className="w-5 h-5 accent-[#0F766E] cursor-pointer disabled:opacity-30 disabled:cursor-default" />
                                    All ordered
                                  </label>
                                )}
                                {!isSup && <span className="mr-auto" />}
                                {isSup && (
                                  <button data-testid={`whatsapp-column-${col.id}`} onClick={() => sendWhatsApp(col)} disabled={todo.length === 0}
                                    className={`${hb} ${phone ? "!text-[#1F8F4E]" : ""}`}
                                    title={phone ? `Send the items still to order to ${col.name} on WhatsApp` : "Send the items still to order on WhatsApp (add the supplier's number in the Supplier Database to send it straight to them)"}>
                                    <MessageCircle size={17} />
                                  </button>
                                )}
                                {isSup && (
                                  <button data-testid={`link-column-${col.id}`} onClick={() => setLinkFor({ id: col.id, name: col.name })} className={hb}
                                    title="Supplier link: they tick what they can bring, on their own phone">
                                    <Link2 size={17} />
                                  </button>
                                )}
                                <button data-testid={`copy-column-${col.id}`} onClick={() => copyText(col.id)} disabled={todo.length === 0} className={hb}
                                  title="Copy the items still to order, for WhatsApp">
                                  <Copy size={17} />
                                </button>
                                {isSup && (
                                  <button data-testid={`tally-column-${col.id}`} onClick={() => sendToTally(col)} disabled={col.active === 0} className={hb} title="Send to Tally as a Purchase Order">
                                    <Send size={17} />
                                  </button>
                                )}
                                {isSup && (
                                  <button data-testid={`pin-column-${col.id}`} onClick={() => togglePin(col.id)}
                                    className={`${hb} ${pins.includes(col.id) ? "!text-[#0F766E]" : ""}`}
                                    title={pins.includes(col.id) ? "Unpin" : "Pin — keep this supplier at the front"}>
                                    {pins.includes(col.id) ? <PinOff size={17} /> : <Pin size={17} />}
                                  </button>
                                )}
                                <button
                                  data-testid={`clear-column-${col.id}`}
                                  onClick={() => bulkDelete(col.id)}
                                  disabled={col.items.length === 0}
                                  className={`${hb} hover:!text-[#B04A3A]`}
                                  title="Clear this column"
                                >
                                  <Trash2 size={17} />
                                </button>
                              </div>
                              {/* Notes always go on today's board, so an older day has no button */}
                              {isSup && date === todayLocal() && (
                                <button type="button" data-testid={`add-item-${col.id}`} onClick={() => setAddFor({ id: col.id, name: col.name })}
                                  className="mt-2 w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl border border-dashed border-[#B7CBC7] bg-white text-sm font-semibold text-[#0F766E] hover:bg-[#F5FAF9]"
                                  title={`Add an item to ${col.name}`}>
                                  <Plus size={16} /> Add item
                                </button>
                              )}
                            </div>
                            <div className="p-3 space-y-2.5 overflow-y-auto flex-1 min-h-[100px]">
                              {col.items.length === 0 && (
                                <div className="text-sm text-[#5B6F6B] text-center py-8 opacity-70">
                                  <PackageOpen size={22} className="mx-auto mb-2" />
                                  No items
                                </div>
                              )}
                              {isSup && col.items.length > 0 && (
                                <div className="px-1 pt-0.5 text-xs uppercase tracking-[0.2em] font-semibold text-[#0F766E]" data-testid={`to-order-head-${col.id}`}>
                                  Items to be ordered ({todo.length})
                                </div>
                              )}
                              {isSup && col.items.length > 0 && todo.length === 0 && (
                                <div className="px-1 text-sm text-[#5B6F6B]">Everything here is ordered ✓</div>
                              )}
                              {todo.map((it, index) => renderCard(it.log, it.sid, index, col))}
                              {done.length > 0 && !hideOrderedItems && (
                                <button type="button" onClick={() => toggleOrderedPart(col.id)} data-testid={`ordered-head-${col.id}`}
                                  className="w-full flex items-center gap-2 px-1 pt-3 text-xs uppercase tracking-[0.2em] font-semibold text-[#5B6F6B] hover:text-[#1A2E2C]">
                                  <span className="flex-1 border-t border-[#CADCD8]" />
                                  Items that are ordered ({done.length}) {showDone ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                                  <span className="flex-1 border-t border-[#CADCD8]" />
                                </button>
                              )}
                              {showDone && !hideOrderedItems && done.map((it, i) => renderCard(it.log, it.sid, todo.length + i, col))}
                              {provided.placeholder}
                            </div>
                          </>
                        );
                      })()}
                    </div>
                  )}
                </Droppable>
              ))}
            </div>
          </DragDropContext>
        )}
      </div>

      <RatesSheet item={ratesFor} suppliers={suppliers} listed={(ratesFor?.suppliers || []).map((x) => x.id)}
        onClose={() => setRatesFor(null)} onChanged={() => load(true)}
        onAddToList={async (sid) => { await addToSupplier(ratesFor, sid); setRatesFor((l) => l && { ...l, suppliers: [...(l.suppliers || []), { id: sid }] }); }} />
      {addFor && <AdminQuickAdd key={addFor.id} supplier={addFor} logs={logs} onSaved={() => load(true)} onClose={closeAddFor} />}
      <SupplierLinkSheet supplier={linkFor} phone={suppliers.find((x) => x.id === linkFor?.id)?.phone} onClose={() => setLinkFor(null)} />
      {viewing && <PhotoViewer log={viewing} onClose={() => setViewing(null)} canDelete onDeleted={() => load(true)} />}
      {editing && <EditLogDialog initial={editing} onSave={saveEdit} onCancel={() => setEditing(null)}
        onRates={(id) => { const l = logs.find((x) => x.id === id); setEditing(null); if (l) setRatesFor(l); }} />}
    </AppShell>
  );
}

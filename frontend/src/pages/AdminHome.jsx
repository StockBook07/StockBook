import React, { useEffect, useState, useMemo, useCallback } from "react";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import { DragDropContext, Droppable, Draggable } from "@hello-pangea/dnd";
import { toast } from "sonner";
import { Download, Copy, CopyPlus, Calendar, Trash2, PackageOpen, Pencil, LayoutGrid, List, HelpCircle, Plus, Check, Camera, MessageCircle, AlertTriangle } from "lucide-react";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import PhotoViewer from "../components/PhotoViewer";
import ScanVoice from "../components/ScanVoice";
import SupplierPicker from "../components/SupplierPicker";
import { whatsappUrl, openExternal } from "../lib/device";
import { CATEGORIES, SectionSwitch } from "../lib/categories";

const UNASSIGNED = "unassigned";
const SEP = "__"; // draggable id = <logId>__<supplierId | unassigned>

const todayLocal = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export default function AdminHome() {
  const [suppliers, setSuppliers] = useState([]);
  const [logs, setLogs] = useState([]);
  const [date, setDate] = useState(todayLocal);
  const [loading, setLoading] = useState(true);

  // Admin quick add
  const [name, setName] = useState("");
  const [selected, setSelected] = useState(null);
  const [quantity, setQuantity] = useState("");
  const [showQty, setShowQty] = useState(false);

  // Views from the spec: Supplier list (board) / Short item list / Unclassified item list
  const [view, setView] = useState("board");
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
  // Pending supplier choice per unclassified row: { [logId]: { supplierId, remember } }
  const [classify, setClassify] = useState({});
  // Card whose "add to another supplier" picker is open: "<logId>__<supplierId>"
  const [addingFor, setAddingFor] = useState(null);
  const [viewing, setViewing] = useState(null); // log whose photo is open
  const [catFilter, setCatFilter] = useState(""); // "" = all categories
  const [quickCategory, setQuickCategory] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [sRes, lRes] = await Promise.all([
        api.get("/suppliers"),
        api.get("/logs", { params: { date } }),
      ]);
      setSuppliers(sRes.data);
      setLogs(lRes.data);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally { setLoading(false); }
  }, [date]);

  useEffect(() => { load(); }, [load]);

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
    suppliers.forEach((s) => map.set(s.id, { id: s.id, name: s.name, items: [] }));
    shownLogs.forEach((l) => {
      const lists = l.suppliers || [];
      if (lists.length === 0) map.get(UNASSIGNED).items.push({ log: l, sid: null });
      lists.forEach((s) => {
        if (!map.has(s.id)) map.set(s.id, { id: s.id, name: s.name, items: [] });
        map.get(s.id).items.push({ log: l, sid: s.id });
      });
    });
    const all = Array.from(map.values());
    all.forEach((c) => {
      // Items already ordered to another supplier sink to the bottom of the list
      const crossed = (it) => (it.log.ordered_supplier_id && it.log.ordered_supplier_id !== it.sid ? 1 : 0);
      // Urgent items first
      c.items.sort((a, b) => crossed(a) - crossed(b) || (b.log.urgent || 0) - (a.log.urgent || 0));
      c.active = c.items.filter((it) => !crossed(it)).length;
    });
    return showAllSuppliers ? all : all.filter((c) => c.id === UNASSIGNED || c.items.length > 0);
  }, [shownLogs, suppliers, showAllSuppliers]);
  const hiddenSupplierCount = suppliers.length + 1 - columns.length;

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
        toast.success(`${data.medicine_name}: remembered — next time it goes to ${supplierName(to)} by itself`);
      } else if (!from && to) {
        toast.success(`Moved to ${supplierName(to)} for today`, {
          action: { label: "Always use this supplier", onClick: () => assign(logId, to, true) },
        });
      }
    } catch (err) {
      toast.error("Failed to move");
      load();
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
      load();
    }
  };

  const addToSupplier = async (log, supplierId) => {
    setAddingFor(null);
    if (!supplierId) return;
    try {
      const { data } = await api.post(`/logs/${log.id}/suppliers`, { supplier_id: supplierId });
      replaceLog(data);
      toast.success(data.learned
        ? `${data.medicine_name}: remembered — next time it goes to ${supplierName(supplierId)} by itself`
        : `Also added to ${supplierName(supplierId)}'s list`);
    } catch (err) {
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
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  // Wrong section (e.g. noted under Ethical but it is Generic): move it
  const changeSection = async (log, cat) => {
    const label = CATEGORIES.find((c) => c.id === cat)?.label || "no section";
    replaceLog({ ...log, category: cat });
    try {
      const { data } = await api.put(`/logs/${log.id}`, { category: cat });
      replaceLog(data);
      toast.success(`${log.medicine_name} moved to ${label}`);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      load();
    }
  };

  const saveEdit = async () => {
    try {
      const { data } = await api.put(`/logs/${editing.id}`, {
        medicine_name: editing.medicine_name,
        quantity: editing.quantity,
        category: editing.category || "",
      });
      replaceLog(data);
      setEditing(null);
      toast.success("Updated");
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  const bulkDelete = async (supplierId = null, message = "Delete all items for this day? This cannot be undone.") => {
    if (!window.confirm(message)) return;
    try {
      const params = { date };
      if (supplierId) params.supplier_id = supplierId;
      const { data } = await api.delete(`/logs`, { params });
      toast.success(`${supplierId && supplierId !== UNASSIGNED ? "Removed" : "Deleted"} ${data.deleted} item${data.deleted === 1 ? "" : "s"}`);
      load();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };

  const unassignedLogs = shownLogs.filter((l) => !(l.suppliers || []).length);

  const removeLog = async (id) => {
    try { await api.delete(`/logs/${id}`); setLogs((p) => p.filter((l) => l.id !== id)); }
    catch { toast.error("Failed"); }
  };

  const downloadPDF = async () => {
    try {
      const res = await api.get(`/logs/export/pdf`, { params: { date }, responseType: "blob" });
      if (window.StockbookAndroid) {
        // Android app: hand the PDF to the phone so it opens in a PDF viewer / can be shared
        const b64 = await new Promise((resolve, reject) => {
          const r = new FileReader();
          r.onload = () => resolve(String(r.result).split(",")[1]);
          r.onerror = reject;
          r.readAsDataURL(res.data);
        });
        window.StockbookAndroid.saveFile(b64, `order-list-${date}.pdf`, "application/pdf");
        return;
      }
      const url = window.URL.createObjectURL(new Blob([res.data], { type: "application/pdf" }));
      const a = document.createElement("a");
      a.href = url; a.download = `order-list-${date}.pdf`; a.click();
      window.URL.revokeObjectURL(url);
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

  const onAdminScan = async (code) => {
    try {
      const { data } = await api.get(`/barcodes/${encodeURIComponent(code)}`);
      handleSelect({ id: data.medicine_id, name: data.medicine_name });
    } catch { toast("New barcode — type the medicine name"); }
  };

  const handleSelect = (m) => { setSelected(m); setName(m.name); setQuantity(""); setShowQty(true); };
  const submitAdd = async () => {
    try {
      await api.post("/logs", {
        medicine_id: selected?.id || null, medicine_name: selected?.name || name,
        quantity: quantity.trim(), category: quickCategory || null,
      });
      toast.success("Added");
      setName(""); setSelected(null); setQuantity(""); setShowQty(false);
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const renderCard = (log, sid, index) => {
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
            className={`kanban-card ${snap.isDragging ? "is-dragging" : ""} ${crossed ? "bg-[#F6F5F2]" : ""} ${orderedHere ? "ring-1 ring-[#4A5D4E]/40" : ""}`}
          >
            <div className="flex items-start gap-2.5">
              {sid && (
                <label className="pt-0.5 cursor-pointer" title={orderedHere ? "Ordered to this supplier — click to untick" : "Tick when ordered to this supplier"}>
                  <input
                    type="checkbox"
                    data-testid={`order-check-${key}`}
                    checked={orderedHere}
                    onChange={() => toggleOrdered(log, sid)}
                    className="w-[18px] h-[18px] accent-[#4A5D4E] cursor-pointer"
                  />
                </label>
              )}
              <div className="min-w-0 flex-1">
                <div
                  data-testid={`item-name-${key}`}
                  className={`font-medium text-[15px] leading-snug ${crossed ? "line-through text-[#A3A8A4] decoration-[#8A908B]" : "text-[#2C312E]"}`}
                >
                  {log.urgent ? <span className="inline-flex items-center gap-0.5 mr-1.5 px-1.5 py-0.5 rounded bg-[#B04A3A] text-white text-[9px] font-bold uppercase tracking-wider align-middle no-underline" data-testid={`urgent-${key}`}><AlertTriangle size={9} /> Urgent</span> : null}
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
                  <SupplierPicker suppliers={addable} value="" autoFocus className="mt-2"
                    onChange={(id) => addToSupplier(log, id)} onDismiss={() => setAddingFor(null)}
                    placeholder="Add to supplier…" testid={`add-select-${key}`} />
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
                  onClick={() => setEditing({ id: log.id, medicine_name: log.medicine_name, quantity: log.quantity || "", category: log.category || "" })}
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
            <div className="relative">
              <Calendar size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#6B726C] pointer-events-none" />
              <input
                data-testid="date-picker"
                type="date"
                value={date}
                onChange={(e) => setDate(e.target.value)}
                className="pl-9 pr-4 py-2.5 rounded-full bg-white border border-[#E5E1DB] text-sm focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
              />
            </div>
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

        {/* Quick add for admin */}
        <div className="mb-8 max-w-2xl">
          <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C] mb-2">Quick note</div>
          <div className="flex gap-2">
            <div className="flex-1">
              <MedicineAutocomplete value={name} onChange={setName} onSelect={handleSelect} testid="admin-medicine-input" />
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
        </div>

        {/* Section filter */}
        <div className="flex flex-wrap items-center gap-2 mb-4" data-testid="category-filter">
          <span className="text-xs uppercase tracking-[0.2em] text-[#6B726C] mr-1">Section</span>
          {[{ id: "", label: "All", color: "#2C312E", bg: "#F2EFEB" }, ...CATEGORIES].map((c) => {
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
            { id: "unclassified", label: "Unclassified items", icon: HelpCircle, count: unassignedLogs.length },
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
            <button
              data-testid="toggle-all-suppliers"
              onClick={toggleShowAll}
              className="pill-btn ml-auto inline-flex items-center gap-2 px-4 py-2 text-sm border border-dashed border-[#C9C3BA] text-[#4A5D4E] bg-white hover:bg-[#F2EFEB]"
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
                  <tr key={l.id} className="border-t border-[#E5E1DB]" data-testid={`list-row-${l.id}`}>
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
                      <button onClick={() => setEditing({ id: l.id, medicine_name: l.medicine_name, quantity: l.quantity || "", category: l.category || "" })} className="p-1.5 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-[#F2EFEB]" title="Edit"><Pencil size={14} /></button>
                      <button onClick={() => removeLog(l.id)} className="p-1.5 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-[#F7E9E4]" title="Delete"><Trash2 size={14} /></button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : view === "unclassified" ? (
          <div className="bg-white rounded-2xl border border-[#E5E1DB] overflow-x-auto" data-testid="unclassified-list">
            <table className="w-full text-sm">
              <thead className="bg-[#F2EFEB] text-left text-[11px] uppercase tracking-wider text-[#6B726C]">
                <tr>
                  <th className="px-4 py-3">Item name</th>
                  <th className="px-4 py-3">Quantity left</th>
                  <th className="px-4 py-3">Added by</th>
                  <th className="px-4 py-3">Choose supplier</th>
                  <th className="px-4 py-3"></th>
                </tr>
              </thead>
              <tbody>
                {unassignedLogs.length === 0 && (
                  <tr><td colSpan={5} className="px-4 py-10 text-center text-[#6B726C]">Nothing unclassified — every item has a supplier.</td></tr>
                )}
                {unassignedLogs.map((l) => {
                  const c = classify[l.id] || { supplierId: "", remember: true };
                  const setC = (patch) => setClassify((p) => ({ ...p, [l.id]: { ...c, ...patch } }));
                  return (
                    <tr key={l.id} className="border-t border-[#E5E1DB]" data-testid={`unclassified-row-${l.id}`}>
                      <td className="px-4 py-3">
                        <div className="font-medium text-[#2C312E]">{l.medicine_name}</div>
                        {!l.medicine_id && <div className="text-[11px] text-[#B04A3A]">Not in medicine database</div>}
                        <div className="flex items-center gap-1.5 mt-1">
                          <SectionSwitch id={l.category} onChange={(cat) => changeSection(l, cat)} testid={`-unc-${l.id}`} />
                          {l.photo && (
                            <button
                              onClick={() => setViewing(l)}
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-[#2C312E] text-white text-[10px] font-semibold uppercase tracking-wider"
                              data-testid={`unclassified-photo-${l.id}`}
                            >
                              <Camera size={11} /> Photo
                            </button>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">{l.quantity || "—"}</td>
                      <td className="px-4 py-3">{l.added_by_name}</td>
                      <td className="px-4 py-3">
                        <SupplierPicker suppliers={suppliers} value={c.supplierId}
                          onChange={(id) => setC({ supplierId: id || "" })} placeholder="Search supplier…"
                          testid={`classify-select-${l.id}`} className="inline-block w-56 align-middle" />
                        <label className="ml-3 inline-flex items-center gap-1.5 text-xs text-[#6B726C]">
                          <input type="checkbox" checked={c.remember} onChange={(e) => setC({ remember: e.target.checked })} />
                          Remember for next time
                        </label>
                      </td>
                      <td className="px-4 py-3 text-right whitespace-nowrap">
                        <button
                          data-testid={`classify-save-${l.id}`}
                          disabled={!c.supplierId}
                          onClick={() => assign(l.id, c.supplierId, c.remember)}
                          className="pill-btn px-4 py-1.5 bg-[#4A5D4E] text-white text-xs disabled:opacity-40"
                        >
                          Assign
                        </button>
                        <button onClick={() => removeLog(l.id)} className="ml-1 p-1.5 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-[#F7E9E4]" title="Delete"><Trash2 size={14} /></button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <DragDropContext onDragEnd={onDragEnd}>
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
                          <div>
                            <div className="text-[10px] uppercase tracking-[0.25em] text-[#6B726C]">Supplier</div>
                            <h3 className="font-serif text-xl text-[#2C312E] mt-0.5">{col.name}</h3>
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
                                data-testid={`whatsapp-column-${col.id}`}
                                onClick={() => sendWhatsApp(col)}
                                disabled={col.active === 0}
                                className={`p-1.5 rounded-full hover:bg-white disabled:opacity-30 ${suppliers.find((s) => s.id === col.id)?.phone ? "text-[#1F8F4E]" : "text-[#6B726C]"}`}
                                title={suppliers.find((s) => s.id === col.id)?.phone ? `Send this list to ${col.name} on WhatsApp` : "Send this list on WhatsApp (add the supplier's number in Settings to send it straight to them)"}
                              >
                                <MessageCircle size={14} />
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
                                  ? `Delete all ${col.items.length} unassigned item(s)? This cannot be undone.`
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
                        {col.items.map((it, index) => renderCard(it.log, it.sid, index))}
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

      {showQty && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-3xl border border-[#E5E1DB] max-w-md w-full p-8">
            <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">Quantity left</div>
            <h3 className="font-serif text-3xl mt-1 text-[#2C312E]">{selected?.name || name}</h3>
            {selected?.company && <div className="text-sm text-[#6B726C] mt-1">{selected.company}</div>}
            <input
              data-testid="admin-quantity-input"
              autoFocus
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              placeholder="e.g. 3 strips"
              className="mt-6 w-full px-4 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
            />
            <div className="mt-6 flex justify-end gap-3">
              <button onClick={() => setShowQty(false)} className="pill-btn px-5 py-2.5 border border-[#E5E1DB]">Cancel</button>
              <button data-testid="admin-submit-quantity" onClick={submitAdd} className="pill-btn px-6 py-2.5 bg-[#4A5D4E] text-white">Save</button>
            </div>
          </div>
        </div>
      )}
      {viewing && <PhotoViewer log={viewing} onClose={() => setViewing(null)} />}
      {editing && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-3xl border border-[#E5E1DB] max-w-md w-full p-8" data-testid="edit-log-dialog">
            <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">Edit entry</div>
            <label className="block mt-6 text-xs text-[#6B726C]">Medicine name</label>
            <input
              data-testid="edit-log-name"
              value={editing.medicine_name}
              onChange={(e) => setEditing({ ...editing, medicine_name: e.target.value })}
              className="mt-1 w-full px-4 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
            />
            <label className="block mt-4 text-xs text-[#6B726C]">Quantity left</label>
            <input
              data-testid="edit-log-quantity"
              value={editing.quantity}
              onChange={(e) => setEditing({ ...editing, quantity: e.target.value })}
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
              <button onClick={() => setEditing(null)} className="pill-btn px-5 py-2.5 border border-[#E5E1DB]">Cancel</button>
              <button data-testid="edit-log-save" onClick={saveEdit} className="pill-btn px-6 py-2.5 bg-[#4A5D4E] text-white">Save</button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

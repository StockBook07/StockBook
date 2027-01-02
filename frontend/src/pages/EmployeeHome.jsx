import React, { useEffect, useState, useCallback, useRef } from "react";
import AppShell from "../components/AppShell";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import QtyInput from "../components/QtyInput";
import { seenOf } from "../lib/conflict";
import { tallyKeys, focusField } from "../lib/tally";
import { useLiveRefresh } from "../lib/live";
import { useFeatures } from "../lib/features";
import PhotoViewer from "../components/PhotoViewer";
import { useQuickAdd } from "../lib/quickAdd";
import { PasteListButton } from "../components/PasteListDialog";
import ScanVoice from "../components/ScanVoice";
import StaffGuide, { useFirstDayGuide } from "../components/StaffGuide";
import { takeSpokenQty } from "../lib/voiceParse";
import { noteEntry, tellAboutNote, pendingNotes, sendOrKeep, withPendingChanges } from "../lib/offlineQueue";
import { api, formatApiError } from "../lib/api";
import { CATEGORIES, categoryById } from "../lib/categories";
import { shrinkPhoto } from "../lib/photo";
import { toast } from "sonner";
import { quickUndoToast } from "../lib/undo";
import { checkAlreadyNoted } from "../lib/duplicate";
import { Check, Trash2, PackageOpen, Camera, ImagePlus, X, AlertTriangle, CloudOff, Pencil, Search } from "lucide-react";
import { smartMatch } from "../lib/search";
import CompanyInput from "../components/CompanyInput";
import Substitutes from "../components/Substitutes";
import { editOnDoubleClick } from "../lib/dblclick";
import { useFindParam } from "../lib/findParam";
import MedName from "../components/MedName";

// One section of the employee screen: Ethical / Generic / Ayurvedic / Veterinary / Homeopathic / Surgical / Milk & Cereals
function CategoryColumn({ cat, logs, waiting, onPick, onRemove, onViewPhoto, onScan, onToggleUrgent, onEdit, backTo }) {
  const [name, setName] = useState("");
  // Esc / Backspace from the Quantity box: back here with the item's name, to change it
  useEffect(() => {
    if (!backTo || backTo.category !== cat.id) return;
    setName(backTo.name);
    setTimeout(() => focusField(document.querySelector(`[data-testid="employee-medicine-input-${cat.id}"]`)), 60);
  }, [backTo, cat.id]);
  const { urgent: urgentOn } = useFeatures();
  return (
    <section className="bg-white rounded-2xl border border-[#D9E6E3] flex flex-col min-h-[360px]" data-testid={`category-column-${cat.id}`}>
      <header className="px-4 py-3 rounded-t-2xl flex items-center justify-between" style={{ backgroundColor: cat.bg }}>
        <h2 className="font-serif text-2xl" style={{ color: cat.color }}>{cat.label}</h2>
        <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-white/70" style={{ color: cat.color }} data-testid={`category-count-${cat.id}`}>{logs.length + waiting.length}</span>
      </header>
      <div className="p-3 space-y-2">
        <div className="flex items-center gap-1.5">
          <div className="flex-1 min-w-0" data-main-input>
            <MedicineAutocomplete
              value={name}
              onChange={setName}
              onSelect={(m) => { onPick(cat.id, m, m.name); setName(""); }}
              onEnter={(typed) => { onPick(cat.id, null, typed); setName(""); }}
              testid={`employee-medicine-input-${cat.id}`}
              placeholder={`Add ${cat.label.toLowerCase()} medicine…`}
              compact
            />
          </div>
          <ScanVoice onText={setName} onCode={(code) => onScan(cat.id, code)} size={15} testid={`-${cat.id}`} />
        </div>
        {name.trim() && (
          <button
            data-testid={`add-new-medicine-btn-${cat.id}`}
            onClick={() => { onPick(cat.id, null, name.trim()); setName(""); }}
            className="w-full pill-btn px-4 py-2 text-white text-sm"
            style={{ backgroundColor: cat.color }}
          >
            Not in the list? Add "{name.trim()}"
          </button>
        )}
      </div>
      <ul className="px-3 pb-3 space-y-2 flex-1" data-testid={`employee-logs-${cat.id}`}>
        {waiting.map((w, i) => (
          <li key={`w${i}`} data-testid="waiting-log" className="flex items-center justify-between gap-2 border border-dashed border-[#B7CBC7] rounded-xl px-3 py-2.5 bg-[#F5FAF9]">
            <div className="min-w-0">
              <div className="font-medium text-[#1A2E2C] text-sm leading-snug break-words"><MedName name={w.body.medicine_name} id={w.body.medicine_id} /></div>
              <div className="text-xs text-[#5B6F6B] mt-0.5">Qty left: {w.body.quantity || "—"}{w.photo_lost ? " · photo not saved" : ""}</div>
            </div>
            <span className="inline-flex items-center gap-1 text-[0.625rem] text-[#8A6D3B] shrink-0" title="Saved on this phone. It will be sent when the internet is back.">
              <CloudOff size={13} /> Waiting
            </span>
          </li>
        ))}
        {logs.length === 0 && waiting.length === 0 && (
          <li className="text-xs text-[#5B6F6B] text-center py-6 opacity-70">
            <PackageOpen size={18} className="mx-auto mb-1" /> Nothing noted yet
          </li>
        )}
        {logs.map((l) => (
          <li key={l.id} id={`log-${l.id}`} data-testid={`log-${l.id}`} onDoubleClick={editOnDoubleClick(() => onEdit(l))} className="flex items-center justify-between gap-2 border border-[#D9E6E3] rounded-xl px-3 py-2.5">
            <div className="min-w-0">
              <div className="font-medium text-[#1A2E2C] text-sm leading-snug break-words">
                {l.urgent && urgentOn ? <span className="inline-block mr-1.5 px-1.5 py-0.5 rounded bg-[#B04A3A] text-white text-[0.5625rem] font-bold uppercase tracking-wider align-middle">Urgent</span> : null}
                <MedName name={l.medicine_name} id={l.medicine_id} />
              </div>
              <div className="text-xs text-[#5B6F6B] mt-0.5">
                Qty left: <span className="text-[#1A2E2C]">{l.quantity || "—"}</span>
                {l.order_qty && <> · Required: <span className="text-[#1A2E2C] font-medium" data-testid={`required-${l.id}`}>{l.order_qty}</span></>}
              </div>
            </div>
            <div className="flex items-center shrink-0">
              {urgentOn && <button
                data-testid={`urgent-log-${l.id}`}
                onClick={() => onToggleUrgent(l)}
                className={`p-2 rounded-full hover:bg-[#F7E9E4] ${l.urgent ? "text-[#B04A3A]" : "text-[#B7CBC7]"}`}
                title={l.urgent ? "Urgent — tap to make it normal" : "Mark as urgent"}
              >
                <AlertTriangle size={15} />
              </button>}
              {l.photo && (
                <button
                  data-testid={`view-photo-${l.id}`}
                  onClick={() => onViewPhoto(l)}
                  className="p-2 rounded-full text-[#0F766E] hover:bg-[#EAF3F1]"
                  title="View photo"
                >
                  <Camera size={15} />
                </button>
              )}
              <button
                data-testid={`edit-log-${l.id}`}
                onClick={() => onEdit(l)}
                className="p-2 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-[#EAF3F1]"
                title="Edit"
              >
                <Pencil size={15} />
              </button>
              <button
                data-testid={`delete-log-${l.id}`}
                onClick={() => onRemove(l.id)}
                className="p-2 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"
                title="Delete"
              >
                <Trash2 size={15} />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function EmployeeHome() {
  useQuickAdd();
  const [guideOpen, closeGuide] = useFirstDayGuide(); // first day on this phone: a few simple screens
  const [logs, setLogs] = useState([]);
  const [tab, setTab] = useState(CATEGORIES[0].id); // which section shows on phones
  // Quantity dialog: { category, medicine (from suggestions or null), name }
  const [entry, setEntry] = useState(null);
  const [quantity, setQuantity] = useState("");
  const [required, setRequired] = useState(""); // quantity required: the admin sees it in the card's Order box
  const [photo, setPhoto] = useState(null); // File
  const [photoPreview, setPhotoPreview] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [viewing, setViewing] = useState(null);
  const [urgent, setUrgent] = useState(false);
  const [company, setCompany] = useState(""); // company name typed with the item
  const { urgent: urgentOn } = useFeatures();
  const [waiting, setWaiting] = useState(pendingNotes);
  const fileRef = useRef(null);
  const [editing, setEditing] = useState(null); // { id, medicine_name, quantity, category }
  const [savingEdit, setSavingEdit] = useState(false);
  const saveEdit = async () => {
    if (!editing.medicine_name.trim()) { toast.error("Type the medicine name"); return; }
    setSavingEdit(true);
    try {
      const change = {
        medicine_name: editing.medicine_name.trim(), quantity: editing.quantity, category: editing.category,
        order_qty: (editing.order_qty || "").trim(),
      };
      const data = await sendOrKeep("put", `/logs/${editing.id}`, change, undefined, { seen: editing.seen });
      setLogs((prev) => prev.map((x) => (x.id === editing.id ? { ...x, ...(data || change) } : x)));
      setEditing(null);
      if (data) toast.success("Changed");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setSavingEdit(false); }
  };

  const loadLogs = useCallback(async () => {
    try {
      const { data } = await api.get("/logs");
      setLogs(withPendingChanges(data));
    } catch (err) {
      console.error("Failed to load logs:", err);
      toast.error("Couldn't load today's notes");
    }
  }, []);

  useEffect(() => { loadLogs(); }, [loadLogs]);
  useLiveRefresh(loadLogs); // notes from other phones show within seconds

  // Entries saved while offline: OfflineSync sends them when the internet is back; show them till then
  useEffect(() => {
    const refresh = () => setWaiting(pendingNotes());
    const sent = () => { refresh(); loadLogs(); };
    window.addEventListener("stockbook-queue", refresh);
    refresh(); // something may have been put back while this screen was being drawn
    window.addEventListener("stockbook-queue-sent", sent);
    return () => { window.removeEventListener("stockbook-queue", refresh); window.removeEventListener("stockbook-queue-sent", sent); };
  }, [loadLogs]);

  const setPhotoFile = (file) => {
    if (photoPreview) URL.revokeObjectURL(photoPreview);
    setPhoto(file || null);
    setPhotoPreview(file ? URL.createObjectURL(file) : null);
  };

  const openEntry = (category, medicine, name, barcode = null) => {
    setEntry({ category, medicine, name, barcode });
    setQuantity(takeSpokenQty()); // "Dolo do patta" said into the mic -> "2 strips"
    setRequired("");
    setCompany(medicine?.company || ""); // known company filled in (can be changed)
    setUrgent(false);
    setPhotoFile(null);
  };

  // A scanned pack: known barcode -> that medicine; new barcode -> type the name once
  const [scanned, setScanned] = useState(null); // { category, code }
  const [scannedName, setScannedName] = useState("");
  const onScan = async (category, code) => {
    try {
      const { data } = await api.get(`/barcodes/${encodeURIComponent(code)}`);
      openEntry(category, data.medicine_id ? { id: data.medicine_id, name: data.medicine_name } : null, data.medicine_name, code);
    } catch (err) {
      if (err.response?.status === 404) { setScanned({ category, code }); setScannedName(""); }
      else toast.error("Couldn't look up the barcode. Type the name instead.");
    }
  };

  const toggleUrgent = async (l) => {
    try {
      const data = await sendOrKeep("put", `/logs/${l.id}/urgent`, { urgent: !l.urgent });
      setLogs((prev) => prev.map((x) => (x.id === l.id ? { ...x, urgent: data ? data.urgent : !l.urgent } : x)));
    } catch { toast.error("Couldn't change it — check the internet"); }
  };

  const closeEntry = () => { setEntry(null); setPhotoFile(null); };
  const [backTo, setBackTo] = useState(null);
  const backToItem = () => {
    const was = entry;
    closeEntry();
    if (was) setBackTo({ category: was.category, name: was.medicine?.name || was.name, at: Date.now() });
  };

  const submit = async () => {
    if (submitting) return;
    setSubmitting(true);
    try {
      const verdict = await checkAlreadyNoted({ medicineId: entry.medicine?.id, name: entry.medicine?.name || entry.name, quantity, orderQty: required });
      if (verdict === "cancel") { setSubmitting(false); return; }
      if (verdict === "updated") { toast.success("Quantity changed"); closeEntry(); loadLogs(); setSubmitting(false); return; }
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); setSubmitting(false); return; }
    const body = {
      medicine_id: entry.medicine?.id || null,
      medicine_name: entry.medicine?.name || entry.name,
      quantity: quantity.trim(),
      order_qty: required.trim() || null,
      category: entry.category,
      urgent: urgentOn && urgent,
      company: company.trim() || null,
      barcode: entry.barcode || null,
    };
    try {
      // Written on this phone first, then sent: no internet, a restart or a closed app loses nothing
      const result = await noteEntry(body, photo ? shrinkPhoto(photo) : null);
      if (result.status === "sent") toast.success("Noted down — thank you.");
      tellAboutNote(result);
      closeEntry();
      if (result.status === "sent") loadLogs();
      else setWaiting(pendingNotes());
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail) || "Failed to save", { duration: err.notSaved ? 12000 : undefined });
    } finally { setSubmitting(false); }
  };

  const remove = async (id) => {
    try {
      const data = await sendOrKeep("delete", `/logs/${id}`, undefined, undefined, { seen: seenOf(logs.find((x) => x.id === id), "medicine_name", "quantity", "category", "order_qty") });
      if (!data) { setLogs((prev) => prev.filter((x) => x.id !== id)); return; } // no internet: kept on this phone
      loadLogs();
      quickUndoToast("Deleted", data?.quick_undo, loadLogs);
    } catch (err) {
      console.error("Delete log failed:", err);
      if (err.keptTheirs) { toast(err.response.data.detail); loadLogs(); return; }
      toast.error("Couldn't delete the note");
    }
  };

  const byCategory = (id) => logs
    .filter((l) => (l.category || "ethical") === id)
    .sort((a, b) => (urgentOn ? (b.urgent || 0) - (a.urgent || 0) : 0));
  const waitingIn = (id) => waiting.filter((w) => (w.body.category || "ethical") === id);
  const cat = entry && categoryById(entry.category);

  // "Find in today's list": was it noted already, and in which section?
  const [findQ, setFindQ] = useState("");
  useFindParam(setFindQ); // opened from the one search box
  const found = findQ.trim()
    ? logs.filter((l) => smartMatch(l.medicine_name, findQ) || smartMatch(l.company || "", findQ))
    : [];
  const foundWaiting = findQ.trim() ? waiting.filter((w) => smartMatch(w.body.medicine_name || "", findQ)) : [];
  const showInList = (l) => {
    setFindQ("");
    setTab(l.category || "ethical");
    setTimeout(() => {
      const el = document.getElementById(`log-${l.id}`);
      if (!el) return;
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("ring-2", "ring-[#0F766E]");
      setTimeout(() => el.classList.remove("ring-2", "ring-[#0F766E]"), 2500);
    }, 80);
  };

  return (
    <AppShell>
      <StaffGuide open={guideOpen} onClose={closeGuide} />
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-5 md:py-12">
        <div className="mb-6 md:mb-8">
          <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Today · {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1 className="font-serif text-3xl md:text-5xl mt-2 text-[#1A2E2C] leading-tight md:leading-none">Note a medicine that's running low</h1>
          <p className="mt-3 text-[#5B6F6B] hidden sm:block">Type it in the right section, pick it from the list, then enter what's left on the shelf.</p>
          <div className="mt-3"><PasteListButton onAdded={loadLogs} needSection /></div>
        </div>

        {/* Find in today's list */}
        <div className="relative mb-4 md:max-w-md">
          <Search size={18} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#8BA09B] pointer-events-none" />
          <input value={findQ} onChange={(e) => setFindQ(e.target.value)} placeholder="Find in today's list…" data-testid="find-today"
            onKeyDown={(e) => { if (e.key === "Escape") setFindQ(""); }}
            className="w-full pl-11 pr-11 py-3 rounded-2xl bg-white border border-[#D9E6E3] text-base focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
          {findQ && (
            <button type="button" onClick={() => setFindQ("")} aria-label="Clear" className="absolute right-3 top-1/2 -translate-y-1/2 p-1.5 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={16} /></button>
          )}
        </div>
        {findQ.trim() && (
          <div className="mb-6 bg-white rounded-2xl border border-[#D9E6E3] overflow-hidden" data-testid="find-today-results">
            <div className="px-4 py-2.5 text-xs uppercase tracking-wider text-[#5B6F6B] bg-[#F5FAF9] border-b border-[#D9E6E3]">
              {found.length + foundWaiting.length === 0 ? "Not noted today" : `Noted today (${found.length + foundWaiting.length})`}
            </div>
            {found.length + foundWaiting.length === 0 && (
              <p className="px-4 py-5 text-sm text-[#5B6F6B]">“{findQ.trim()}” isn't in today's list yet. Clear the search and add it in its section.</p>
            )}
            <ul className="divide-y divide-[#D9E6E3]">
              {found.map((l) => {
                const c = categoryById(l.category || "ethical") || CATEGORIES[0];
                return (
                  <li key={l.id} className="flex items-center gap-3 px-4 py-3" data-testid={`found-${l.id}`}>
                    <button type="button" onClick={() => showInList(l)} className="min-w-0 flex-1 text-left">
                      <div className="font-medium text-[#1A2E2C] leading-snug break-words"><MedName name={l.medicine_name} id={l.medicine_id} /></div>
                      <div className="mt-0.5 text-xs text-[#5B6F6B] flex flex-wrap items-center gap-x-1.5 gap-y-1">
                        <span className="px-2 py-0.5 rounded-full font-medium" style={{ backgroundColor: c.bg, color: c.color }}>{c.label}</span>
                        <span>Qty left: <span className="text-[#1A2E2C]">{l.quantity || "—"}</span></span>
                        {l.order_qty && <span>· Required: <span className="text-[#1A2E2C]">{l.order_qty}</span></span>}
                        {l.added_by_name && <span>· by {l.added_by_name}</span>}
                      </div>
                    </button>
                    <button type="button" title="Edit" data-testid={`found-edit-${l.id}`}
                      onClick={() => setEditing({ seen: seenOf(l, "medicine_name", "quantity", "category", "order_qty"), id: l.id, medicine_name: l.medicine_name, quantity: l.quantity || "", category: l.category || c.id, order_qty: l.order_qty || "" })}
                      className="p-2 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-[#EAF3F1] shrink-0"><Pencil size={15} /></button>
                  </li>
                );
              })}
              {foundWaiting.map((w, i) => (
                <li key={`fw${i}`} className="flex items-center gap-3 px-4 py-3">
                  <div className="min-w-0 flex-1">
                    <div className="font-medium text-[#1A2E2C] leading-snug break-words"><MedName name={w.body.medicine_name} id={w.body.medicine_id} /></div>
                    <div className="mt-0.5 text-xs text-[#8A6D3B] inline-flex items-center gap-1"><CloudOff size={12} /> Saved on this phone, waiting for the internet</div>
                  </div>
                </li>
              ))}
            </ul>
          </div>
        )}

        {/* Phones: one section at a time */}
        <div className="md:hidden grid grid-cols-4 gap-1 mb-4 p-1 rounded-2xl bg-[#EAF3F1]" role="tablist">
          {CATEGORIES.map((c) => (
            <button
              key={c.id}
              role="tab"
              aria-selected={tab === c.id}
              data-testid={`category-tab-${c.id}`}
              onClick={() => setTab(c.id)}
              className="py-2 rounded-xl text-[0.75rem] font-medium min-w-0 truncate"
              style={tab === c.id ? { backgroundColor: c.color, color: "white" } : { color: c.color }}
            >
              {c.short}
              <span className="block text-[0.625rem] opacity-80">{byCategory(c.id).length + waitingIn(c.id).length}</span>
            </button>
          ))}
        </div>

        <div className="grid md:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4 gap-4">
          {CATEGORIES.map((c) => (
            <div key={c.id} className={tab === c.id ? "" : "hidden md:block"}>
              <CategoryColumn cat={c} logs={byCategory(c.id)} waiting={waitingIn(c.id)} onPick={openEntry} onRemove={remove} backTo={backTo}
                onViewPhoto={setViewing} onScan={onScan} onToggleUrgent={toggleUrgent}
                onEdit={(l) => setEditing({ seen: seenOf(l, "medicine_name", "quantity", "category", "order_qty"), id: l.id, medicine_name: l.medicine_name, quantity: l.quantity || "", category: l.category || c.id, order_qty: l.order_qty || "" })} />
            </div>
          ))}
        </div>
      </div>

      {/* Edit a noted item */}
      {editing && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-0 sm:px-4" data-testid="employee-edit-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8 max-h-[95vh] overflow-y-auto"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.defaultPrevented && e.target.tagName === "INPUT") { e.preventDefault(); saveEdit(); } }}>
            <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Edit</div>
            <label className="block mt-4 text-xs uppercase tracking-wider text-[#5B6F6B]">Quantity left</label>
            <QtyInput
              testid="employee-edit-quantity"
              value={editing.quantity}
              onChange={(v) => setEditing((x) => ({ ...x, quantity: v }))}
              placeholder="e.g. 3 strips, 1 bottle, none"
              className="mt-2 w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
            />
            <label className="block mt-4 text-xs uppercase tracking-wider text-[#5B6F6B]">Quantity required</label>
            <QtyInput
              kind="order"
              testid="employee-edit-required"
              value={editing.order_qty || ""}
              onChange={(v) => setEditing((x) => ({ ...x, order_qty: v }))}
              placeholder="e.g. 10 strips"
              className="mt-2 w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
            />
            <label className="block mt-4 text-xs uppercase tracking-wider text-[#5B6F6B]">Medicine name</label>
            <div className="mt-2">
              <MedicineAutocomplete
                value={editing.medicine_name}
                onChange={(v) => setEditing((e) => ({ ...e, medicine_name: v }))}
                onSelect={(m) => setEditing((e) => ({ ...e, medicine_name: m.name }))}
                testid="employee-edit-name"
                compact
              />
            </div>
            <label className="block mt-4 text-xs uppercase tracking-wider text-[#5B6F6B]">Section</label>
            <div className="mt-2 grid grid-cols-2 gap-2">
              {CATEGORIES.map((c) => (
                <button key={c.id} type="button" onClick={() => setEditing((x) => ({ ...x, category: c.id }))}
                  data-testid={`employee-edit-section-${c.id}`}
                  className="px-3 py-2 rounded-xl text-sm font-medium border-2"
                  style={editing.category === c.id ? { color: "white", backgroundColor: c.color, borderColor: c.color }
                    : { color: c.color, backgroundColor: c.bg, borderColor: "transparent" }}>
                  {c.label}
                </button>
              ))}
            </div>
            <div className="mt-6 flex justify-end gap-3">
              <button onClick={() => setEditing(null)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button data-testid="employee-edit-save" data-save-shortcut onClick={saveEdit} disabled={savingEdit}
                className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#0F766E] text-white disabled:opacity-60">
                <Check size={16} /> {savingEdit ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Quantity (+ optional photo) dialog */}
      {entry && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-0 sm:px-4" data-testid="quantity-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8 shadow-[0_30px_60px_rgba(0,0,0,0.15)] max-h-[95vh] overflow-y-auto">
            <span className="inline-block px-2 py-0.5 rounded-full text-[0.625rem] font-semibold uppercase tracking-wider" style={{ color: cat.color, backgroundColor: cat.bg }}>
              {cat.label}
            </span>
            <h3 className="font-serif text-3xl mt-2 text-[#1A2E2C]">{entry.medicine?.name || entry.name}</h3>
            {entry.medicine?.company && <div className="text-sm text-[#5B6F6B] mt-1">{entry.medicine.company}</div>}
            {!entry.medicine && (
              <div className="text-xs text-[#B04A3A] mt-1">New medicine — a photo helps the admin identify it.</div>
            )}
            {entry.medicine?.id && <Substitutes medicineId={entry.medicine.id} />}

            {/* Quantity left | Quantity required, then Company name */}
            <div className="mt-5 grid grid-cols-2 gap-2" onKeyDown={tallyKeys({ onSubmit: () => { if (!submitting) submit(); }, onBackFromFirst: backToItem })}>
              <div>
                <label htmlFor="qty-left" className="block text-xs uppercase tracking-wider text-[#5B6F6B]">Quantity left</label>
                <QtyInput
                  id="qty-left"
                  name="quantity_left"
                  testid="quantity-input"
                  autoFocus
                  enterKeyHint="next"
                  data-step="1"
                  value={quantity}
                  onChange={setQuantity}
                  placeholder="e.g. 3 strips"
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E]"
                />
              </div>
              <div>
                <label htmlFor="qty-required" className="block text-xs uppercase tracking-wider text-[#5B6F6B]">Quantity required</label>
                <QtyInput
                  id="qty-required"
                  name="quantity_required"
                  kind="order"
                  testid="required-input"
                  enterKeyHint="next"
                  data-step="2"
                  value={required}
                  onChange={setRequired}
                  placeholder="e.g. 10 strips"
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E]"
                />
              </div>
              <div className="col-span-2">
                <label htmlFor="item-company" className="block text-xs uppercase tracking-wider text-[#5B6F6B]">Company name</label>
                <CompanyInput
                  id="item-company"
                  name="company_name"
                  testid="company-input"
                  enterKeyHint="go"
                  data-step="3"
                  value={company}
                  onChange={setCompany}
                  placeholder="e.g. Cipla"
                  className="mt-2 w-full px-3 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E]"
                />
              </div>
            </div>

            {urgentOn && (
              <button
                type="button"
                data-testid="urgent-toggle"
                onClick={() => setUrgent((v) => !v)}
                className={`mt-4 w-full inline-flex items-center justify-center gap-2 px-4 py-2.5 rounded-xl border text-sm font-medium ${urgent ? "bg-[#B04A3A] border-[#B04A3A] text-white" : "border-[#D9E6E3] text-[#B04A3A] hover:bg-[#F7E9E4]"}`}
              >
                <AlertTriangle size={16} /> {urgent ? "URGENT — the admin gets an alert" : "Mark as urgent"}
              </button>
            )}

            <label className="block mt-5 text-xs uppercase tracking-wider text-[#5B6F6B]">Photo (optional)</label>
            <input
              ref={fileRef}
              data-testid="photo-input"
              type="file"
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={(e) => setPhotoFile(e.target.files?.[0])}
            />
            {photoPreview ? (
              <div className="mt-2 relative">
                <img src={photoPreview} alt="" className="w-full max-h-56 object-contain rounded-xl border border-[#D9E6E3] bg-[#F5FAF9]" data-testid="photo-preview" />
                <button
                  onClick={() => { setPhotoFile(null); if (fileRef.current) fileRef.current.value = ""; }}
                  className="absolute top-2 right-2 p-1.5 rounded-full bg-white/90 border border-[#D9E6E3]"
                  title="Remove photo"
                >
                  <X size={14} />
                </button>
              </div>
            ) : (
              <button
                data-testid="add-photo-btn"
                onClick={() => fileRef.current?.click()}
                className="mt-2 w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-dashed border-[#B7CBC7] text-[#0F766E] hover:bg-[#F5FAF9]"
              >
                <ImagePlus size={18} /> Take or attach a photo
              </button>
            )}

            <div className="mt-6 flex items-center justify-end gap-3">
              <button
                data-testid="cancel-quantity-btn" data-esc-close
                onClick={closeEntry}
                className="pill-btn px-5 py-2.5 border border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#EAF3F1]"
              >
                Cancel
              </button>
              <button
                data-testid="submit-quantity-btn" data-save-shortcut
                onClick={submit}
                disabled={submitting}
                className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#0F766E] text-white hover:bg-[#115E59] disabled:opacity-50"
              >
                <Check size={16} /> {submitting ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}

      {scanned && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm" data-testid="new-barcode-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8">
            <h3 className="font-serif text-2xl text-[#1A2E2C]">New barcode</h3>
            <p className="text-sm text-[#5B6F6B] mt-1">Which medicine is this? Type it once — next time the scan fills it in.</p>
            <div className="mt-4">
              <MedicineAutocomplete
                value={scannedName}
                onChange={setScannedName}
                onSelect={(m) => { const s = scanned; setScanned(null); openEntry(s.category, m, m.name, s.code); }}
                testid="barcode-medicine-input"
                compact
              />
            </div>
            <div className="mt-5 flex justify-end gap-3">
              <button onClick={() => setScanned(null)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button
                disabled={!scannedName.trim()}
                onClick={() => { const s = scanned; setScanned(null); openEntry(s.category, null, scannedName.trim(), s.code); }}
                className="pill-btn px-5 py-2.5 bg-[#0F766E] text-white disabled:opacity-50"
              >
                Next
              </button>
            </div>
          </div>
        </div>
      )}

      {viewing && <PhotoViewer log={viewing} onClose={() => setViewing(null)} canDelete onDeleted={() => loadLogs()} />}
    </AppShell>
  );
}

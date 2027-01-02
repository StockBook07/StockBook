import React, { startTransition, useEffect, useState, useCallback, useRef, useMemo } from "react";
import { seenOf } from "../lib/conflict";
import { useLiveRefresh } from "../lib/live";
import { Link } from "react-router-dom";
import AppShell from "../components/AppShell";
import { undoToast } from "../lib/undo";
import SupplierPicker from "../components/SupplierPicker";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Plus, Search, Upload, ClipboardPaste, Pencil, Trash2, X, FileUp, ReceiptText, CheckSquare, Copy, AlertTriangle, Pill } from "lucide-react";
import CompanyInput from "../components/CompanyInput";
import AddChallans from "../components/AddChallans";
import { useChallans } from "../lib/challan/pending";
import { capFirst } from "../lib/text";
import { editOnDoubleClick } from "../lib/dblclick";
import { useFindParam } from "../lib/findParam";
import MedName, { FormBadge } from "../components/MedName";
import MedicineForms from "../components/MedicineForms";
import FormInput from "../components/FormInput";
import { compose, splitName } from "../lib/medForm";

const PAGE = 500;

export default function MedicineDatabase() {
  const [medicines, setMedicines] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [q, setQ] = useState("");
  const [qText, setQText] = useState(""); // the letters in the box: shown at once, the list follows (startTransition)
  useFindParam((v) => { setQ(v); setQText(v); }); // opened from the one search box
  const [showForm, setShowForm] = useState(false);
  const [showPaste, setShowPaste] = useState(false);
  const [showForms, setShowForms] = useState(false); // the forms (TAB, SYRUP…) out of the names
  const [showChallan, setShowChallan] = useState(false);
  const pendingChallans = useChallans().list.length;
  const [editing, setEditing] = useState(null);
  const [form, setForm] = useState({ title: "", form: "", company: "", default_supplier_id: "", other_supplier_ids: [], pack: "", mrp: "", salt: "", h1: false });
  const [mrps, setMrps] = useState([]); // MRP history of the medicine being edited (newest first)
  const [pasteText, setPasteText] = useState("");
  const [saltPaste, setSaltPaste] = useState(null); // text of the "Paste salts" box (null = closed)
  const [showTally, setShowTally] = useState(false);
  const [tallyFile, setTallyFile] = useState(null);
  const [tallyUpdateDefaults, setTallyUpdateDefaults] = useState(false);
  const [tallyBusy, setTallyBusy] = useState(false);
  const [tallyResult, setTallyResult] = useState(null);
  const [loading, setLoading] = useState(true);
  const [show, setShow] = useState("all"); // all | unassigned | assigned
  const [total, setTotal] = useState(0);
  const [counts, setCounts] = useState(null);
  const [loadingMore, setLoadingMore] = useState(false);
  // Selection: picked ids, or "every item matching the search/filter" (Select all)
  const [selected, setSelected] = useState(() => new Set());
  const [allMatching, setAllMatching] = useState(false);
  const lastClicked = useRef(null);
  const [bulkSupplier, setBulkSupplier] = useState("");
  const [deletedList, setDeletedList] = useState(null); // "Recently deleted" box: { total, batches }
  // "Find duplicates": groups + what to do with each: { [key]: { keep, skip: Set(ids not merged), off } }
  const [dupes, setDupes] = useState(null);
  const [dupChoice, setDupChoice] = useState({});
  const [dupBusy, setDupBusy] = useState(false);

  const params = useCallback((offset = 0) => ({
    q: q || undefined, show: show === "all" ? undefined : show, limit: PAGE, offset,
  }), [q, show]);

  const clearSelection = () => { setSelected(new Set()); setAllMatching(false); lastClicked.current = null; };

  const loadSeq = useRef(0);
  const firstLoad = useRef(true);
  const load = useCallback(async () => {
    const seq = ++loadSeq.current; // a newer search started meanwhile: its answer wins, not a late older one
    const first = firstLoad.current;
    firstLoad.current = false;
    if (first) setLoading(true);
    try {
      const [m, s, c] = await Promise.all([
        api.get("/medicines", { params: params(0) }),
        first ? api.get("/suppliers") : null, // a new search only needs the medicines
        first ? api.get("/medicines/counts") : null,
      ]);
      if (seq !== loadSeq.current) return;
      const put = () => { setMedicines(m.data); setTotal(Number(m.headers["x-total-count"] || m.data.length)); };
      if (first) put(); else startTransition(put); // drawing a new list never holds up the next letter
      if (s) setSuppliers(s.data);
      if (c) setCounts(c.data);
    } finally { if (first) setLoading(false); }
  }, [params]);

  // After a change: fetch the same rows again without "Loading…", so the page stays where it was
  const quietReload = async () => {
    try {
      const [m, c] = await Promise.all([
        api.get("/medicines", { params: { ...params(0), limit: Math.max(PAGE, medicines.length) } }),
        api.get("/medicines/counts"),
      ]);
      setMedicines(m.data); setCounts(c.data);
      setTotal(Number(m.headers["x-total-count"] || m.data.length));
    } catch { /* the list stays as it is */ }
  };
  useLiveRefresh(quietReload); // changes made on another phone or computer show here at once
  const refreshCounts = () => api.get("/medicines/counts").then((c) => setCounts(c.data)).catch(() => {});

  const loadMore = async () => {
    setLoadingMore(true);
    try {
      const m = await api.get("/medicines", { params: params(medicines.length) });
      setMedicines((prev) => [...prev, ...m.data]);
    } finally { setLoadingMore(false); }
  };

  useEffect(() => {
    const t = setTimeout(load, firstLoad.current ? 0 : 200);
    return () => clearTimeout(t);
  }, [load]);

  // A new search or filter starts a new selection
  useEffect(() => { clearSelection(); }, [q, show]);

  // Like a file list: click = only this one, Ctrl+click = add/remove, Shift+click = everything in between
  const clickRow = (e, index, id) => {
    if (e.target.closest("button, a, input, select")) return;
    pick(e, index, id, false);
  };
  const pick = (e, index, id, fromCheckbox) => {
    setAllMatching(false);
    setSelected((prev) => {
      let next;
      if (e.shiftKey && lastClicked.current !== null) {
        next = (e.ctrlKey || e.metaKey || fromCheckbox) ? new Set(prev) : new Set();
        const [a, b] = [Math.min(lastClicked.current, index), Math.max(lastClicked.current, index)];
        for (let i = a; i <= b; i++) next.add(medicines[i].id);
      } else if (e.ctrlKey || e.metaKey || fromCheckbox) {
        next = new Set(prev);
        if (next.has(id)) next.delete(id); else next.add(id);
        lastClicked.current = index;
      } else {
        next = (prev.size === 1 && prev.has(id)) ? new Set() : new Set([id]);
        lastClicked.current = index;
      }
      return next;
    });
  };
  const allLoadedSelected = medicines.length > 0 && medicines.every((m) => selected.has(m.id));
  const selectAllLoaded = () => { setAllMatching(false); setSelected(new Set(medicines.map((m) => m.id))); };
  const toggleAll = () => { if (allLoadedSelected || allMatching) clearSelection(); else selectAllLoaded(); };
  const selectedCount = allMatching ? total : selected.size;

  // Ctrl+A selects all (when not typing in a box), Esc clears
  useEffect(() => {
    const onKey = (e) => {
      const typing = e.target.closest && e.target.closest("input, textarea, select, [contenteditable=true]");
      if (typing || showForm || showForms || showPaste || showTally) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "a") { e.preventDefault(); selectAllLoaded(); }
      else if (e.key === "Escape") clearSelection();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  });

  const selectionBody = () => allMatching
    ? { all_matching: true, q: q || null, show: show === "all" ? null : show }
    : { ids: [...selected] };

  // Bring back a delete (any time: deletes are kept in "Recently deleted")
  const undoDelete = async (token) => {
    try {
      const r = await api.post("/medicines/undo-delete", { undo_token: token });
      toast.success(`${r.data.restored} brought back`);
      quietReload(); refreshCounts();
      if (deletedList) openDeleted();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const deletedToast = (n, token) => toast.success(`${n} deleted`, {
    duration: 20000,
    description: "Tally sync won't add it back. Undo any time from Recently deleted.",
    action: { label: "Undo", onClick: () => undoDelete(token) },
  });
  const openDeleted = async () => {
    try { const { data } = await api.get("/medicines/deleted"); setDeletedList(data); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const loadDupes = async (more = false) => {
    setDupBusy(true);
    try {
      const offset = more && dupes ? dupes.groups.length : 0;
      const { data } = await api.get("/medicines/duplicates", { params: { limit: 100, offset } });
      const groups = more && dupes ? [...dupes.groups, ...data.groups] : data.groups;
      setDupes({ total: data.total, groups });
      setDupChoice((prev) => {
        const next = more ? { ...prev } : {};
        data.groups.forEach((g) => { next[g.key] = { keep: g.medicines[0].id, skip: new Set(), off: g.different_companies || g.similar }; });
        return next;
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setDupBusy(false); }
  };
  const setChoice = (key, patch) => setDupChoice((p) => ({ ...p, [key]: { ...p[key], ...patch } }));
  const allDupsOn = !!dupes?.groups.length && dupes.groups.every((g) => !dupChoice[g.key]?.off);
  const selectAllDups = (on) => setDupChoice((p) => {
    const next = { ...p };
    (dupes?.groups || []).forEach((g) => { next[g.key] = { ...next[g.key], off: !on }; });
    return next;
  });
  const toggleSkip = (key, id) => setDupChoice((p) => {
    const skip = new Set(p[key].skip);
    if (skip.has(id)) skip.delete(id); else skip.add(id);
    return { ...p, [key]: { ...p[key], skip } };
  });
  const dupPlan = () => (dupes?.groups || []).map((g) => {
    const c = dupChoice[g.key];
    if (!c || c.off) return null;
    const merge_ids = g.medicines.map((m) => m.id).filter((id) => id !== c.keep && !c.skip.has(id));
    return merge_ids.length ? { keep_id: c.keep, merge_ids, key: g.key } : null;
  }).filter(Boolean);
  const mergeDupes = async () => {
    const plan = dupPlan();
    const n = plan.reduce((t, g) => t + g.merge_ids.length, 0);
    if (!n) return;
    if (!window.confirm(`Merge ${n} duplicate${n === 1 ? "" : "s"} into the one you keep (${plan.length} group${plan.length === 1 ? "" : "s"})?\n\nTheir suppliers, board items and barcodes move to the kept one. You can Undo, or bring them back later from "Recently deleted".`)) return;
    setDupBusy(true);
    try {
      const { data } = await api.post("/medicines/merge", { groups: plan.map(({ keep_id, merge_ids }) => ({ keep_id, merge_ids })) });
      const done = new Set(plan.map((g) => g.key));
      const left = dupes.groups.filter((g) => !done.has(g.key));
      setDupes((d) => ({ total: Math.max(0, d.total - done.size), groups: d.groups.filter((g) => !done.has(g.key)) }));
      if (!left.length && dupes.total - done.size > 0) setTimeout(() => loadDupes(), 300); // next batch
      quietReload(); refreshCounts();
      toast.success(`${data.merged} merged`, {
        duration: 20000,
        description: "Tally sync won't add the old names back.",
        action: { label: "Undo", onClick: async () => { await undoDelete(data.undo_token); loadDupes(); } },
      });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setDupBusy(false); }
  };

  const bulkDelete = async () => {
    if (!selectedCount) return;
    // Undo + "Recently deleted" put them back, so only a very big delete asks first
    if (selectedCount > 50 && !window.confirm(`Delete ${selectedCount} medicine${selectedCount === 1 ? "" : "s"} for good?\n\nTally sync won't add ${selectedCount === 1 ? "it" : "them"} back. If it was a mistake, press Undo, or bring ${selectedCount === 1 ? "it" : "them"} back later from "Recently deleted".`)) return;
    try {
      const { data } = await api.post("/medicines/bulk-delete", selectionBody());
      clearSelection();
      quietReload();
      deletedToast(data.deleted, data.undo_token);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const bulkSetSupplier = async () => {
    if (!selectedCount || bulkSupplier === "") return;
    const supplierId = bulkSupplier === "none" ? null : bulkSupplier;
    const name = supplierId ? suppliers.find((s) => s.id === supplierId)?.name : "Unassigned";
    if (!window.confirm(`Set the default supplier of ${selectedCount} medicine${selectedCount === 1 ? "" : "s"} to ${name}?`)) return;
    try {
      const { data } = await api.post("/medicines/bulk-supplier", { ...selectionBody(), supplier_id: supplierId });
      undoToast(`${data.updated} updated`, data.undo, quietReload);
      setBulkSupplier(""); clearSelection(); quietReload();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const openNew = () => { setEditing(null); setMrps([]); setForm({ title: "", form: "", company: "", default_supplier_id: "", other_supplier_ids: [], pack: "", mrp: "", salt: "", h1: false }); setShowForm(true); };
  const openEdit = (m) => {
    setEditing(m);
    setForm({ title: m.title ?? m.name, form: m.form || "", company: m.company || "", default_supplier_id: m.default_supplier_id || "", other_supplier_ids: m.other_supplier_ids || [],
      pack: m.pack || "", mrp: m.mrp || "", salt: m.salt || "", h1: !!m.h1 });
    setMrps([]);
    if (m.mrp_count) api.get(`/medicines/${m.id}/mrps`).then((r) => setMrps(r.data)).catch(() => {});
    setShowForm(true);
  };
  // Remove a wrong MRP from the history (the one before becomes current)
  const removeMrp = async (h) => {
    if (!window.confirm(`Remove MRP ₹${h.mrp} from the history?`)) return;
    try {
      const { data } = await api.delete(`/medicines/${editing.id}/mrps/${h.id}`);
      setMrps((list) => list.filter((x) => x.id !== h.id));
      setForm((f) => ({ ...f, mrp: data.mrp || "" }));
      setMedicines((list) => list.map((x) => (x.id === editing.id ? { ...x, ...data } : x)));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  // New default: the old default stays as "also from" (remove it with × if not wanted)
  const setDefault = (id) => setForm((f) => {
    const others = f.other_supplier_ids.filter((x) => x !== id);
    if (f.default_supplier_id && f.default_supplier_id !== id && !others.includes(f.default_supplier_id)) others.push(f.default_supplier_id);
    return { ...f, default_supplier_id: id || "", other_supplier_ids: others };
  });
  const supName = (id) => suppliers.find((s) => s.id === id)?.name || "?";

  const submit = async (e) => {
    e.preventDefault();
    const { salt, h1, ...rest } = form;
    // The full name (Tally's) changes only when the name itself does
    const was = editing && (editing.title ?? editing.name);
    rest.name = editing && form.title.trim() === was ? editing.name : compose(form.title.trim(), form.form);
    const body = { ...rest, default_supplier_id: form.default_supplier_id || null };
    const saltChanged = (salt || "").trim() !== (editing?.salt || "") || !!h1 !== !!editing?.h1;
    const saveSalt = (id) => (saltChanged ? api.put("/medicines-salt", { medicine_id: id, salt: salt || "", h1 }, editing ? { seen: seenOf(editing, "salt", "h1") } : undefined) : Promise.resolve());
    try {
      if (editing) {
        // Change the row where it is (it doesn't jump to another place in the list)
        await saveSalt(editing.id);
        const { data } = await api.put(`/medicines/${editing.id}`, body, { seen: seenOf({ ...editing, form: editing.form || "" }, "name", "form", "company", "default_supplier_id", "other_supplier_ids", "pack", "mrp") });
        data.salt = (salt || "").trim().split(/\s+/).join(" "); data.h1 = !!h1;
        setMedicines((list) => list.map((x) => (x.id === editing.id ? { ...x, ...data } : x)));
        refreshCounts();
        const id = editing.id;
        const moved = data.board_moved || 0;
        undoToast(moved ? `Updated — ${moved} item${moved === 1 ? "" : "s"} on today's board moved to ${data.default_supplier_name || "the new supplier"}` : "Updated", data.undo, async () => {
          try {
            const r = await api.get("/medicines", { params: { q: data.name, limit: 50 } });
            const back = r.data.find((x) => x.id === id);
            if (back) setMedicines((list) => list.map((x) => (x.id === id ? back : x)));
            else quietReload();
            refreshCounts();
          } catch { quietReload(); }
        });
      } else {
        const { data } = await api.post("/medicines", body);
        if (data?.id) await saveSalt(data.id);
        quietReload();
        toast.success("Added");
      }
      setShowForm(false);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const remove = async (id) => {
    try {
      const { data } = await api.delete(`/medicines/${id}`, { seen: seenOf(medicines.find((x) => x.id === id), "name", "company", "default_supplier_id", "other_supplier_ids", "pack", "mrp") });
      deletedToast(1, data.undo_token);
      setMedicines((list) => list.filter((x) => x.id !== id));
      setTotal((t) => Math.max(0, t - 1));
      setSelected((sel) => { if (!sel.has(id)) return sel; const n = new Set(sel); n.delete(id); return n; });
      refreshCounts();
    } catch (err) { toast.error(err.keptTheirs ? err.response.data.detail : "Failed"); if (err.keptTheirs) quietReload(); }
  };

  const uploadFile = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const fd = new FormData(); fd.append("file", file);
    const busy = toast.loading("Reading the file…");
    try {
      const { data } = await api.post("/medicines/import/file", fd, {
        headers: { "Content-Type": "multipart/form-data" },
      });
      toast.success(importSummary(data), { duration: 8000 });
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { toast.dismiss(busy); e.target.value = ""; }
  };

  const importSummary = (d) => {
    const parts = [`${d.added} new medicines`, `${d.updated} updated`];
    if (d.suppliers_added) parts.push(`${d.suppliers_added} new suppliers`);
    if (d.multi_supplier_items) parts.push(`${d.multi_supplier_items} come from more than one supplier`);
    if (d.rates_saved) parts.push(`${d.rates_saved} supplier rates saved`);
    if (d.skipped) parts.push(`${d.skipped} empty rows skipped`);
    return `Imported: ${parts.join(", ")}`;
  };

  const openTally = () => { setTallyFile(null); setTallyResult(null); setTallyUpdateDefaults(false); setShowTally(true); };

  const submitTally = async () => {
    if (!tallyFile) return;
    const fd = new FormData();
    fd.append("file", tallyFile);
    fd.append("update_defaults", tallyUpdateDefaults ? "true" : "false");
    setTallyBusy(true);
    try {
      const { data } = await api.post("/medicines/import/tally", fd, { headers: { "Content-Type": "multipart/form-data" } });
      setTallyResult(data);
      load();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally { setTallyBusy(false); }
  };

  const submitPaste = async () => {
    try {
      const { data } = await api.post("/medicines/import/paste", { text: pasteText, delimiter: "," });
      toast.success(importSummary(data), { duration: 8000 });
      setShowPaste(false); setPasteText(""); load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  // The table is drawn again only when its rows or the ticks change: typing in the search box or the
  // edit form doesn't redraw hundreds of rows on every letter
  const act = useRef({});
  act.current = { clickRow, pick, openEdit, remove };
  const filtered = !!q || show !== "all";
  const tableRows = useMemo(() => (
loading ? (
                <tr><td colSpan={8} className="px-6 py-10 text-center text-[#5B6F6B]">Loading…</td></tr>
              ) : medicines.length === 0 ? (
                <tr><td colSpan={8} className="px-6 py-14 text-center text-[#5B6F6B]">
                  {filtered ? "Nothing matches." : "No medicines yet. Import from Tally or add one manually."}
                </td></tr>
              ) : (
                medicines.map((m, i) => {
                  const isSel = allMatching || selected.has(m.id);
                  return (
                  <tr key={m.id} data-testid={`medicine-row-${m.id}`}
                    onClick={(e) => act.current.clickRow(e, i, m.id)}
                    onDoubleClick={editOnDoubleClick(() => act.current.openEdit(m))}
                    onMouseDown={(e) => { if (e.shiftKey) e.preventDefault(); }}
                    className={`border-t border-[#D9E6E3] cursor-default select-none ${isSel ? "bg-[#E4F1EE]" : "hover:bg-[#F5FAF9]"}`}>
                    <td className="pl-3 md:pl-4 pr-1 py-3">
                      <input type="checkbox" checked={isSel} aria-label={`Select ${m.name}`} data-testid={`select-${m.id}`}
                        onChange={() => {}} onClick={(e) => { e.stopPropagation(); act.current.pick(e, i, m.id, true); }}
                        className="w-4 h-4 accent-[#0F766E] cursor-pointer" />
                    </td>
                    <td className="px-2 md:px-6 py-3 text-[#1A2E2C] font-medium break-words text-sm md:text-base">
                      {m.title ?? m.name}<span className="md:hidden"><FormBadge form={m.form} /></span>
                      {m.company && <div className="md:hidden text-xs font-normal text-[#5B6F6B] mt-0.5">{m.company}</div>}
                      {(m.salt || m.h1) && (
                        <div className="text-xs font-normal text-[#0F766E] mt-0.5">
                          {m.salt}{m.h1 ? <span className="ml-1 px-1.5 rounded bg-[#FBF1EE] text-[#B04A3A] text-[0.625rem] font-semibold">H1</span> : null}
                        </div>
                      )}
                      {(m.pack || m.mrp) && (
                        <div className="lg:hidden text-xs font-normal text-[#5B6F6B] mt-0.5" data-testid={`pack-mrp-${m.id}`}>
                          {[m.pack && `Packing ${m.pack}`, m.mrp && `MRP ₹${m.mrp}`].filter(Boolean).join(" · ")}
                        </div>
                      )}
                    </td>
                    <td className="hidden md:table-cell px-3 py-3 text-[#115E59] font-medium whitespace-nowrap" data-testid={`form-${m.id}`}>{m.form || "—"}</td>
                    <td className="hidden md:table-cell px-6 py-3 text-[#5B6F6B]">{m.company || "—"}</td>
                    <td className="hidden lg:table-cell px-3 py-3 text-[#1A2E2C] whitespace-nowrap">{m.pack || "—"}</td>
                    <td className="hidden lg:table-cell px-3 py-3 text-[#1A2E2C] whitespace-nowrap text-right tabular-nums">
                      {m.mrp ? `₹${m.mrp}` : "—"}
                      {m.mrp_count > 1 && <div className="text-[0.625rem] text-[#5B6F6B]">{m.mrp_count - 1} old MRP{m.mrp_count > 2 ? "s" : ""}</div>}
                    </td>
                    <td className="px-2 md:px-6 py-3 text-[#1A2E2C] break-words text-sm md:text-base">
                      {m.default_supplier_name || <span className="text-[#B04A3A]">Unassigned</span>}
                      {m.other_suppliers?.length > 0 && (
                        <div className="text-xs text-[#5B6F6B] mt-0.5" data-testid={`other-suppliers-${m.id}`}>
                          Also from: {m.other_suppliers.join(", ")}
                        </div>
                      )}
                    </td>
                    <td className="px-1 md:px-6 py-3 text-right">
                      <div className="flex flex-col md:flex-row md:justify-end items-end md:items-center">
                      <button data-testid={`edit-medicine-${m.id}`} onClick={() => act.current.openEdit(m)} className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]">
                        <Pencil size={14} />
                      </button>
                      <button data-testid={`delete-medicine-${m.id}`} onClick={() => act.current.remove(m.id)} className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#F7E9E4] hover:text-[#B04A3A]">
                        <Trash2 size={14} />
                      </button>
                      </div>
                    </td>
                  </tr>
                  );
                })
              )
  ), [loading, medicines, selected, allMatching, filtered && medicines.length === 0]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-6xl">
        <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-4 mb-8">
          <div>
            <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Records</div>
            <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#1A2E2C]">Medicine database</h1>
            <p className="mt-2 text-[#5B6F6B] text-sm">The living library imported from Tally, plus anything added along the way.</p>
          </div>
          <div className="flex flex-wrap gap-3">
            <button
              data-testid="import-tally-btn"
              onClick={openTally}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#0F766E] bg-white text-sm text-[#0F766E] hover:bg-[#EAF3F1]"
            >
              <FileUp size={16} /> Import from Tally
            </button>
            <label className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] bg-white text-sm hover:bg-[#EAF3F1] cursor-pointer" data-testid="import-file-label">
              <Upload size={16} /> Import Excel (Marg, Busy)
              <input data-testid="import-file-input" type="file" accept=".csv,.xlsx,.xls,.txt,.tsv,.htm,.html" onChange={uploadFile} className="hidden" />
            </label>
            <button
              data-testid="challan-btn"
              onClick={() => setShowChallan(true)}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#0F766E] bg-white text-sm text-[#0F766E] hover:bg-[#EAF3F1]"
            >
              <ReceiptText size={16} /> Add from challan
            </button>
            {pendingChallans > 0 && (
              <Link to="/admin/challans" data-testid="pending-challans-btn" className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#E3BE62] bg-[#FFF8E6] text-sm font-medium text-[#7A5A10]">
                Pending challans <span className="px-2 rounded-full bg-[#B04A3A] text-white tabular-nums">{pendingChallans}</span>
              </Link>
            )}
            <button
              data-testid="import-paste-btn"
              onClick={() => setShowPaste(true)}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] bg-white text-sm hover:bg-[#EAF3F1]"
            >
              <ClipboardPaste size={16} /> Paste rows
            </button>
            <button
              data-testid="paste-salts-btn"
              onClick={() => setSaltPaste("")}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] bg-white text-sm hover:bg-[#EAF3F1]"
            >
              <ClipboardPaste size={16} /> Paste salts
            </button>
            <button
              data-testid="add-medicine-btn"
              onClick={openNew}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm hover:bg-[#115E59]"
            >
              <Plus size={16} /> Add medicine
            </button>
          </div>
        </div>

        <div className="relative max-w-md mb-6">
          <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
          <input
            data-testid="search-medicines"
            data-main-input
            value={qText}
            onChange={(e) => { const v = e.target.value; setQText(v); startTransition(() => setQ(v)); }}
            placeholder="Search by medicine or company…"
            className="w-full pl-11 pr-4 py-3 rounded-full bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2 mb-4" data-testid="medicine-filter">
          {[["all", "All", counts?.total], ["unassigned", "Unassigned", counts?.unassigned], ["assigned", "With supplier", counts?.assigned]].map(([k, label, n]) => (
            <button key={k} data-testid={`filter-${k}`} onClick={() => setShow(k)}
              className={`pill-btn px-4 py-1.5 text-sm border ${show === k ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#EAF3F1]"}`}>
              {label}{n != null && <span className="ml-1 opacity-75">({n.toLocaleString()})</span>}
            </button>
          ))}
          <button data-testid="find-duplicates-btn" onClick={() => loadDupes()}
            className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 text-sm border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1]">
            <Copy size={13} /> Find duplicates
          </button>
          <button data-testid="medicine-forms-btn" onClick={() => setShowForms(true)}
            className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 text-sm border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1]">
            <Pill size={13} /> Medicine forms
          </button>
          <button data-testid="recently-deleted-btn" onClick={openDeleted}
            className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 text-sm border border-dashed border-[#B7CBC7] bg-white text-[#5B6F6B] hover:bg-[#EAF3F1]">
            <Trash2 size={13} /> Recently deleted
          </button>
          <span className="text-xs text-[#5B6F6B] ml-1 hidden md:inline">
            Tip: click a row to select it, Ctrl+click to add more, Shift+click for a range, Ctrl+A for all.
          </span>
        </div>

        {(allLoadedSelected || allMatching) && total > medicines.length && (
          <div className="mb-3 rounded-xl bg-[#EAF3F1] px-4 py-2 text-sm text-[#1A2E2C]" data-testid="select-all-banner">
            {allMatching ? (
              <>All <b>{total.toLocaleString()}</b> matching medicines are selected.{" "}
                <button className="underline text-[#0F766E]" onClick={clearSelection}>Clear selection</button></>
            ) : (
              <>All <b>{medicines.length.toLocaleString()}</b> shown are selected.{" "}
                <button data-testid="select-all-matching" className="underline text-[#0F766E] font-medium" onClick={() => setAllMatching(true)}>
                  Select all {total.toLocaleString()} matching medicines</button></>
            )}
          </div>
        )}

        <div className="bg-white rounded-2xl border border-[#D9E6E3] overflow-hidden">
          <table className="w-full table-fixed md:table-auto">
            <thead className="bg-[#EAF3F1] text-left">
              <tr>
                <th className="pl-3 md:pl-4 pr-1 py-3 w-9 md:w-8">
                  <input type="checkbox" data-testid="select-all" aria-label="Select all"
                    checked={allMatching || allLoadedSelected} onChange={toggleAll}
                    className="w-4 h-4 accent-[#0F766E] cursor-pointer" />
                </th>
                <th className="px-2 md:px-6 py-3 text-xs uppercase tracking-wider text-[#5B6F6B] font-medium">Medicine</th>
                <th className="hidden md:table-cell px-3 py-3 text-xs uppercase tracking-wider text-[#5B6F6B] font-medium">Form</th>
                <th className="hidden md:table-cell px-6 py-3 text-xs uppercase tracking-wider text-[#5B6F6B] font-medium">Company</th>
                <th className="hidden lg:table-cell px-3 py-3 text-xs uppercase tracking-wider text-[#5B6F6B] font-medium">Packing</th>
                <th className="hidden lg:table-cell px-3 py-3 text-xs uppercase tracking-wider text-[#5B6F6B] font-medium text-right">MRP</th>
                <th className="px-2 md:px-6 py-3 text-xs uppercase tracking-wider text-[#5B6F6B] font-medium">
                  <span className="md:hidden">Supplier</span><span className="hidden md:inline">Default supplier</span></th>
                <th className="w-12 md:w-auto px-1 md:px-6 py-3"></th>
              </tr>
            </thead>
            <tbody data-testid="medicines-table">
              {tableRows}
            </tbody>
          </table>
        </div>
        {!loading && medicines.length > 0 && (
          <div className="mt-3 flex items-center justify-between text-sm text-[#5B6F6B]" data-testid="medicine-count">
            <span>Showing {medicines.length.toLocaleString()} of {total.toLocaleString()}</span>
            {medicines.length < total && (
              <button data-testid="load-more" onClick={loadMore} disabled={loadingMore}
                className="pill-btn px-5 py-2 border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1] disabled:opacity-50">
                {loadingMore ? "Loading…" : `Show ${Math.min(PAGE, total - medicines.length).toLocaleString()} more`}
              </button>
            )}
          </div>
        )}
        {selectedCount > 0 && <div className="h-24" />}
      </div>

      {selectedCount > 0 && (
        <div className="fixed bottom-20 md:bottom-4 left-1/2 -translate-x-1/2 z-30 w-[calc(100%-2rem)] max-w-3xl bg-white border border-[#D9E6E3] shadow-lg rounded-2xl px-4 py-3 flex flex-wrap items-center gap-3" data-testid="bulk-bar">
          <span className="inline-flex items-center gap-2 text-sm font-medium text-[#1A2E2C]">
            <CheckSquare size={16} className="text-[#0F766E]" /> {selectedCount.toLocaleString()} selected
          </span>
          <div className="flex items-center gap-2 ml-auto flex-wrap">
            <SupplierPicker suppliers={suppliers} value={bulkSupplier === "none" ? "" : bulkSupplier}
              onChange={(id) => setBulkSupplier(id || "")} placeholder="Set supplier…" testid="bulk-supplier-select"
              className="w-56 max-w-full" />
            <button type="button" data-testid="bulk-unassign" onClick={() => setBulkSupplier("none")}
              className={`pill-btn px-3 py-2 text-xs border ${bulkSupplier === "none" ? "border-[#B04A3A] text-[#B04A3A] bg-[#FBEFEC]" : "border-[#D9E6E3] text-[#5B6F6B] bg-white"}`}>
              Make unassigned</button>
            {bulkSupplier !== "" && (
              <button data-testid="bulk-supplier-apply" onClick={bulkSetSupplier} className="pill-btn px-4 py-2 text-sm bg-[#0F766E] text-white">Apply</button>
            )}
            <button data-testid="bulk-delete" onClick={bulkDelete}
              className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 text-sm bg-[#B04A3A] text-white hover:bg-[#963E30]">
              <Trash2 size={14} /> Delete
            </button>
            <button data-testid="bulk-clear" onClick={clearSelection} className="p-2 rounded-full hover:bg-[#EAF3F1]" aria-label="Clear selection"><X size={16} /></button>
          </div>
        </div>
      )}

      {showTally && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-4 overflow-y-auto py-8">
          <div className="bg-white rounded-3xl border border-[#D9E6E3] max-w-lg w-full p-8" data-testid="tally-dialog">
            <div className="flex items-center justify-between mb-4">
              <div>
                <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Tally Prime</div>
                <h3 className="font-serif text-3xl mt-1 text-[#1A2E2C]">Import purchase bills</h3>
              </div>
              <button type="button" onClick={() => setShowTally(false)} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
            </div>

            {!tallyResult ? (
              <>
                <p className="text-sm text-[#5B6F6B]">
                  The app reads your purchase bills and learns which item comes from which party (supplier).
                  An item bought from several parties is linked to all of them.
                </p>
                <div className="mt-4 rounded-2xl bg-[#F5FAF9] border border-[#D9E6E3] p-4 text-sm text-[#1A2E2C]">
                  <div className="font-medium mb-2">Easiest: pen drive</div>
                  <ol className="list-decimal pl-5 space-y-1 text-[#3E4F4C]">
                    <li>Keep the <b>Tally-Export</b> folder (from the app's download) on a pen drive</li>
                    <li>On the Tally computer, with Tally open: double-click <b>Export-From-Tally.bat</b></li>
                    <li>Choose the <b>Stockbook-Tally-….zip</b> file it saved on the pen drive below</li>
                  </ol>
                  <div className="text-xs text-[#5B6F6B] mt-1">
                    One-time in Tally: F1 → Settings → Connectivity → Client/Server configuration → "TallyPrime acts as: Both", Port 9000.
                  </div>
                  <details className="mt-3">
                    <summary className="cursor-pointer text-[#0F766E] font-medium">Or export by hand from Tally</summary>
                    <ol className="list-decimal pl-5 space-y-1 text-[#3E4F4C] mt-2">
                      <li>In <b>Gateway of Tally</b>, press <b>Alt+E</b> (Export) → <b>Transactions</b></li>
                      <li>Voucher type: <b>Purchase</b> (or All Vouchers)</li>
                      <li>Period: choose the From – To dates (for example the whole year)</li>
                      <li><b>File Format</b>: <b>XML (Data Interchange)</b>, and note the folder it saves to</li>
                      <li>Press <b>Send</b>, then choose that <b>.xml</b> file below</li>
                    </ol>
                    <div className="text-xs text-[#5B6F6B] mt-2">A Day Book XML export works too: only purchase bills are read, sales and other vouchers are skipped.</div>
                  </details>
                </div>

                <label className="mt-5 block">
                  <span className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">File from Tally (.zip or .xml)</span>
                  <input
                    data-testid="tally-file-input"
                    type="file"
                    accept=".zip,.xml"
                    onChange={(e) => setTallyFile(e.target.files?.[0] || null)}
                    className="block w-full text-sm file:mr-3 file:px-4 file:py-2 file:rounded-full file:border-0 file:bg-[#EAF3F1] file:text-[#1A2E2C]"
                  />
                </label>
                <label className="mt-4 flex items-start gap-2 text-sm text-[#3E4F4C]">
                  <input type="checkbox" className="mt-1" checked={tallyUpdateDefaults} onChange={(e) => setTallyUpdateDefaults(e.target.checked)} />
                  <span>
                    Also change existing default suppliers to the party with the most bills.
                    <span className="block text-xs text-[#5B6F6B]">Leave unticked to keep the defaults you already set. New items always get the most-used party.</span>
                  </span>
                </label>
                <div className="mt-6 flex justify-end gap-3">
                  <button onClick={() => setShowTally(false)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
                  <button
                    data-testid="tally-import-submit"
                    disabled={!tallyFile || tallyBusy}
                    onClick={submitTally}
                    className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white disabled:opacity-40"
                  >
                    {tallyBusy ? "Reading bills…" : "Import"}
                  </button>
                </div>
              </>
            ) : (
              <div data-testid="tally-result">
                <div className="text-[#1A2E2C] font-medium">Import complete ✓</div>
                <ul className="mt-3 space-y-1.5 text-sm text-[#3E4F4C]">
                  <li>Purchase bills read: <b>{tallyResult.bills_found}</b>
                    {tallyResult.bills_already_imported > 0 && <span className="text-[#5B6F6B]"> ({tallyResult.bills_already_imported} were already imported earlier, skipped)</span>}
                  </li>
                  <li>New suppliers (parties) added: <b>{tallyResult.new_suppliers}</b></li>
                  <li>New items added: <b>{tallyResult.new_medicines}</b>
                    {tallyResult.stock_items_found > 0 && <span className="text-[#5B6F6B]"> (Tally has {tallyResult.stock_items_found} stock items)</span>}
                  </li>
                  <li>New item–supplier links: <b>{tallyResult.links}</b></li>
                  <li>Default suppliers set: <b>{tallyResult.defaults_set}</b></li>
                </ul>
                <div className="mt-6 flex justify-end">
                  <button onClick={() => setShowTally(false)} className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white">Done</button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {showForm && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-4">
          <form onSubmit={submit} className="bg-white rounded-3xl border border-[#D9E6E3] max-w-md w-full p-6 sm:p-8 max-h-[92vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-6">
              <div>
                <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Medicine</div>
                <h3 className="font-serif text-3xl mt-1 text-[#1A2E2C]">{editing ? "Edit" : "New"}</h3>
              </div>
              <button type="button" onClick={() => setShowForm(false)} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
            </div>
            <div className="space-y-4">
              <div className="grid grid-cols-[minmax(0,1fr)_6.5rem] gap-3">
                <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] -mb-1" htmlFor="medicine-name">Name</label>
                <span className="text-xs uppercase tracking-wider text-[#5B6F6B] -mb-1">Form</span>
                <input id="medicine-name" data-testid="medicine-name-input" required value={form.title} onChange={(e) => setForm({ ...form, title: capFirst(e.target.value) })}
                  onBlur={() => { const s = splitName(form.title); if (!editing && s.form && (!form.form || form.form === s.form)) setForm({ ...form, title: s.title, form: s.form, pack: form.pack || s.pack }); }}
                  className="w-full min-w-0 px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
                <FormInput data-testid="medicine-form-input" value={form.form} onChange={(v) => setForm((f) => ({ ...f, form: v }))} className="w-full px-3 py-3 rounded-xl" />
                {editing && editing.title != null && editing.name !== form.title && <p className="col-span-2 -mt-1 text-xs text-[#5B6F6B] [overflow-wrap:anywhere]">Full name (as in Tally): {editing.name}</p>}
              </div>
              <div>
                <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Company</label>
                <CompanyInput testid="medicine-company-input" value={form.company} onChange={(v) => setForm({ ...form, company: v })}
                  placeholder="" className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Packing</label>
                  <input data-testid="medicine-pack-input" value={form.pack} onChange={(e) => setForm({ ...form, pack: e.target.value })}
                    placeholder="e.g. 15" className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
                </div>
                <div>
                  <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">MRP (₹)</label>
                  <input data-testid="medicine-mrp-input" value={form.mrp} inputMode="decimal" onChange={(e) => setForm({ ...form, mrp: e.target.value })}
                    placeholder="e.g. 268.12" className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
                </div>
                <p className="col-span-2 -mt-1 text-xs text-[#5B6F6B]">A new MRP becomes the current one; the old MRP is kept below.</p>
              </div>
              <div>
                <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Salt (for substitutes)</label>
                <input data-testid="medicine-salt-input" value={form.salt} onChange={(e) => setForm({ ...form, salt: e.target.value })}
                  placeholder="e.g. Paracetamol 650" className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
                <label className="mt-2 inline-flex items-center gap-2 text-sm text-[#1A2E2C]">
                  <input type="checkbox" checked={form.h1} onChange={(e) => setForm({ ...form, h1: e.target.checked })} className="h-4 w-4 accent-[#0F766E]" data-testid="medicine-h1-input" />
                  Schedule H1 medicine (sales go in the H1 register)
                </label>
              </div>
              {mrps.length > 0 && (
                <div data-testid="medicine-mrp-history">
                  <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">MRP history</label>
                  <ul className="rounded-xl border border-[#D9E6E3] divide-y divide-[#D9E6E3] text-sm">
                    {mrps.map((h, i) => (
                      <li key={h.id} className="flex items-center justify-between gap-2 px-3 py-2">
                        <span className={i === 0 ? "font-semibold text-[#1A2E2C]" : "text-[#5B6F6B]"}>
                          ₹{h.mrp}{i === 0 && <span className="ml-2 text-[0.625rem] uppercase tracking-wider text-[#0F766E]">current</span>}
                        </span>
                        <span className="text-xs text-[#5B6F6B] ml-auto">
                          {new Date(h.set_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}
                          {h.source ? ` · ${h.source}` : ""}
                        </span>
                        <button type="button" onClick={() => removeMrp(h)} title="Remove this MRP" data-testid={`remove-mrp-${h.id}`}
                          className="p-1 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"><X size={13} /></button>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <div>
                <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Default supplier</label>
                <SupplierPicker suppliers={suppliers} value={form.default_supplier_id}
                  onChange={setDefault}
                  placeholder="Search supplier… (empty = Unassigned)" emptyLabel="— Unassigned —" testid="medicine-supplier-select" />
              </div>
              <div data-testid="medicine-also-from">
                <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Also available from</label>
                {form.other_supplier_ids.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 mb-2">
                    {form.other_supplier_ids.map((id) => (
                      <span key={id} className="inline-flex items-center gap-1 pl-3 pr-1 py-1 rounded-full bg-[#EAF3F1] text-xs text-[#1A2E2C]" data-testid={`also-from-${id}`}>
                        {supName(id)}
                        <button type="button" title="Remove" data-testid={`remove-also-from-${id}`}
                          onClick={() => setForm((f) => ({ ...f, other_supplier_ids: f.other_supplier_ids.filter((x) => x !== id) }))}
                          className="p-0.5 rounded-full hover:bg-white text-[#5B6F6B] hover:text-[#B04A3A]"><X size={12} /></button>
                        <button type="button" title="Make default" data-testid={`make-default-${id}`}
                          onClick={() => setDefault(id)}
                          className="px-1.5 rounded-full hover:bg-white text-[0.625rem] text-[#0F766E] underline">default</button>
                      </span>
                    ))}
                  </div>
                )}
                <SupplierPicker key={form.other_supplier_ids.join(",")}
                  suppliers={suppliers.filter((s) => s.id !== form.default_supplier_id && !form.other_supplier_ids.includes(s.id))}
                  value="" onChange={(id) => id && setForm((f) => ({ ...f, other_supplier_ids: [...f.other_supplier_ids, id] }))}
                  placeholder="Add another supplier…" testid="medicine-add-also-from" />
              </div>
            </div>
            <div className="mt-8 flex justify-end gap-3">
              <button type="button" onClick={() => setShowForm(false)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button data-testid="save-medicine-btn" data-save-shortcut type="submit" className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white">Save</button>
            </div>
          </form>
        </div>
      )}

      {showForms && <MedicineForms onClose={() => setShowForms(false)} onChanged={() => { quietReload(); }} />}
      {dupes && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-0 sm:px-4" data-testid="duplicates-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-2xl w-full flex flex-col max-h-[95vh]">
            <div className="p-5 sm:p-7 pb-3 border-b border-[#D9E6E3]">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Medicines</div>
                  <h3 className="font-serif text-3xl mt-1 text-[#1A2E2C]">Duplicates</h3>
                </div>
                <button onClick={() => setDupes(null)} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
              </div>
              <p className="text-sm text-[#5B6F6B] mt-1">
                {dupes.total.toLocaleString()} group{dupes.total === 1 ? "" : "s"} of names that differ only in spaces, dashes or brackets, or by TAB / CAP (those are unticked: check them first).
                Pick the one to <b>keep</b>; the others are merged into it (suppliers, board items and barcodes move over).
              </p>
            </div>
            <div className="flex-1 overflow-y-auto p-4 sm:p-6 pt-0 sm:pt-0 space-y-3">
              {dupes.groups.length > 0 && (
                <label className="sticky top-0 z-10 -mx-4 sm:-mx-6 px-4 sm:px-6 py-3 bg-white border-b border-[#D9E6E3] flex items-center gap-2.5 text-sm font-medium text-[#1A2E2C] cursor-pointer" data-testid="dup-select-all-row">
                  <input type="checkbox" checked={allDupsOn} onChange={(e) => selectAllDups(e.target.checked)} data-testid="dup-select-all" className="w-4 h-4 accent-[#0F766E]" />
                  Select all
                  <span className="text-xs font-normal text-[#5B6F6B]">({dupes.groups.length.toLocaleString()} groups shown{dupes.total > dupes.groups.length ? ` of ${dupes.total.toLocaleString()}` : ""})</span>
                </label>
              )}
              {dupes.groups.length === 0 && <div className="text-sm text-[#5B6F6B] py-10 text-center">No duplicates found.</div>}
              {dupes.groups.map((g) => {
                const c = dupChoice[g.key] || {};
                return (
                  <div key={g.key} className={`rounded-2xl border p-3 ${c.off ? "border-[#D9E6E3] bg-[#F5FAF9]" : "border-[#BBD6D0]"}`} data-testid={`dup-group-${g.key}`}>
                    <label className="flex items-center gap-2 text-xs text-[#5B6F6B] mb-2 cursor-pointer">
                      <input type="checkbox" checked={!c.off} onChange={() => setChoice(g.key, { off: !c.off })} data-testid={`dup-on-${g.key}`} />
                      Merge this group
                      {g.different_companies && (
                        <span className="inline-flex items-center gap-1 text-[#B04A3A]"><AlertTriangle size={12} /> different companies — check first</span>
                      )}
                      {g.similar && !g.different_companies && (
                        <span className="inline-flex items-center gap-1 text-[#B07A2A]" data-testid={`dup-similar-${g.key}`}><AlertTriangle size={12} /> names differ a little (TAB / CAP) — check first</span>
                      )}
                    </label>
                    <ul className="space-y-1.5">
                      {g.medicines.map((m) => {
                        const keep = c.keep === m.id;
                        const merging = !c.off && !keep && !c.skip?.has(m.id);
                        return (
                          <li key={m.id} className={`flex items-start gap-2.5 rounded-xl px-3 py-2 ${keep ? "bg-[#E3F1EF]" : "bg-white border border-[#D9E6E3]"}`}>
                            <input type="radio" name={`keep-${g.key}`} checked={keep} onChange={() => setChoice(g.key, { keep: m.id })}
                              className="mt-1 accent-[#0F766E]" data-testid={`dup-keep-${m.id}`} title="Keep this one" />
                            <div className="min-w-0 flex-1">
                              <div className={`text-sm font-medium [overflow-wrap:anywhere] ${merging ? "text-[#7E928E] line-through decoration-[#B7CBC7]" : "text-[#1A2E2C]"}`}><MedName name={m.name} id={m.id} /></div>
                              <div className="text-[0.6875rem] text-[#5B6F6B] mt-0.5">
                                {[m.company, m.default_supplier_name ? `Supplier: ${m.default_supplier_name}` : "No supplier",
                                  m.other_suppliers?.length ? `also ${m.other_suppliers.join(", ")}` : "",
                                  m.bills ? `${m.bills} bills` : "", m.entries ? `${m.entries} board items` : ""].filter(Boolean).join(" · ")}
                              </div>
                            </div>
                            {keep ? (
                              <span className="text-[0.625rem] uppercase tracking-wider font-semibold text-[#115E59] mt-1">Keep</span>
                            ) : !c.off && (
                              <button type="button" onClick={() => toggleSkip(g.key, m.id)} data-testid={`dup-skip-${m.id}`}
                                className="text-[0.6875rem] text-[#0F766E] underline mt-0.5 shrink-0">
                                {c.skip?.has(m.id) ? "Merge it" : "Not a duplicate"}
                              </button>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                );
              })}
              {dupes.groups.length < dupes.total && (
                <button onClick={() => loadDupes(true)} disabled={dupBusy} className="w-full pill-btn px-4 py-2.5 border border-[#D9E6E3] text-sm disabled:opacity-50">
                  {dupBusy ? "Loading…" : `Show more (${(dupes.total - dupes.groups.length).toLocaleString()} more groups)`}
                </button>
              )}
            </div>
            <div className="p-4 sm:p-5 border-t border-[#D9E6E3] flex items-center justify-between gap-3">
              <span className="text-xs text-[#5B6F6B]">
                {(() => { const p = dupPlan(); const n = p.reduce((t, x) => t + x.merge_ids.length, 0); return `${n} to merge in ${p.length} group${p.length === 1 ? "" : "s"}`; })()}
              </span>
              <div className="flex gap-2">
                <button onClick={() => setDupes(null)} data-esc-close className="pill-btn px-4 py-2.5 border border-[#D9E6E3] text-sm">Close</button>
                <button onClick={mergeDupes} disabled={dupBusy || dupPlan().length === 0} data-testid="merge-duplicates-btn"
                  className="pill-btn px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">Merge selected</button>
              </div>
            </div>
          </div>
        </div>
      )}

      {deletedList && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-4" data-testid="deleted-dialog">
          <div className="bg-white rounded-3xl border border-[#D9E6E3] max-w-lg w-full p-6 sm:p-8 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between mb-2">
              <div>
                <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Medicines</div>
                <h3 className="font-serif text-3xl mt-1 text-[#1A2E2C]">Recently deleted</h3>
              </div>
              <button onClick={() => setDeletedList(null)} data-esc-close className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
            </div>
            <p className="text-sm text-[#5B6F6B] mb-4">These stay deleted: Tally sync won't add them back. Bring one back if it was deleted by mistake.</p>
            {deletedList.batches.length === 0 && <div className="text-sm text-[#5B6F6B] py-6 text-center">Nothing deleted.</div>}
            <ul className="space-y-2">
              {deletedList.batches.map((b) => (
                <li key={b.batch} className="flex items-start justify-between gap-3 rounded-xl border border-[#D9E6E3] px-4 py-3" data-testid={`deleted-${b.batch}`}>
                  <div className="min-w-0">
                    <div className="text-sm font-medium text-[#1A2E2C]">
                      {b.count} medicine{b.count === 1 ? "" : "s"}{b.merged ? " merged" : ""}
                      <span className="font-normal text-xs text-[#5B6F6B] ml-2">{new Date(b.deleted_at).toLocaleString()}</span>
                    </div>
                    <div className="text-xs text-[#5B6F6B] mt-0.5 [overflow-wrap:anywhere]">
                      {b.names.slice(0, 5).join(", ")}{b.count > 5 ? ` and ${b.count - 5} more` : ""}
                    </div>
                  </div>
                  <button onClick={() => undoDelete(b.batch)} data-testid={`bring-back-${b.batch}`}
                    className="pill-btn shrink-0 px-3 py-1.5 text-xs bg-[#0F766E] text-white">Bring back</button>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}

      {saltPaste !== null && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-3xl border border-[#D9E6E3] max-w-2xl w-full p-8">
            <div className="flex items-center justify-between mb-2">
              <div>
                <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Substitutes</div>
                <h3 className="font-serif text-3xl mt-1 text-[#1A2E2C]">Paste salts</h3>
              </div>
              <button onClick={() => setSaltPaste(null)} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
            </div>
            <p className="text-sm text-[#5B6F6B] mb-4">
              One medicine per line: the name, then its salt — copied from two Excel columns, or separated by <span className="font-mono">;</span>.
              Add a third column <span className="font-mono">H1</span> for Schedule H1 medicines. Medicines with the same salt then show as substitutes.
            </p>
            <textarea data-testid="salt-paste-textarea" value={saltPaste} onChange={(e) => setSaltPaste(e.target.value)} rows={10}
              placeholder={"Dolo 650 ; Paracetamol 650\nCalpol 650 ; Paracetamol 650\nAzithral 500 ; Azithromycin 500 ; H1"}
              className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] font-mono text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
            <div className="mt-6 flex justify-end gap-3">
              <button onClick={() => setSaltPaste(null)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button data-testid="salt-paste-save" className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white" onClick={async () => {
                try {
                  const { data } = await api.post("/medicines-salt/paste", { text: saltPaste });
                  toast.success(`Salt saved for ${data.updated} medicine${data.updated === 1 ? "" : "s"}` +
                    (data.not_found_count ? ` — ${data.not_found_count} not found: ${data.not_found.slice(0, 5).join(", ")}` : ""), { duration: 8000 });
                  setSaltPaste(null); quietReload();
                } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
              }}>Save</button>
            </div>
          </div>
        </div>
      )}

      {showChallan && <AddChallans onClose={() => setShowChallan(false)} />}
      {showPaste && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-4">
          <div className="bg-white rounded-3xl border border-[#D9E6E3] max-w-2xl w-full p-8">
            <div className="flex items-center justify-between mb-2">
              <div>
                <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Import</div>
                <h3 className="font-serif text-3xl mt-1 text-[#1A2E2C]">Paste rows</h3>
              </div>
              <button onClick={() => setShowPaste(false)} className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
            </div>
            <p className="text-sm text-[#5B6F6B] mb-4">Comma-separated: <span className="font-mono">medicine_name, company, supplier</span> (one per line).</p>
            <textarea
              data-testid="paste-textarea"
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              rows={10}
              placeholder={"Paracetamol 500, Cipla, Cipla Distributors\nAmoxicillin, GSK, MedPlus"}
              className="w-full px-4 py-3 rounded-xl bg-white border border-[#D9E6E3] font-mono text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"
            />
            <div className="mt-6 flex justify-end gap-3">
              <button onClick={() => setShowPaste(false)} data-esc-close className="pill-btn px-5 py-2.5 border border-[#D9E6E3]">Cancel</button>
              <button data-testid="paste-import-btn" onClick={submitPaste} className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white">Import</button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

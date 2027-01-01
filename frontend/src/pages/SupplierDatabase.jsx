import React, { useEffect, useState, useCallback } from "react";
import { seenOf } from "../lib/conflict";
import { useLiveRefresh } from "../lib/live";
import AppShell from "../components/AppShell";
import SupplierPicker from "../components/SupplierPicker";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Plus, Trash2, GitMerge, Phone, Contact, Pencil } from "lucide-react";
import { canPickContact, pickContact } from "../lib/device";
import { CATEGORIES } from "../lib/categories";
import { byName } from "../lib/sort";

// Every supplier with its sections, to check and change them in one place
function SuppliersBySection({ suppliers, onChange }) {
  const [q, setQ] = useState("");
  const [only, setOnly] = useState(""); // "" all, "none" not set, or a section id
  const count = (id) => suppliers.filter((s) => (id === "none" ? !s.deals_in?.length : s.deals_in?.includes(id))).length;
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = suppliers.filter((s) => (!only || (only === "none" ? !s.deals_in?.length : s.deals_in?.includes(only)))
    && words.every((w) => s.name.toLowerCase().includes(w))).sort(byName);
  const chip = (id, label) => (
    <button key={id} type="button" onClick={() => setOnly(only === id ? "" : id)} data-testid={`deals-filter-${id || "all"}`}
      className={`px-2.5 py-1 rounded-full border text-[0.6875rem] ${only === id ? "bg-[#1A2E2C] text-white border-[#1A2E2C]" : "bg-white border-[#D9E6E3] text-[#41524F]"}`}>
      {label} ({id ? count(id) : suppliers.length})
    </button>
  );
  return (
    <details className="mt-5 rounded-2xl border border-[#D9E6E3] p-4" data-testid="suppliers-by-section">
      <summary className="cursor-pointer text-sm font-medium text-[#1A2E2C]">
        Sections of all suppliers <span className="text-xs text-[#5B6F6B] font-normal">— what each one deals in (a section on the board shows only its suppliers)</span>
      </summary>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {chip("", "All")}
        {CATEGORIES.map((c) => chip(c.id, (["veterinary", "homeopathy", "milk"].includes(c.id) ? c.short : c.label)))}
        {chip("none", "Not set")}
      </div>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a supplier…" data-testid="deals-search"
        className="mt-3 w-full max-w-sm px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
      <div className="mt-3 max-h-[26rem] overflow-y-auto divide-y divide-[#E5EFED]">
        {shown.map((s) => (
          <div key={s.id} className="py-2 flex flex-wrap items-center justify-between gap-2" data-testid={`deals-row-${s.id}`}>
            <span className="text-sm text-[#1A2E2C] break-words min-w-0">{s.name}</span>
            <DealsInChips value={s.deals_in || []} onChange={(v) => onChange(s, v)} testid={`deals-row-chips-${s.id}`} />
          </div>
        ))}
        {shown.length === 0 && <div className="py-3 text-sm text-[#5B6F6B]">No suppliers here.</div>}
      </div>
      <p className="text-xs text-[#5B6F6B] mt-2">Suppliers with nothing set show in every section. New suppliers from Tally start with nothing set.</p>
    </details>
  );
}

// Tap the board sections a supplier deals in (any number of them)
function DealsInChips({ value = [], onChange, testid }) {
  return (
    <div className="flex flex-wrap gap-1.5" data-testid={testid}>
      {CATEGORIES.map((c) => {
        const on = value.includes(c.id);
        return (
          <button key={c.id} type="button" aria-pressed={on} data-testid={`${testid}-${c.id}`}
            onClick={() => onChange(on ? value.filter((x) => x !== c.id) : [...value, c.id])}
            className="px-3 py-1 rounded-full border text-xs font-medium transition-colors"
            style={on ? { color: "white", backgroundColor: c.color, borderColor: c.color } : { color: c.color, backgroundColor: c.bg, borderColor: c.bg }}>
            {on ? "✓ " : ""}{(["veterinary", "homeopathy", "milk"].includes(c.id) ? c.short : c.label)}
          </button>
        );
      })}
    </div>
  );
}

// "HIND PHARMACEUTICAL TRADERS" and "Hind Pharmaceutical Traders (NEW)" -> same key
const supplierKey = (name) =>
  name.toLowerCase().replace(/\(.*?\)/g, " ").replace(/\b(new|old)\b/g, " ").replace(/[^a-z0-9]/g, "");

function likelyDuplicates(suppliers) {
  const groups = {};
  suppliers.forEach((s) => {
    const k = supplierKey(s.name);
    if (k) (groups[k] = groups[k] || []).push(s);
  });
  return Object.values(groups).filter((g) => g.length > 1);
}

/** Every supplier: find, add, rename, WhatsApp number, what it deals in, delete and merge. */
export default function SupplierDatabase() {
  const [suppliers, setSuppliers] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [supplierName, setSupplierName] = useState("");
  const [newDeals, setNewDeals] = useState([]);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/suppliers");
      setSuppliers(data); setLoaded(true);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  }, []);

  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load); // suppliers changed on another phone or computer show here at once

  // ---- Supplier WhatsApp numbers ----
  const [phoneEdit, setPhoneEdit] = useState({}); // id -> text being typed
  const savePhone = async (s, typed) => {
    const phone = (typed ?? phoneEdit[s.id] ?? s.phone ?? "").trim();
    try {
      const { data } = await api.put(`/suppliers/${s.id}`, { phone }, { seen: seenOf(s, "phone") });
      setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, ...data } : x)));
      setPhoneEdit((p) => { const n = { ...p }; delete n[s.id]; return n; });
      toast.success(phone ? `WhatsApp number saved for ${s.name}` : "Number removed");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const [nameEdit, setNameEdit] = useState(null); // { id, text }: supplier being renamed
  const saveName = async (s) => {
    const name = (nameEdit?.text || "").replace(/\s+/g, " ").trim();
    if (!name) { toast.error("Type the supplier name"); return; }
    if (name === s.name) { setNameEdit(null); return; }
    try {
      const { data } = await api.put(`/suppliers/${s.id}`, { name }, { seen: seenOf(s, "name") });
      setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, ...data } : x)).sort(byName));
      setNameEdit(null);
      toast.success(`Renamed to ${data.name}`);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const saveDeals = async (s, deals_in) => {
    setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, deals_in } : x)));
    try {
      const { data } = await api.put(`/suppliers/${s.id}`, { deals_in }, { seen: seenOf(s, "deals_in") });
      setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, ...data } : x)));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); load(); }
  };
  const phoneFromContacts = async (s) => {
    try {
      const c = await pickContact();
      if (!c) return;
      if (!c.phone) { toast.error(`${c.name || "That contact"} has no phone number`); return; }
      await savePhone(s, c.phone);
    } catch (err) { toast.error("Couldn't open the contacts: " + (err?.message || "not allowed")); }
  };

  const addSupplier = async (e) => {
    e.preventDefault();
    if (!supplierName.trim()) return;
    try {
      await api.post("/suppliers", { name: supplierName, deals_in: newDeals });
      setSupplierName(""); setNewDeals([]); load(); toast.success("Supplier added");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const deleteSupplier = async (id) => {
    if (!window.confirm("Delete this supplier? Medicines will become unassigned.")) return;
    try { await api.delete(`/suppliers/${id}`, { seen: seenOf(suppliers.find((x) => x.id === id), "name", "phone") }); load(); } catch (err) { toast.error(err.keptTheirs ? err.response.data.detail : "Failed"); if (err.keptTheirs) load(); }
  };

  const [pickedSupplier, setPickedSupplier] = useState("");
  const [mergeFrom, setMergeFrom] = useState("");
  const [mergeInto, setMergeInto] = useState("");

  const mergeSuppliers = async (fromId, intoId) => {
    const from = suppliers.find((s) => s.id === fromId);
    const into = suppliers.find((s) => s.id === intoId);
    if (!from || !into || fromId === intoId) return;
    if (!window.confirm(`Merge "${from.name}" into "${into.name}"?\n\nAll medicines and today's items under "${from.name}" will move to "${into.name}", and "${from.name}" will be removed.`)) return;
    try {
      const { data } = await api.post(`/suppliers/${fromId}/merge`, { into_id: intoId });
      toast.success(`Merged into ${data.kept}`);
      setMergeFrom(""); setMergeInto("");
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-6xl">
        <div className="mb-8">
          <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Records</div>
          <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#1A2E2C]">Supplier database</h1>
          <p className="mt-2 text-[#5B6F6B] text-sm" data-testid="supplier-count">
            Columns on the daily board{loaded && <> · {suppliers.length.toLocaleString()} suppliers</>}.
          </p>
        </div>
        <section className="bg-white rounded-2xl border border-[#D9E6E3] p-4 sm:p-6" data-testid="suppliers-card">
          <div className="grid md:grid-cols-2 gap-4">
            <div>
              <div className="text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Find a supplier</div>
              <SupplierPicker suppliers={suppliers} value={pickedSupplier} onChange={setPickedSupplier} placeholder="Type a supplier name…" testid="supplier-find" />
              {(() => {
                const s = suppliers.find((x) => x.id === pickedSupplier);
                if (!s) return <div className="text-xs text-[#5B6F6B] mt-2">Pick one to set what it deals in, add its WhatsApp number or delete it.</div>;
                return (
                  <div className="mt-3 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] p-3" data-testid={`supplier-${s.id}`}>
                    {nameEdit?.id === s.id ? (
                      <div data-testid={`supplier-rename-${s.id}`}>
                        <div className="flex flex-wrap items-center gap-2">
                          <input autoFocus value={nameEdit.text} data-testid={`supplier-name-input-${s.id}`}
                            onChange={(e) => setNameEdit({ id: s.id, text: e.target.value })}
                            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveName(s); } else if (e.key === "Escape") { e.preventDefault(); setNameEdit(null); } }}
                            className="flex-1 min-w-[10rem] px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm font-medium text-[#1A2E2C] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
                          <button type="button" onClick={() => saveName(s)} data-testid={`supplier-name-save-${s.id}`}
                            className="pill-btn px-4 py-1.5 text-xs bg-[#0F766E] text-white">Save</button>
                          <button type="button" onClick={() => setNameEdit(null)}
                            className="pill-btn px-4 py-1.5 text-xs border border-[#D9E6E3] bg-white">Cancel</button>
                        </div>
                        <div className="text-[0.6875rem] text-[#5B6F6B] mt-1">The new name shows everywhere. Tally bills with the old name still go to this supplier.</div>
                      </div>
                    ) : (
                      <div className="flex items-start gap-2">
                        <div className="text-[#1A2E2C] font-medium break-words min-w-0">{s.name}</div>
                        <button type="button" onClick={() => setNameEdit({ id: s.id, text: s.name })} data-testid={`supplier-name-edit-${s.id}`}
                          title="Edit name" aria-label="Edit name"
                          className="shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-xs text-[#0F766E] hover:bg-[#EAF3F1]">
                          <Pencil size={13} /> Edit
                        </button>
                      </div>
                    )}
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <Phone size={14} strokeWidth={1.75} className={s.phone ? "text-[#115E59]" : "text-[#A9BFBA]"} />
                      <input value={phoneEdit[s.id] ?? s.phone ?? ""} inputMode="tel" placeholder="WhatsApp number"
                        data-testid={`supplier-phone-${s.id}`}
                        onChange={(e) => setPhoneEdit((p) => ({ ...p, [s.id]: e.target.value }))}
                        onKeyDown={(e) => { if (e.key === "Enter") savePhone(s); }}
                        className="flex-1 min-w-[8rem] max-w-[14rem] px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm" />
                      {canPickContact() && (
                        <button type="button" onClick={() => phoneFromContacts(s)} data-testid={`contact-${s.id}`} title="Pick from contacts"
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-xs text-[#0F766E] hover:bg-[#EAF3F1]">
                          <Contact size={14} strokeWidth={1.75} /> Contacts
                        </button>
                      )}
                      {phoneEdit[s.id] !== undefined && phoneEdit[s.id] !== (s.phone || "") && (
                        <button onClick={() => savePhone(s)} data-testid={`save-phone-${s.id}`}
                          className="pill-btn px-4 py-1.5 text-xs bg-[#0F766E] text-white">Save</button>
                      )}
                      <button data-testid={`delete-supplier-${s.id}`} onClick={async () => { await deleteSupplier(s.id); setPickedSupplier(""); }}
                        className="ml-auto inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs text-[#B04A3A] hover:bg-[#F7E9E4]">
                        <Trash2 size={13} /> Delete
                      </button>
                    </div>
                    <div className="mt-3">
                      <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B] mb-1">Deals in</div>
                      <DealsInChips value={s.deals_in || []} onChange={(v) => saveDeals(s, v)} testid={`supplier-deals-${s.id}`} />
                    </div>
                  </div>
                );
              })()}
            </div>
            <div>
              <div className="text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Add a supplier</div>
              <form onSubmit={addSupplier} className="flex gap-2">
                <input data-testid="supplier-name-input" value={supplierName} onChange={(e) => setSupplierName(e.target.value)} placeholder="Supplier name"
                  className="flex-1 min-w-0 px-4 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
                <button data-testid="add-supplier-btn" type="submit" className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 bg-[#0F766E] text-white text-sm">
                  <Plus size={15} /> Add
                </button>
              </form>
              <div className="mt-3">
                <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B] mb-1">Deals in <span className="normal-case tracking-normal">(tap one or more)</span></div>
                <DealsInChips value={newDeals} onChange={setNewDeals} testid="new-supplier-deals" />
              </div>
            </div>
          </div>

          <SuppliersBySection suppliers={suppliers} onChange={saveDeals} />

          {/* Merge suppliers that are the same (e.g. old + "(NEW)" ledger in Tally) */}
          <div className="mt-5 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4" data-testid="merge-suppliers">
            <div className="flex items-center gap-2 text-[#1A2E2C] font-medium text-sm">
              <GitMerge size={15} /> Same supplier, two names?
            </div>
            <div className="mt-3 grid md:grid-cols-[1fr_1fr_auto] gap-2 text-sm">
              <SupplierPicker suppliers={suppliers} value={mergeFrom} onChange={setMergeFrom} placeholder="Merge this supplier…" testid="merge-from" />
              <SupplierPicker suppliers={suppliers} value={mergeInto} onChange={setMergeInto} exclude={mergeFrom} placeholder="…into this one (keep)" testid="merge-into" />
              <button data-testid="merge-btn" disabled={!mergeFrom || !mergeInto} onClick={() => mergeSuppliers(mergeFrom, mergeInto)}
                className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40">Merge</button>
            </div>
            {likelyDuplicates(suppliers).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-sm text-[#0F766E]">Look alike: {likelyDuplicates(suppliers).length} possible pairs</summary>
                {likelyDuplicates(suppliers).map((group) => (
                  <div key={group.map((s) => s.id).join()} className="mt-2 rounded-xl bg-white border border-[#D9E6E3] p-3 text-sm" data-testid="duplicate-suggestion">
                    <div className="text-[#1A2E2C]">{group.map((s) => s.name).join("  ·  ")}</div>
                    <div className="flex flex-wrap gap-2 mt-2">
                      {group.map((keep) => (
                        <button key={keep.id} data-testid={`keep-${keep.id}`}
                          onClick={async () => { for (const other of group.filter((s) => s.id !== keep.id)) await mergeSuppliers(other.id, keep.id); }}
                          className="pill-btn px-3 py-1.5 border border-[#0F766E] text-[#0F766E] text-xs hover:bg-[#0F766E] hover:text-white">
                          Keep "{keep.name}"
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </details>
            )}
          </div>
        </section>
      </div>
    </AppShell>
  );
}

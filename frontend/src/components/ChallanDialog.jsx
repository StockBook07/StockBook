import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Plus, ReceiptText, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { paise, typedPrice } from "../lib/money";
import { api, formatApiError } from "../lib/api";
import CompanyInput from "./CompanyInput";
import { companyAndPack } from "../lib/challan/challanParse";
import { keepDraft, removeChallan, stillPending } from "../lib/challan/pending";
import { quickUndoToast } from "../lib/undo";
import SupplierPicker from "./SupplierPicker";
import MedName from "./MedName";
import NameForm from "./NameForm";
import { medText } from "../lib/medIndex";

const field = "w-full min-w-0 px-2.5 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
const option = "px-2.5 py-1 rounded-full border border-[#D9E6E3] bg-white text-[#1A2E2C]";
const NEW = "new-supplier";
let nextKey = 1;
const emptyRow = () => ({ key: nextKey++, include: true, name: "", company: "", pack: "", mrp: "", check: [], strip: "", match: null, near: [], twin: false, looked: "", printed: null, options: [], replace: false, makeDefault: false });
const money = (v) => { const t = typedPrice(v); return t === null ? "" : (paise(t) / 100).toFixed(2); };
const badMrp = (r) => !!String(r.mrp).trim() && !/^\d{1,6}(\.\d{1,2})?$/.test(typedPrice(r.mrp) || "");

const asked = (list, extra = {}) => api.post("/medicines/challan/look", { names: list.map((r) => r.name), companies: list.map((r) => r.company), ...extra }).then((r) => r.data);
const looked = (r, hit) => ({ ...r, match: hit.match, near: hit.near, twin: hit.twin, looked: r.name });

/** Challans read before companyAndPack() was there wait in Pending with the company in the packing box. */
function mend(r) {
  const both = companyAndPack(r.pack);
  return both ? { ...r, company: r.company || both.company, pack: both.pack, check: [...r.check.filter((c) => c !== "pack"), ...(both.sure ? [] : ["pack"])] } : r;
}

/** The company as printed is mostly cut short ("SUN PH"): the server's answer is the whole name where it is sure, else a few
 *  to choose from. printed: null = not asked yet, so what the admin chose before is never changed. */
const companied = (r, company, options) => (r.printed === null ? { ...r, printed: r.company, company, options: options || [] } : r);

/** A company still standing in the packing box ("TAS 10'S") goes to the company box, with its whole name where that is known.
 *  Lines with nothing to move come back as they were. */
async function separated(list) {
  const moved = list.map((r) => (companyAndPack(r.pack) ? { ...mend(r), printed: r.company ? r.printed : null } : r));
  const ask = moved.filter((r, i) => r !== list[i] && r.printed === null);
  if (!ask.length) return moved;
  const data = await asked(ask);
  const by = new Map(ask.map((r, i) => [r.key, companied(r, data.companies[i], data.company_options?.[i])]));
  return moved.map((r) => by.get(r.key) || r);
}

/** Companies cut so short that several fit ("AB"), still not decided: asked on Save, once for each short name.
 *  each = the admin said that they differ: then once for each medicine. */
function openCompanies(list, settled, each) {
  const ask = new Map();
  for (const r of list) {
    if ((r.match && !r.replace) || !r.printed || r.company !== r.printed || !r.options.length || settled.has(r.key)) continue;
    const k = each.has(r.printed) ? r.key : r.printed;
    const q = ask.get(k) || { id: k, printed: r.printed, rows: [], options: [] };
    q.rows.push(r);
    q.options = [...new Set([...q.options, ...r.options])].slice(0, 6);
    ask.set(k, q);
  }
  return [...ask.values()];
}

/** A list the admin left half done: their choices stay, what the medicine list says about each is fetched again. */
function freshen(r, hit) {
  if (!r.match) return hit.match ? looked(r, hit) : r;
  const now = [hit.match, ...hit.near].find((m) => m && m.id === r.match.id);
  return now ? { ...r, match: now } : { ...looked(r, hit), replace: false, makeDefault: false };
}

/** Check one pending challan. What was read is shown beside its picture, and only the ticked medicines are saved, after
 *  Save. Closing keeps the challan, with every change made so far, in the Pending list.
 *  work: { out, draft } from openChallan(). more: how many other challans wait after this one. */
export default function ChallanDialog({ id, work, more = 0, suppliers, onClose, onSaved }) {
  const { out } = work;
  const [showPhoto, setShowPhoto] = useState(!out.items.length);
  const [rows, setRows] = useState(null);     // null = being compared with the medicine list
  const [readName, setReadName] = useState(""); // the supplier's name on the paper
  const [supplier, setSupplier] = useState("");
  const [supNear, setSupNear] = useState([]); // suppliers in the list with nearly the printed name: the admin says which
  const [sameAs, setSameAs] = useState("");   // the one the admin said it is
  const [asking, setAsking] = useState(false); // Save was pressed while some companies are still not decided
  const [settled, setSettled] = useState(() => new Set()); // lines left with the short name
  const [each, setEach] = useState(() => new Set());       // short names asked about line by line
  const [otherCo, setOtherCo] = useState("");
  const [saving, setSaving] = useState(false);
  const alive = useRef(true);
  const changed = useRef(null);               // changes not on the phone's disk yet
  const first = useRef(true);
  const found = out.items.length > 0, photo = out.photo;

  useEffect(() => {
    alive.current = true;
    (async () => {
      const old = work.draft;
      let list = old ? old.rows.map((r) => ({ ...emptyRow(), ...r, key: nextKey++, strip: out.items[r.line]?.strip || "" }))
        : out.items.map((it, line) => ({ ...emptyRow(), ...it, line }));
      list = list.map(mend);
      let sid = "", near = [], printed = out.supplier;
      try {
        if (!old || list.length) {
          const data = await asked(list, { supplier: out.supplier, other_names: out.otherNames || [] });
          list = list.map((r, i) => companied(r, data.companies[i], data.company_options?.[i]))
            .map((r, i) => (old ? freshen(r, data.items[i]) : looked(r, data.items[i])));
          sid = data.supplier_id || ""; near = data.supplier_near || []; printed = data.supplier_read || printed;
        }
      } catch (err) {
        toast.error(formatApiError(err.response?.data?.detail) || "Couldn't compare with your medicine list. Check the internet.");
      }
      if (!alive.current) return;
      // a supplier chosen earlier that is no longer in the list is asked for again
      const kept = old && old.supplier && (old.supplier === NEW || suppliers.some((s) => s.id === old.supplier));
      setReadName(old?.readName || printed);
      setSupplier(kept ? old.supplier : sid || (printed && !near.length ? NEW : ""));
      setSupNear(kept ? [] : near); setSameAs(kept ? old.sameAs : "");
      setRows(list.length ? list : [emptyRow()]);
    })();
    return () => { alive.current = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Every change is kept on the phone by itself, so a closed app or a phone call loses nothing
  const keep = async () => {
    const d = changed.current;
    if (!d) return;
    changed.current = null;
    try { await keepDraft(id, d, supName); } catch { toast.error("This phone is full, so the changes couldn't be kept. Save the list now."); }
  };
  useEffect(() => {
    if (!rows) return undefined;
    if (first.current) { first.current = false; return undefined; }
    changed.current = { rows: rows.map(({ strip, key, ...r }) => r), supplier, sameAs, readName };
    const t = setTimeout(keep, 500);
    return () => clearTimeout(t);
  }, [rows, supplier, sameAs]); // eslint-disable-line react-hooks/exhaustive-deps
  const close = async () => { if (saving) return; await keep(); onClose(); };
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape" && !e.defaultPrevented) { e.preventDefault(); if (asking) setAsking(false); else close(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const set = (key, patch) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  // Chosen once, it goes into every line of this challan that prints the same company
  const chooseCompany = (r, company) => setRows((rs) => rs.map((x) => (x.key === r.key || (r.printed && x.printed === r.printed && x.company === x.printed) ? { ...x, company } : x)));
  // A corrected name is looked up again, so a medicine already in the list is never added twice
  const lookAgain = async (r) => {
    if (r.match && r.match.name === r.name) return;
    if (r.name === r.looked || !r.name.trim()) return;
    try {
      const data = await asked([r]);
      setRows((rs) => rs.map((x) => (x.key === r.key && x.name === r.name ? looked(x, data.items[0]) : x)));
    } catch { /* looked up once more before saving */ }
  };

  const question = asking ? openCompanies((rows || []).filter((r) => r.include && r.name.trim()), settled, each)[0] : null;
  const answer = (company) => {
    const keys = new Set(question.rows.map((r) => r.key));
    setOtherCo("");
    if (company) setRows((rs) => rs.map((r) => (keys.has(r.key) ? { ...r, company } : r)));
    if (!company || company === question.printed) setSettled((s) => new Set([...s, ...keys]));
  };
  // The last answer given, the save goes on by itself
  useEffect(() => { if (asking && !question) { setAsking(false); save(); } }, [asking, question]); // eslint-disable-line react-hooks/exhaustive-deps
  const splitPack = async (r) => {
    if (!companyAndPack(r.pack)) return;
    try {
      const [now] = await separated([r]);
      setRows((rs) => rs.map((x) => (x.key === r.key && x.pack === r.pack && x.company === r.company ? { ...x, company: now.company, pack: now.pack, printed: now.printed, options: now.options, check: now.check } : x)));
    } catch { /* done once more on Save */ }
  };

  const chosen = (rows || []).filter((r) => r.include && r.name.trim());
  const undecided = chosen.filter((r) => !r.match && r.twin);
  const askSupplier = !supplier && supNear.length > 0;
  const wrongMrp = chosen.filter(badMrp);
  const priceChange = (r) => !!r.match && !!money(r.mrp) && money(r.mrp) !== money(r.match.mrp || "");
  const fresh = chosen.filter((r) => !r.match).length, changes = chosen.filter(priceChange).length;

  const save = async () => {
    setSaving(true);
    try {
      if (!(await stillPending(id))) { toast.message("This challan was already saved or removed."); changed.current = null; onClose(); return; }
      const items = await separated(chosen);
      const tidy = new Map(items.map((r) => [r.key, r]));
      setRows((rs) => rs.map((r) => tidy.get(r.key) || r));
      const stale = items.filter((r) => !r.match && r.looked !== r.name);
      if (stale.length) {
        const data = await asked(stale);
        const by = new Map(stale.map((r, i) => [r.key, looked(r, data.items[i])]));
        setRows((rs) => rs.map((r) => by.get(r.key) || r));
        if ([...by.values()].some((r) => r.match || r.twin)) { toast.message("Some of these are already in your list. Please check once more, then save."); return; }
      }
      if (openCompanies(items, settled, each).length) { setAsking(true); return; }
      const { data } = await api.post("/medicines/challan", {
        supplier_id: supplier && supplier !== NEW ? supplier : null,
        supplier_name: supplier === NEW ? readName.trim() : "",
        printed_name: supplier && supplier === sameAs ? readName.trim() : "",
        items: items.map((r) => ({ medicine_id: r.match?.id || null, name: r.name.trim(), company: r.company.trim(), printed_company: r.match && !r.replace ? "" : r.printed || "", pack: r.pack.trim(), mrp: String(r.mrp).trim(), replace: !!r.match && r.replace, make_default: !!r.match && r.makeDefault })),
      });
      const said = [`${data.added} new medicine${data.added === 1 ? "" : "s"} added`, data.replaced && `${data.replaced} replaced`, data.mrp_changed && `${data.mrp_changed} MRP${data.mrp_changed === 1 ? "" : "s"} changed`].filter(Boolean).join(", ");
      changed.current = null;
      await removeChallan(id).catch(() => {});
      quickUndoToast(said, data.quick_undo);
      onSaved();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail) || "Not saved. Check the internet and try again.");
    } finally { if (alive.current) setSaving(false); }
  };

  const supName = supplier === NEW ? readName : suppliers.find((s) => s.id === supplier)?.name || "";
  const otherDefault = (r) => !!r.match?.default_supplier_id && !!supplier && r.match.default_supplier_id !== supplier;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm sm:px-4" data-testid="challan-dialog">
      <div role="dialog" aria-modal="true" aria-labelledby="challan-title" className="anim-rise w-full sm:max-w-3xl max-h-[94vh] flex flex-col bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] shadow-xl">
        <div className="flex items-center gap-2 px-4 sm:px-6 pt-4 pb-3 border-b border-[#EAF3F1]">
          <ReceiptText size={20} className="text-[#0F766E]" />
          <h2 id="challan-title" className="font-serif text-xl sm:text-2xl text-[#1A2E2C] flex-1">
            {rows && found ? `Check ${rows.length} medicine${rows.length === 1 ? "" : "s"}` : "Check challan"}
          </h2>
          <button type="button" onClick={close} disabled={saving} aria-label="Close" className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={18} /></button>
        </div>

        {!rows ? (
          <p className="p-8 text-center text-[#5B6F6B]" aria-live="polite">Comparing with your medicine list…</p>
        ) : (
          <>
            <div className="px-4 sm:px-6 py-3 border-b border-[#EAF3F1] text-sm">
              {!found && <p className="mb-2 text-[#7A5A10]" data-testid="challan-unread">No medicines could be read from this photo. If it is a printed challan, try a clearer photo. If it is handwritten, type the medicines below.</p>}
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[#5B6F6B]">Supplier</span>
                <div className="flex-1 min-w-[12rem]" data-testid="challan-supplier">
                  <SupplierPicker suppliers={supplier === NEW ? [...suppliers, { id: NEW, name: `${readName} (new)` }] : suppliers} value={supplier} onChange={(id) => { setSupplier(id); setSupNear([]); }} placeholder="Choose supplier…" testid="challan-supplier-pick" />
                </div>
                <button type="button" onClick={() => setShowPhoto((v) => !v)} aria-expanded={showPhoto} className="pill-btn px-3 py-1.5 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]">{showPhoto ? "Hide photo" : "Show photo"}</button>
              </div>
              {askSupplier && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 text-sm text-[#7A5A10]" data-testid="challan-supplier-ask">
                  <span className="w-full">{readName ? <>The challan says <b>{readName}</b>. Is it one of your suppliers?</> : "Is it one of your suppliers?"}</span>
                  {supNear.map((s) => <button key={s.id} type="button" onClick={() => { setSupplier(s.id); setSameAs(s.id); }} className="px-3 py-1.5 rounded-full bg-[#0F766E] text-white font-medium">{s.name}</button>)}
                  {readName && <button type="button" onClick={() => setSupplier(NEW)} className="px-3 py-1.5 rounded-full border border-[#D9E6E3] bg-white text-[#1A2E2C]">Add as new supplier</button>}
                </div>
              )}
              {supplier && supplier !== NEW && readName && <p className="mt-1.5 text-xs text-[#115E59]" data-testid="challan-supplier-found">From your supplier list. The challan says {readName}.</p>}
              {supplier === NEW && <p className="mt-1.5 text-xs text-[#7A5A10]">This supplier is not in your list. It will be added when you save, or choose another one.</p>}
              {found && <p className="mt-1.5 text-xs text-[#5B6F6B]">Count them on the paper: {rows.length} read. Compare each line with its picture, and look carefully at the yellow ones.</p>}
            </div>
            <div className="flex-1 overflow-y-auto">
              {showPhoto && photo && <div className="max-h-[45vh] overflow-auto border-b border-[#EAF3F1] bg-[#F5FAF9]"><img src={photo} alt="The challan" className="w-[200%] sm:w-[140%] max-w-none" /></div>}
              <ul className="divide-y divide-[#EAF3F1]" data-testid="challan-rows">
                {rows.map((r) => {
                  const doubt = r.include && (r.check.length > 0 || (!r.match && r.twin) || badMrp(r));
                  const newPrice = priceChange(r);
                  const label = r.name || "this medicine";
                  return (
                    <li key={r.key} data-testid="challan-row" className={`px-4 sm:px-6 py-3 ${!r.include ? "opacity-50" : doubt ? "bg-[#FFF8E6]" : ""}`}>
                      <div className="flex items-start gap-2.5">
                        <input type="checkbox" checked={r.include} onChange={(e) => set(r.key, { include: e.target.checked })} aria-label={`Save ${label}`} className="mt-1.5 w-5 h-5 accent-[#0F766E] shrink-0" />
                        <div className="flex-1 min-w-0">
                          {r.strip && <img src={r.strip} alt="This line on the challan" className="mb-2 max-h-14 max-w-full rounded border border-[#D9E6E3] bg-white" />}
                          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-[minmax(0,1fr)_7.5rem_4.5rem_6rem]">
                            <NameForm value={r.name} onChange={(name) => set(r.key, { name, match: null, near: [], twin: false, replace: false, makeDefault: false, check: r.check.filter((c) => c !== "name") })} onDone={() => lookAgain(r)}
                              placeholder="Medicine name" aria-label="Medicine name" wrapClassName="col-span-2 sm:col-span-1" formClassName="rounded-lg" className={`${field} font-medium ${r.check.includes("name") ? "border-[#C98A1B]" : ""}`} testid="challan-name" />
                            <CompanyInput value={r.company} onChange={(company) => set(r.key, { company })} aria-label={`Company of ${label}`} className={field} wrapClassName="col-span-2 sm:col-span-1 min-w-0" testid="challan-company" />
                            <input value={r.pack} onChange={(e) => set(r.key, { pack: e.target.value, check: r.check.filter((c) => c !== "pack") })} onBlur={() => splitPack(r)} placeholder="Packing" aria-label={`Packing of ${label}`} className={`${field} ${r.check.includes("pack") ? "border-[#C98A1B]" : ""}`} />
                            <input value={r.mrp} onChange={(e) => set(r.key, { mrp: e.target.value, check: r.check.filter((c) => c !== "mrp") })} inputMode="decimal" placeholder="MRP ₹" aria-label={`MRP of ${label}`}
                              className={`${field} text-right tabular-nums ${badMrp(r) ? "border-[#B04A3A]" : r.check.includes("mrp") ? "border-[#C98A1B]" : ""}`} data-testid="challan-mrp" />
                          </div>
                          {(!r.match || r.replace) && r.company === (r.printed || "") && r.options.length > 0 && (
                            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-[#5B6F6B]" data-testid="challan-company-options">
                              {r.printed ? <span>Company <b className="text-[#1A2E2C]">{r.printed}</b> could be</span> : <span>Company could be</span>}
                              {r.options.map((c) => <button key={c} type="button" onClick={() => chooseCompany(r, c)} className={option}>{c}</button>)}
                            </div>
                          )}
                          {(!r.match || r.replace) && !!r.printed && r.company.toLowerCase() !== r.printed.toLowerCase() && <p className="mt-1 text-xs text-[#5B6F6B]">Company on the challan: {r.printed}</p>}
                          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs">
                            {r.match && !r.replace && <span className="inline-flex items-center gap-1 text-[#115E59]"><Check size={12} /> Already in list{r.match.name !== r.name && <>: <MedName name={r.match.name} id={r.match.id} /></>}</span>}
                            {r.match && !r.replace && r.match.name !== r.name.trim() && r.name.trim() && <button type="button" onClick={() => set(r.key, { replace: true })} className={option}>Replace with new</button>}
                            {r.match && r.replace && (
                              <span className="inline-flex flex-wrap items-center gap-1.5 font-medium text-[#1A2E2C]" data-testid="challan-replace">
                                <span><s><MedName name={r.match.name} id={r.match.id} /></s> → <MedName name={r.name} /></span>
                                <button type="button" onClick={() => set(r.key, { replace: false })} className={option}>Keep old</button>
                              </span>
                            )}
                            {newPrice && <span className="font-medium text-[#1A2E2C]" data-testid="challan-price">{r.match.mrp ? <>MRP in list <s>₹{money(r.match.mrp)}</s> → ₹{money(r.mrp)}</> : <>MRP ₹{money(r.mrp)} will be added</>}</span>}
                            {r.match?.pack && !r.replace && r.pack && r.match.pack !== r.pack && <span className="text-[#5B6F6B]">Packing in list stays {r.match.pack}</span>}
                            {!r.match && r.name.trim() && !r.twin && <span className="text-[#0F766E]">New medicine</span>}
                            {!r.match && r.twin && (
                              <span className="inline-flex flex-wrap items-center gap-1.5 text-[#7A5A10]">
                                Is this <MedName name={r.near[0].name} id={r.near[0].id} />?{r.near[0].default_supplier_name ? ` Assigned to ${r.near[0].default_supplier_name}.` : ""}
                                <button type="button" onClick={() => set(r.key, { match: r.near[0] })} className="px-2.5 py-1 rounded-full bg-[#0F766E] text-white font-medium">Same medicine</button>
                                <button type="button" onClick={() => set(r.key, { match: r.near[0], replace: true })} className={option}>Replace old with new</button>
                                <button type="button" onClick={() => set(r.key, { twin: false, near: [] })} className="px-2.5 py-1 rounded-full border border-[#D9E6E3] bg-white text-[#1A2E2C]">Add as new</button>
                              </span>
                            )}
                            {!r.match && !r.twin && r.near.length > 0 && (
                              <span className="inline-flex flex-wrap items-center gap-1.5 text-[#5B6F6B]">
                                Or already in list as
                                {r.near.map((n) => <button key={n.id} type="button" onClick={() => set(r.key, { match: n })} className="px-2.5 py-1 rounded-full border border-[#0F766E] bg-white text-[#0F766E] font-medium"><MedName name={n.name} id={n.id} /></button>)}
                              </span>
                            )}
                            {r.check.length > 0 && <span className="inline-flex items-center gap-1 text-[#B04A3A]"><AlertTriangle size={12} /> Not sure of the {r.check.map((c) => ({ name: "name", mrp: "MRP", pack: "packing" }[c])).join(" and ")}. Please check</span>}
                            {badMrp(r) && <span className="text-[#B04A3A]">MRP must be a number, like 86.73</span>}
                          </div>
                          {r.match && (
                            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-[#5B6F6B]" data-testid="challan-assigned">
                              {!r.match.default_supplier_id ? <span>{supName ? `Default supplier will be ${supName}` : "Not assigned to a supplier"}</span>
                                : otherDefault(r) && (r.replace || r.makeDefault) ? <span>Default supplier: <s>{r.match.default_supplier_name}</s> → <b className="text-[#1A2E2C]">{supName}</b></span>
                                  : <span>Assigned to <b className="text-[#1A2E2C]">{r.match.default_supplier_name}</b></span>}
                              {otherDefault(r) && !r.replace && (
                                <button type="button" onClick={() => set(r.key, { makeDefault: !r.makeDefault })} className={option}>
                                  {r.makeDefault ? `Keep ${r.match.default_supplier_name}` : `Make ${supName} default`}
                                </button>
                              )}
                            </div>
                          )}
                        </div>
                        <button type="button" onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))} aria-label={`Remove ${label}`} className="p-1.5 rounded-full text-[#B04A3A] hover:bg-[#F7E9E4] shrink-0"><Trash2 size={15} /></button>
                      </div>
                    </li>
                  );
                })}
              </ul>
              <div className="px-4 sm:px-6 py-3">
                <button type="button" onClick={() => setRows((rs) => [...rs, emptyRow()])} data-testid="challan-add-line" className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]"><Plus size={14} /> Add a line</button>
              </div>
            </div>
            {question && (
              <div role="alertdialog" aria-labelledby="challan-ask-title" className="px-4 sm:px-6 py-4 border-t-2 border-[#0F766E] bg-[#F5FAF9] shrink-0 max-h-[60vh] overflow-y-auto" data-testid="challan-company-ask">
                <h3 id="challan-ask-title" className="font-serif text-lg text-[#1A2E2C]">Which company is {question.printed}?</h3>
                <p className="mt-0.5 text-sm text-[#5B6F6B]">{question.rows.slice(0, 4).map((r) => medText(r.name)).join(", ")}{question.rows.length > 4 ? ` and ${question.rows.length - 4} more` : ""}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {question.options.map((c) => <button key={c} type="button" onClick={() => answer(c)} className="px-4 py-2 rounded-full bg-[#0F766E] text-white text-sm font-medium">{c}</button>)}
                </div>
                <div className="mt-3 flex gap-2">
                  <CompanyInput value={otherCo} onChange={setOtherCo} placeholder="Another company" aria-label="Another company" className={field} wrapClassName="flex-1 min-w-0" testid="challan-company-other" />
                  <button type="button" disabled={!otherCo.trim()} onClick={() => answer(otherCo.trim())} className="pill-btn px-4 py-1.5 border border-[#0F766E] text-[#0F766E] text-sm disabled:opacity-40">Use this</button>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  {question.rows.length > 1 && <button type="button" onClick={() => setEach((s) => new Set([...s, question.printed]))} className="pill-btn px-4 py-2 border border-[#D9E6E3] bg-white text-sm">Not the same for all</button>}
                  <button type="button" onClick={() => answer("")} className="pill-btn px-4 py-2 border border-[#D9E6E3] bg-white text-sm">Leave as {question.printed}</button>
                  <button type="button" onClick={() => setAsking(false)} className="pill-btn px-4 py-2 border border-[#D9E6E3] bg-white text-sm">Back to list</button>
                </div>
              </div>
            )}
            {!question && <div className="px-4 sm:px-6 py-3 border-t border-[#EAF3F1] flex flex-wrap items-center gap-2">
              <span className="flex-1 min-w-[10rem] text-xs text-[#5B6F6B]" data-testid="challan-summary">
                {askSupplier ? "Choose the supplier above first" : undecided.length ? `Choose what to do with the ${undecided.length} yellow line${undecided.length === 1 ? "" : "s"} that ask${undecided.length === 1 ? "s" : ""} "Is this…?"`
                  : `${fresh} new, ${changes} MRP change${changes === 1 ? "" : "s"}, ${chosen.length - fresh} already in list`}
              </span>
              <button type="button" onClick={close} disabled={saving} data-testid="challan-keep" className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]">Keep in pending</button>
              <button type="button" onClick={save} disabled={!chosen.length || saving || askSupplier || !!undecided.length || !!wrongMrp.length} data-testid="challan-save"
                className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] disabled:opacity-40">{saving ? "Saving…" : `Save ${chosen.length} medicine${chosen.length === 1 ? "" : "s"}${more ? " and next" : ""}`}</button>
            </div>}
          </>
        )}
      </div>
    </div>
  );
}

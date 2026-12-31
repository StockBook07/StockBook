import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Camera, Check, Image as ImageIcon, Plus, ReceiptText, Trash2, X } from "lucide-react";
import { toast } from "sonner";
import { api, formatApiError } from "../lib/api";
import { readChallanPhoto, stopReading } from "../lib/challan/readPhoto";
import { quickUndoToast } from "../lib/undo";
import SupplierPicker from "./SupplierPicker";

const field = "w-full min-w-0 px-2.5 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
const option = "px-2.5 py-1 rounded-full border border-[#D9E6E3] bg-white text-[#1A2E2C]";
const NEW = "new-supplier";
let nextKey = 1;
const emptyRow = () => ({ key: nextKey++, include: true, name: "", company: "", pack: "", mrp: "", check: [], strip: "", match: null, near: [], twin: false, looked: "", replace: false, makeDefault: false });
const money = (v) => { const n = Number(String(v || "").replace(/,/g, "")); return v !== "" && Number.isFinite(n) ? n.toFixed(2) : ""; };
const badMrp = (r) => !!String(r.mrp).trim() && !/^\d{1,6}(\.\d{1,2})?$/.test(String(r.mrp).trim().replace(/,/g, ""));

/** "Add from challan": a photo of a challan or bill is read on this phone, the admin checks the list,
 *  and only then the ticked medicines are saved in the Medicine Database. */
export default function ChallanDialog({ suppliers, onClose, onSaved, readPhoto = readChallanPhoto }) {
  const [step, setStep] = useState(null);     // while reading: { step, part }
  const [photo, setPhoto] = useState("");
  const [showPhoto, setShowPhoto] = useState(false);
  const [rows, setRows] = useState(null);     // null = no photo read yet
  const [found, setFound] = useState(true);
  const [readName, setReadName] = useState(""); // the supplier's name on the paper
  const [supplier, setSupplier] = useState("");
  const [supNear, setSupNear] = useState([]); // suppliers in the list with nearly the printed name: the admin says which
  const [sameAs, setSameAs] = useState("");   // the one the admin said it is
  const [saving, setSaving] = useState(false);
  const alive = useRef(true);
  const busy = !!step || saving;

  useEffect(() => { alive.current = true; return () => { alive.current = false; stopReading(); }; }, []);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape" && !busy && !rows) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, busy, rows]);

  const look = async (list, extra = {}) => (await api.post("/medicines/challan/look", { names: list.map((r) => r.name), companies: list.map((r) => r.company), ...extra })).data;
  const looked = (r, hit) => ({ ...r, match: hit.match, near: hit.near, twin: hit.twin, looked: r.name });

  const pick = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setStep({ step: "ready", part: 0 });
    try {
      const out = await readPhoto(file, (s) => alive.current && setStep(s));
      if (!alive.current) return;
      let list = out.items.map((it) => ({ ...emptyRow(), ...it }));
      let sid = "", near = [], printed = out.supplier;
      try {
        const data = await look(list, { supplier: out.supplier, other_names: out.otherNames || [] });
        list = list.map((r, i) => looked({ ...r, company: data.companies[i] }, data.items[i]));
        sid = data.supplier_id || ""; near = data.supplier_near || []; printed = data.supplier_read || printed;
      } catch (err) {
        toast.error(formatApiError(err.response?.data?.detail) || "Couldn't compare with your medicine list. Check the internet.");
      }
      if (!alive.current) return;
      setPhoto(out.photo); setReadName(printed);
      setSupplier(sid || (printed && !near.length ? NEW : "")); setSupNear(near); setSameAs("");
      setFound(list.length > 0); setShowPhoto(!list.length);
      setRows(list.length ? list : [emptyRow()]);
    } catch (err) {
      if (!alive.current || err.message === "stopped") return;
      toast.error(err.message === "download" ? "Couldn't get the photo reader. Check the internet and try again."
        : err.message === "photo" ? "This file isn't a photo that can be opened." : "This phone couldn't read the photo. Please try again.");
    } finally { if (alive.current) setStep(null); }
  };

  const set = (key, patch) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  // A corrected name is looked up again, so a medicine already in the list is never added twice
  const lookAgain = async (r) => {
    if (r.match && r.match.name === r.name) return;
    if (r.name === r.looked || !r.name.trim()) return;
    try {
      const data = await look([r]);
      setRows((rs) => rs.map((x) => (x.key === r.key && x.name === r.name ? looked(x, data.items[0]) : x)));
    } catch { /* looked up once more before saving */ }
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
      const stale = chosen.filter((r) => !r.match && r.looked !== r.name);
      if (stale.length) {
        const data = await look(stale);
        const by = new Map(stale.map((r, i) => [r.key, looked(r, data.items[i])]));
        setRows((rs) => rs.map((r) => by.get(r.key) || r));
        if ([...by.values()].some((r) => r.match || r.twin)) { toast.message("Some of these are already in your list. Please check once more, then save."); return; }
      }
      const { data } = await api.post("/medicines/challan", {
        supplier_id: supplier && supplier !== NEW ? supplier : null,
        supplier_name: supplier === NEW ? readName.trim() : "",
        printed_name: supplier && supplier === sameAs ? readName.trim() : "",
        items: chosen.map((r) => ({ medicine_id: r.match?.id || null, name: r.name.trim(), company: r.company.trim(), pack: r.pack.trim(), mrp: String(r.mrp).trim(), replace: !!r.match && r.replace, make_default: !!r.match && r.makeDefault })),
      });
      const said = [`${data.added} new medicine${data.added === 1 ? "" : "s"} added`, data.replaced && `${data.replaced} replaced`, data.mrp_changed && `${data.mrp_changed} MRP${data.mrp_changed === 1 ? "" : "s"} changed`].filter(Boolean).join(", ");
      quickUndoToast(said, data.quick_undo, onSaved);
      onSaved?.();
      onClose();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail) || "Not saved. Check the internet and try again.");
    } finally { if (alive.current) setSaving(false); }
  };

  const supName = supplier === NEW ? readName : suppliers.find((s) => s.id === supplier)?.name || "";
  const otherDefault = (r) => !!r.match?.default_supplier_id && !!supplier && r.match.default_supplier_id !== supplier;
  const close = () => { if (!rows || window.confirm("Close without saving? Nothing from this challan will be kept.")) onClose(); };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm sm:px-4" data-testid="challan-dialog">
      <div role="dialog" aria-modal="true" aria-labelledby="challan-title" className="anim-rise w-full sm:max-w-3xl max-h-[94vh] flex flex-col bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] shadow-xl">
        <div className="flex items-center gap-2 px-4 sm:px-6 pt-4 pb-3 border-b border-[#EAF3F1]">
          <ReceiptText size={20} className="text-[#0F766E]" />
          <h2 id="challan-title" className="font-serif text-xl sm:text-2xl text-[#1A2E2C] flex-1">
            {rows && found ? `Check ${rows.length} medicine${rows.length === 1 ? "" : "s"}` : "Add from challan"}
          </h2>
          <button type="button" onClick={close} disabled={saving} aria-label="Close" className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={18} /></button>
        </div>

        {!rows ? (
          <div className="p-4 sm:p-6 overflow-y-auto">
            {step ? (
              <div className="py-8 text-center" data-testid="challan-reading" aria-live="polite">
                <p className="text-[#1A2E2C] font-medium">{step.step === "ready" ? "Getting the photo reader ready…" : "Reading the challan…"}</p>
                <div className="mt-4 mx-auto max-w-sm h-2 rounded-full bg-[#EAF3F1] overflow-hidden">
                  <div className="h-full bg-[#0F766E] transition-[width]" style={{ width: `${Math.round(step.part * 100)}%` }} />
                </div>
                <p className="mt-3 text-sm text-[#5B6F6B]">{step.step === "ready" ? "The first time takes longer: about 17 MB is saved on this phone." : "This can take up to a minute. Keep this window open."}</p>
              </div>
            ) : (
              <>
                <p className="text-sm text-[#5B6F6B]">Take a photo of a printed challan or bill. You check the list, and nothing is saved until you press Save.</p>
                <div className="mt-4 grid gap-2 sm:grid-cols-2">
                  <label className="pill-btn inline-flex items-center justify-center gap-2 px-5 py-3 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] cursor-pointer">
                    <Camera size={16} /> Take photo
                    <input type="file" accept="image/*" capture="environment" className="sr-only" onChange={pick} data-testid="challan-camera" />
                  </label>
                  <label className="pill-btn inline-flex items-center justify-center gap-2 px-5 py-3 border border-[#D9E6E3] bg-white text-sm hover:bg-[#EAF3F1] cursor-pointer">
                    <ImageIcon size={16} /> Choose from gallery
                    <input type="file" accept="image/*" className="sr-only" onChange={pick} data-testid="challan-gallery" />
                  </label>
                </div>
                <ul className="mt-4 text-sm text-[#5B6F6B] list-disc pl-5 space-y-1">
                  <li>Lay the paper flat, in good light, with the whole paper in the photo.</li>
                  <li>Handwritten challans can't be read. You can type those medicines beside the photo.</li>
                  <li>The photo is read on this phone. It is not sent or kept anywhere.</li>
                </ul>
              </>
            )}
          </div>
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
                          <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-[minmax(0,1fr)_8rem_5rem_6.5rem]">
                            <input value={r.name} onChange={(e) => set(r.key, { name: e.target.value, match: null, near: [], twin: false, replace: false, makeDefault: false, check: r.check.filter((c) => c !== "name") })} onBlur={() => lookAgain(r)}
                              placeholder="Medicine name" aria-label="Medicine name" className={`${field} col-span-2 sm:col-span-1 font-medium ${r.check.includes("name") ? "border-[#C98A1B]" : ""}`} data-testid="challan-name" />
                            <input value={r.company} onChange={(e) => set(r.key, { company: e.target.value })} placeholder="Company" aria-label={`Company of ${label}`} className={`${field} col-span-2 sm:col-span-1`} />
                            <input value={r.pack} onChange={(e) => set(r.key, { pack: e.target.value, check: r.check.filter((c) => c !== "pack") })} placeholder="Packing" aria-label={`Packing of ${label}`} className={`${field} ${r.check.includes("pack") ? "border-[#C98A1B]" : ""}`} />
                            <input value={r.mrp} onChange={(e) => set(r.key, { mrp: e.target.value, check: r.check.filter((c) => c !== "mrp") })} inputMode="decimal" placeholder="MRP ₹" aria-label={`MRP of ${label}`}
                              className={`${field} text-right tabular-nums ${badMrp(r) ? "border-[#B04A3A]" : r.check.includes("mrp") ? "border-[#C98A1B]" : ""}`} data-testid="challan-mrp" />
                          </div>
                          <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs">
                            {r.match && !r.replace && <span className="inline-flex items-center gap-1 text-[#115E59]"><Check size={12} /> Already in list{r.match.name !== r.name ? `: ${r.match.name}` : ""}</span>}
                            {r.match && !r.replace && r.match.name !== r.name.trim() && r.name.trim() && <button type="button" onClick={() => set(r.key, { replace: true })} className={option}>Replace with new</button>}
                            {r.match && r.replace && (
                              <span className="inline-flex flex-wrap items-center gap-1.5 font-medium text-[#1A2E2C]" data-testid="challan-replace">
                                <span><s>{r.match.name}</s> → {r.name}</span>
                                <button type="button" onClick={() => set(r.key, { replace: false })} className={option}>Keep old</button>
                              </span>
                            )}
                            {newPrice && <span className="font-medium text-[#1A2E2C]" data-testid="challan-price">{r.match.mrp ? <>MRP in list <s>₹{money(r.match.mrp)}</s> → ₹{money(r.mrp)}</> : <>MRP ₹{money(r.mrp)} will be added</>}</span>}
                            {r.match?.pack && !r.replace && r.pack && r.match.pack !== r.pack && <span className="text-[#5B6F6B]">Packing in list stays {r.match.pack}</span>}
                            {!r.match && r.name.trim() && !r.twin && <span className="text-[#0F766E]">New medicine</span>}
                            {!r.match && r.twin && (
                              <span className="inline-flex flex-wrap items-center gap-1.5 text-[#7A5A10]">
                                Is this {r.near[0].name}?{r.near[0].default_supplier_name ? ` Assigned to ${r.near[0].default_supplier_name}.` : ""}
                                <button type="button" onClick={() => set(r.key, { match: r.near[0] })} className="px-2.5 py-1 rounded-full bg-[#0F766E] text-white font-medium">Same medicine</button>
                                <button type="button" onClick={() => set(r.key, { match: r.near[0], replace: true })} className={option}>Replace old with new</button>
                                <button type="button" onClick={() => set(r.key, { twin: false, near: [] })} className="px-2.5 py-1 rounded-full border border-[#D9E6E3] bg-white text-[#1A2E2C]">Add as new</button>
                              </span>
                            )}
                            {!r.match && !r.twin && r.near.length > 0 && (
                              <span className="inline-flex flex-wrap items-center gap-1.5 text-[#5B6F6B]">
                                Or already in list as
                                {r.near.map((n) => <button key={n.id} type="button" onClick={() => set(r.key, { match: n })} className="px-2.5 py-1 rounded-full border border-[#0F766E] bg-white text-[#0F766E] font-medium">{n.name}</button>)}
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
            <div className="px-4 sm:px-6 py-3 border-t border-[#EAF3F1] flex flex-wrap items-center gap-2">
              <span className="flex-1 min-w-[10rem] text-xs text-[#5B6F6B]" data-testid="challan-summary">
                {askSupplier ? "Choose the supplier above first" : undecided.length ? `Choose what to do with the ${undecided.length} yellow line${undecided.length === 1 ? "" : "s"} that ask${undecided.length === 1 ? "s" : ""} "Is this…?"`
                  : `${fresh} new, ${changes} MRP change${changes === 1 ? "" : "s"}, ${chosen.length - fresh} already in list`}
              </span>
              <button type="button" onClick={() => { setRows(null); setPhoto(""); }} disabled={saving} className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]">New photo</button>
              <button type="button" onClick={save} disabled={!chosen.length || saving || askSupplier || !!undecided.length || !!wrongMrp.length} data-testid="challan-save"
                className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] disabled:opacity-40">{saving ? "Saving…" : `Save ${chosen.length} medicine${chosen.length === 1 ? "" : "s"}`}</button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

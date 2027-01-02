import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Plus, Trash2, Check } from "lucide-react";
import Sheet from "./Sheet";
import SupplierPicker from "./SupplierPicker";
import { api, formatApiError } from "../lib/api";
import { AMOUNT_UNCLEAR, rupees, shortDate, typedAmount } from "../lib/money";
import { medText } from "../lib/medIndex";

/** The small line on a board card: cheapest known rate for this item. */
export function BestRate({ rates, onOpen, testid }) {
  if (!rates?.best) return null;
  const b = rates.best;
  return (
    <button type="button" onClick={onOpen} data-testid={testid}
      onMouseDown={(e) => e.stopPropagation()} onTouchStart={(e) => e.stopPropagation()}
      className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-[#FFF7E6] border border-[#F1DDB0] text-[0.8125rem] text-[#7A5310] hover:bg-[#FCEBC4]"
      title="Rates from every supplier">
      <span className="font-semibold">₹{rupees(b.effective)}</span>
      <span className="truncate max-w-[10rem]">{b.supplier}</span>
      {b.scheme && <span className="px-1.5 rounded bg-white/70 text-[0.6875rem] font-semibold">{b.scheme}</span>}
      {rates.count > 1 && <span className="text-[#A07A3A]">· {rates.count} rates</span>}
    </button>
  );
}

/** Every supplier's last rate and scheme for one medicine, cheapest first; type a new rate by hand. */
export default function RatesSheet({ item, suppliers, listed = [], onClose, onAddToList, onChanged }) {
  const [data, setData] = useState(null);
  const [sup, setSup] = useState("");
  const [rate, setRate] = useState("");
  const [scheme, setScheme] = useState("");
  const [busy, setBusy] = useState(false);
  const name = item?.medicine_name || "";

  const load = useCallback(async () => {
    if (!name) return;
    try { setData((await api.get("/rates", { params: { name } })).data); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  }, [name]);
  useEffect(() => { setData(null); setSup(""); setRate(""); setScheme(""); load(); }, [load]);

  const save = async (e) => {
    e.preventDefault();
    if (!sup) { toast.error("Choose a supplier"); return; }
    const typed = typedAmount(rate);
    if (typed === null) { toast.error(AMOUNT_UNCLEAR); return; }
    setBusy(true);
    try {
      const { data: d } = await api.post("/rates", { medicine_id: item.medicine_id || null, medicine_name: name, supplier_id: sup,
        rate: typed, scheme });
      setData(d); setSup(""); setRate(""); setScheme(""); toast.success("Rate saved"); onChanged?.();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const remove = async (r) => {
    try { setData((await api.delete(`/rates/${r.id}`)).data); onChanged?.(); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const box = "px-3.5 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";

  return (
    <Sheet open={!!item} onClose={onClose} title={`Rates · ${medText(name, item?.medicine_id)}`} testid="rates-sheet">
      <p className="text-sm text-[#5B6F6B] -mt-2 mb-4">The last rate from each supplier, cheapest first. Rates come from Tally bills, or type a quote below.
        A scheme like 10+1 (one free with ten) makes each piece cheaper.</p>
      {!data ? <p className="text-sm text-[#5B6F6B]">Loading…</p> : data.rates.length === 0 ? (
        <p className="text-sm text-[#5B6F6B] rounded-2xl bg-[#F5FAF9] p-4" data-testid="rates-empty">No rates yet for this medicine.</p>
      ) : (
        <ul className="space-y-2" data-testid="rates-list">
          {data.rates.map((r, i) => {
            const inList = listed.includes(r.supplier_id);
            return (
              <li key={r.supplier_id} className={`rounded-2xl border p-3 ${i === 0 ? "border-[#BFE3CB] bg-[#F1FAF4]" : "border-[#D9E6E3]"}`}>
                <div className="flex items-start gap-3">
                  <div className="flex-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-[#1A2E2C]">{r.supplier}</span>
                      {i === 0 && data.rates.length > 1 && <span className="px-2 py-0.5 rounded-full bg-[#1F8F4E] text-white text-[0.6875rem] font-semibold">Cheapest</span>}
                    </div>
                    <div className="mt-1 text-sm text-[#1A2E2C]">
                      <b>₹{rupees(r.rate)}</b>
                      {r.scheme && <> · scheme <b>{r.scheme}</b></>}
                      {r.discount > 0 && <> · less <b>{r.discount}%</b></>}
                      {(r.scheme || r.discount > 0) && <> = ₹{rupees(r.effective)} each</>}
                    </div>
                    <div className="text-xs text-[#5B6F6B]">{r.source === "tally" ? "Tally bill" : "Typed"} · {shortDate(r.date)}</div>
                  </div>
                  {onAddToList && (inList ? (
                    <span className="text-xs text-[#1F6B3B] inline-flex items-center gap-1 pt-1"><Check size={13} /> In list</span>
                  ) : (
                    <button type="button" onClick={() => onAddToList(r.supplier_id)} data-testid={`rate-add-list-${r.supplier_id}`}
                      className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 border border-[#D9E6E3] text-xs text-[#0F766E] hover:bg-[#0F766E] hover:text-white">
                      <Plus size={12} /> Add to list
                    </button>
                  ))}
                  {r.source === "hand" && (
                    <button type="button" onClick={() => remove(r)} aria-label="Delete this rate" data-testid={`rate-delete-${r.supplier_id}`}
                      className="p-1.5 rounded-full text-[#B42318] hover:bg-[#FEECEC]"><Trash2 size={15} /></button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <form onSubmit={save} className="mt-5 rounded-2xl bg-[#F5FAF9] p-3.5 space-y-2" data-testid="rate-form">
        <div className="text-sm font-medium text-[#1A2E2C]">Add a rate</div>
        <SupplierPicker suppliers={suppliers} value={sup} onChange={setSup} placeholder="Which supplier?" testid="rate-supplier" />
        <div className="grid grid-cols-2 gap-2">
          <input className={box} inputMode="decimal" placeholder="Rate, e.g. 42.50" value={rate} onChange={(e) => setRate(e.target.value)} data-testid="rate-value" />
          <input className={box} placeholder="Scheme, e.g. 10+1" value={scheme} onChange={(e) => setScheme(e.target.value)} data-testid="rate-scheme" />
        </div>
        <button type="submit" disabled={busy || !rate} data-testid="rate-save"
          className="pill-btn w-full sm:w-auto px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-40">Save rate</button>
      </form>
    </Sheet>
  );
}

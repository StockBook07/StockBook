import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import AppShell from "../components/AppShell";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { addMoney } from "../lib/money";
import { Undo2, Check, EyeOff, Plus, Download, AlertTriangle } from "lucide-react";
import { rangeIds } from "../lib/range";
import { PageHeader, Card, Field, input, primaryBtn, lightBtn, shortDate, todayStr, downloadCsv, money } from "../components/PageBits";

const box = "h-4 w-4 accent-[#0F766E] cursor-pointer align-middle";
const monthYear = (s) => {
  try { return new Date(s + "T00:00:00").toLocaleDateString(undefined, { month: "short", year: "numeric" }); } catch { return s; }
};

const span = (m) => (m < 12 ? `${m} month${m > 1 ? "s" : ""}` : m === 12 ? "1 year" : `${m / 12} years`);

function AddBatch({ onSaved }) {
  const blank = { medicine_name: "", batch: "", expiry: "", qty: "", supplier_name: "" };
  const [f, setF] = useState(blank);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));
  const save = async (e) => {
    e.preventDefault();
    try {
      await api.post("/expiry", f);
      toast.success("Added");
      setF(blank);
      onSaved();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  return (
    <form onSubmit={save} className="grid gap-3 md:grid-cols-6 items-end" data-testid="expiry-add">
      <Field label="Medicine" className="md:col-span-2">
        <MedicineAutocomplete compact value={f.medicine_name} testid="expiry-medicine" placeholder="Medicine"
          onChange={(v) => setF((x) => ({ ...x, medicine_name: v }))} onSelect={(m) => setF((x) => ({ ...x, medicine_name: m.name }))} />
      </Field>
      <Field label="Batch"><input className={input} value={f.batch} onChange={set("batch")} /></Field>
      <Field label="Expiry (MM/YYYY)"><input className={input} value={f.expiry} onChange={set("expiry")} placeholder="03/2027" data-testid="expiry-date" /></Field>
      <Field label="Quantity"><input className={input} value={f.qty} onChange={set("qty")} /></Field>
      <button type="submit" className={primaryBtn}><Plus size={15} /> Add</button>
    </form>
  );
}

// Medicines that will expire soon (from Tally purchase bills: batch + expiry, and Tally's closing stock)
export default function Expiry() {
  const [months, setMonths] = useState(3);
  const [data, setData] = useState(null);
  const [ticked, setTicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const last = useRef(null);
  const load = useCallback(() => api.get("/expiry", { params: { months } }).then((r) => setData(r.data))
    .catch((err) => toast.error(formatApiError(err.response?.data?.detail))), [months]);
  useEffect(() => { load(); }, [load]);
  const items = useMemo(() => data?.items || [], [data]);
  const ids = items.map((x) => x.key);
  const toggle = (k, e) => {
    const range = rangeIds(e, ids, last, k);
    setTicked((t) => {
      const n = new Set(t);
      const on = !n.has(k);
      (range || [k]).forEach((x) => (on ? n.add(x) : n.delete(x)));
      return n;
    });
  };
  const chosen = items.filter((x) => ticked.has(x.key));
  const all = items.length > 0 && chosen.length === items.length;
  const today = todayStr();
  const expired = items.filter((x) => x.expiry < today);
  const noRate = items.filter((x) => !x.rate || (x.qty ?? x.bought_qty) == null).length;
  const value = (list) => addMoney(list.map((x) => (x.rate || 0) * (x.qty ?? x.bought_qty ?? 0)));

  const mark = async (action, list = chosen) => {
    const keys = list.map((x) => x.key);
    await api.post("/expiry/done", { keys, action });
    setTicked(new Set());
    load();
    return keys;
  };
  const doMark = async (action, msg) => {
    setBusy(true);
    try {
      const keys = await mark(action);
      toast.success(msg, { action: { label: "Undo", onClick: () => api.post("/expiry/done", { keys, action: "undo" }).then(load) } });
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const toReturns = async () => {
    setBusy(true);
    let done = 0;
    try {
      for (const x of chosen) {
        const qty = x.qty != null ? `${+x.qty.toFixed(2)}${x.unit ? " " + x.unit : ""}` : String(x.bought_qty || "");
        await api.post("/returns", { medicine_name: x.item, supplier_name: x.supplier || "", quantity: qty, mrp: "" });
        done += 1;
      }
      await mark("returned");
      toast.success(`${done} item${done > 1 ? "s" : ""} put on the suppliers' return lists`);
    } catch (err) {
      toast.error((done ? `${done} added, then: ` : "") + formatApiError(err.response?.data?.detail));
      load();
    } finally { setBusy(false); }
  };
  const csv = () => downloadCsv(`expiry-${today}.csv`, [["Medicine", "Batch", "Expiry", "Qty on shelf", "Unit", "Supplier", "Bought on", "Rate"],
    ...items.map((x) => [x.item, x.batch, x.expiry, x.qty ?? "", x.unit, x.supplier, x.bought_on, x.rate || ""])]);

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-8 md:py-12">
        <PageHeader kicker="Stock" title="Expiring medicines">
          Batches that expire soon and are probably still on the shelf — return them to the supplier in time instead of losing the money.
        </PageHeader>
        {data && !data.have_batches && (
          <Card className="mb-5 border-[#E8C9C1] bg-[#FBF1EE]" data-testid="expiry-no-data">
            <div className="flex gap-3 text-sm text-[#1A2E2C]">
              <AlertTriangle size={18} className="text-[#B04A3A] shrink-0 mt-0.5" />
              <div>
                No batch and expiry details have come from Tally yet. In <b>Settings → Tally</b> press <b>Read all old bills</b> once
                (the Tally computer needs the newest upload script). You can also add batches by hand below.
              </div>
            </div>
          </Card>
        )}
        <div className="flex flex-wrap items-center gap-2 mb-4">
          <span className="text-sm text-[#5B6F6B]">Expiring within</span>
          {[1, 2, 3, 6, 12, 24].map((m) => (
            <button key={m} type="button" onClick={() => setMonths(m)} data-testid={`expiry-months-${m}`}
              className={`pill-btn px-3 py-1.5 text-xs border ${months === m ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3]"}`}>
              {span(m)}
            </button>
          ))}
          <button type="button" className={`${lightBtn} ml-auto`} onClick={() => setShowAdd((v) => !v)}><Plus size={13} /> Add a batch by hand</button>
          <button type="button" className={lightBtn} onClick={csv} disabled={!items.length}><Download size={13} /> Excel (CSV)</button>
        </div>
        {showAdd && <Card className="mb-4"><AddBatch onSaved={load} /></Card>}
        {data && (
          <p className="mb-3 text-sm text-[#5B6F6B]" data-testid="expiry-summary">
            {items.length} batch{items.length === 1 ? "" : "es"}{expired.length > 0 && <>, <b className="text-[#B04A3A]">{expired.length} already expired</b></>}
            {value(items) > 0 && <> · worth about {money(value(items))} at purchase rate{noRate > 0 && ` (${noRate} without a rate or quantity not counted)`}</>}
            {data.have_stock ? <> · shelf stock from Tally{data.stock_updated && <> ({shortDate(data.stock_updated)})</>}</>
              : data.have_batches && <> · Tally's stock hasn't come yet, so these are batches bought in the last 18 months</>}
          </p>
        )}
        {chosen.length > 0 && (
          <div className="mb-3 flex flex-wrap items-center gap-2 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] px-4 py-2.5" data-testid="expiry-bar">
            <span className="text-sm text-[#1A2E2C] mr-2">{chosen.length} selected</span>
            <button type="button" disabled={busy} className={lightBtn} onClick={toReturns} data-testid="expiry-to-returns"><Undo2 size={13} /> Put on return list</button>
            <button type="button" disabled={busy} className={lightBtn} onClick={() => doMark("sold", "Marked as sold")} data-testid="expiry-sold"><Check size={13} /> Sold / not on shelf</button>
            <button type="button" disabled={busy} className={lightBtn} onClick={() => doMark("ignore", "Hidden")}><EyeOff size={13} /> Hide</button>
          </div>
        )}
        {items.length > 0 && (
          <div className="overflow-x-auto bg-white rounded-2xl border border-[#D9E6E3]">
            <table className="w-full text-sm" data-testid="expiry-table">
              <thead className="text-left text-xs text-[#5B6F6B] border-b border-[#D9E6E3]">
                <tr>
                  <th className="px-3 py-2 w-8"><input type="checkbox" className={box} checked={all} aria-label="Select all"
                    onChange={() => setTicked(all ? new Set() : new Set(ids))} data-testid="expiry-all" /></th>
                  <th className="px-3 py-2 font-medium">Medicine</th>
                  <th className="px-3 py-2 font-medium">Batch</th>
                  <th className="px-3 py-2 font-medium">Expiry</th>
                  <th className="px-3 py-2 font-medium">On shelf</th>
                  <th className="px-3 py-2 font-medium">Supplier</th>
                  <th className="px-3 py-2 font-medium">Bought</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#D9E6E3]">
                {items.map((x) => (
                  <tr key={x.key} className={ticked.has(x.key) ? "bg-[#F1F8F7]" : ""} data-testid="expiry-row">
                    <td className="px-3 py-2"><input type="checkbox" className={box} checked={ticked.has(x.key)} onChange={(e) => toggle(x.key, e.nativeEvent)} /></td>
                    <td className="px-3 py-2 font-medium text-[#1A2E2C]">{x.item}</td>
                    <td className="px-3 py-2">{x.batch}</td>
                    <td className={`px-3 py-2 whitespace-nowrap ${x.expired ? "text-[#B04A3A] font-semibold" : ""}`}>{monthYear(x.expiry)}{x.expired && " (expired)"}</td>
                    <td className="px-3 py-2 tabular-nums">{x.qty != null ? `${+x.qty.toFixed(2)} ${x.unit}` : x.bought_qty ? `bought ${x.bought_qty} ${x.unit}` : ""}</td>
                    <td className="px-3 py-2">{x.supplier}</td>
                    <td className="px-3 py-2 whitespace-nowrap text-[#5B6F6B]">{shortDate(x.bought_on)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && items.length === 0 && data.have_batches && <p className="text-sm text-[#5B6F6B]">Nothing expiring in the next {span(months)}. 👍</p>}
      </div>
    </AppShell>
  );
}

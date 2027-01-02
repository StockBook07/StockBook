import React, { useCallback, useEffect, useState } from "react";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { addMoney, lineProblem } from "../lib/money";
import { Download, ChevronDown, ChevronRight, Check } from "lucide-react";
import { PageHeader, Card, Tabs, lightBtn, primaryBtn, input, shortDate, downloadCsv, money } from "../components/PageBits";
import MedName from "../components/MedName";

function LostSales() {
  const [days, setDays] = useState(30);
  const [data, setData] = useState(null);
  useEffect(() => {
    api.get("/reports/lost-sales", { params: { days } }).then((r) => setData(r.data))
      .catch((err) => toast.error(formatApiError(err.response?.data?.detail)));
  }, [days]);
  const items = data?.items || [];
  const csv = () => downloadCsv(`asked-for-${days}-days.csv`, [["Medicine", "Times noted", "Days", "Ordered", "Company", "Supplier", "Tally stock", "Last noted"],
    ...items.map((x) => [x.name, x.times, x.days, x.ordered, x.company, x.supplier, x.stock ?? "", x.last])]);
  return (
    <>
      <p className="mb-4 text-sm text-[#5B6F6B] max-w-3xl">
        Every medicine your staff noted as running out or asked for. The ones at the top run out again and again — keep more of them
        on the shelf so customers don't go to another shop.
      </p>
      <div className="flex flex-wrap items-center gap-2 mb-4">
        {[7, 30, 90, 365].map((d) => (
          <button key={d} type="button" onClick={() => setDays(d)} data-testid={`lost-days-${d}`}
            className={`pill-btn px-3 py-1.5 text-xs border ${days === d ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3]"}`}>
            {d === 365 ? "1 year" : `${d} days`}
          </button>
        ))}
        <button type="button" className={`${lightBtn} ml-auto`} onClick={csv} disabled={!items.length}><Download size={13} /> Excel (CSV)</button>
      </div>
      {data && <p className="mb-3 text-sm text-[#1A2E2C]">{data.total} items noted since {shortDate(data.since)} · {items.length} different medicines</p>}
      {items.length > 0 && (
        <div className="overflow-x-auto bg-white rounded-2xl border border-[#D9E6E3]">
          <table className="w-full text-sm" data-testid="lost-table">
            <thead className="text-left text-xs text-[#5B6F6B] border-b border-[#D9E6E3]">
              <tr>
                <th className="px-3 py-2 font-medium">Medicine</th>
                <th className="px-3 py-2 font-medium text-right">Times noted</th>
                <th className="px-3 py-2 font-medium text-right">Ordered</th>
                <th className="px-3 py-2 font-medium">Supplier</th>
                <th className="px-3 py-2 font-medium text-right">Stock in Tally</th>
                <th className="px-3 py-2 font-medium">Last noted</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#D9E6E3]">
              {items.map((x) => (
                <tr key={(x.medicine_id || "") + x.name} data-testid="lost-row">
                  <td className="px-3 py-2"><span className="font-medium text-[#1A2E2C]">{x.name}</span>{x.company && <span className="text-xs text-[#5B6F6B]"> · {x.company}</span>}</td>
                  <td className="px-3 py-2 text-right tabular-nums"><b>{x.times}</b>{x.days !== x.times && <span className="text-xs text-[#5B6F6B]"> ({x.days} days)</span>}</td>
                  <td className="px-3 py-2 text-right tabular-nums">{x.ordered}</td>
                  <td className="px-3 py-2">{x.supplier}</td>
                  <td className={`px-3 py-2 text-right tabular-nums ${x.stock != null && x.stock <= 0 ? "text-[#B04A3A] font-semibold" : ""}`}>
                    {x.stock != null ? `${+Number(x.stock).toFixed(2)} ${x.unit}` : ""}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap text-[#5B6F6B]">{shortDate(x.last)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

function CreditForm({ s, onDone }) {
  const [ids, setIds] = useState(() => new Set(s.credit_pending.map((x) => x.id)));
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    if (!ids.size) return;
    setBusy(true);
    try {
      await api.post("/returns-credit", { ids: [...ids], received: true, amount, note });
      toast.success("Credit note saved");
      onDone();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const flip = (id) => setIds((t) => { const n = new Set(t); n.has(id) ? n.delete(id) : n.add(id); return n; });
  return (
    <div className="mt-3 border-t border-[#D9E6E3] pt-3">
      <ul className="text-sm divide-y divide-[#EAF3F1]">
        {s.credit_pending.map((x) => (
          <li key={x.id} className="flex items-center gap-2 py-1.5">
            <input type="checkbox" className="h-4 w-4 accent-[#0F766E]" checked={ids.has(x.id)} onChange={() => flip(x.id)} />
            <span className="text-[#1A2E2C]"><MedName name={x.medicine_name} id={x.medicine_id} /></span>
            <span className="text-xs text-[#5B6F6B]">{x.quantity}{x.mrp && ` · MRP ${x.mrp}`} · returned {shortDate(x.returned_at)}
              {x.value === null && <b className="ml-1 font-medium text-[#B04A3A]">{lineProblem(x)}, not counted</b>}</span>
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <input className={`${input} max-w-[150px]`} placeholder="Amount ₹" value={amount} onChange={(e) => setAmount(e.target.value)} inputMode="decimal" />
        <input className={`${input} max-w-[220px]`} placeholder="Credit note no." value={note} onChange={(e) => setNote(e.target.value)} />
        <button type="button" className={primaryBtn} disabled={busy || !ids.size} onClick={save} data-testid="credit-save">
          <Check size={15} /> Credit note received ({ids.size})
        </button>
      </div>
    </div>
  );
}

function Suppliers() {
  const [data, setData] = useState(null);
  const [open, setOpen] = useState(null);
  const load = useCallback(() => api.get("/reports/suppliers").then((r) => setData(r.data))
    .catch((err) => toast.error(formatApiError(err.response?.data?.detail))), []);
  useEffect(() => { load(); }, [load]);
  const rows = data?.suppliers || [];
  const totalDue = addMoney(rows.map((x) => Math.abs(x.due || 0)));
  const totalCredit = addMoney(rows.map((x) => x.credit_value));
  const notCounted = rows.reduce((n, x) => n + (x.not_counted || 0), 0);
  return (
    <>
      <p className="mb-4 text-sm text-[#5B6F6B] max-w-3xl">
        Each supplier's balance (from Tally) and the items you returned whose credit note hasn't come yet. When a credit note arrives,
        open the supplier and tick what it covers.
      </p>
      {data && (
        <p className="mb-3 text-sm text-[#1A2E2C]" data-testid="suppliers-summary">
          {totalDue > 0 && <>Supplier balances in Tally: <b>{money(totalDue)}</b>{data.dues_updated && <span className="text-[#5B6F6B]"> ({shortDate(data.dues_updated)})</span>}
            {!data.dues_checked && <b className="font-medium text-[#B04A3A]" data-testid="dues-unverified"> not verified</b>} · </>}
          Credit notes pending: <b>{money(totalCredit)}</b> at MRP{notCounted > 0 && <b className="font-medium text-[#B04A3A]" data-testid="credit-not-counted"> ({notCounted} item{notCounted === 1 ? "" : "s"} not counted: MRP or quantity missing or unclear)</b>}
          {totalDue > 0 && !data.dues_checked && <span className="block text-xs text-[#5B6F6B] mt-1">Advances and dues are not told apart yet, so this total can be too high. Check the balance in Tally before you pay.</span>}
          {!data.dues_updated && <span className="block text-xs text-[#5B6F6B] mt-1">Supplier balances come with the next Tally sync (the Tally computer needs the newest upload script).</span>}
        </p>
      )}
      <div className="grid gap-3">
        {rows.map((s) => (
          <Card key={s.supplier_id} data-testid="supplier-money-row">
            <button type="button" className="w-full flex items-center gap-3 text-left" onClick={() => setOpen(open === s.supplier_id ? null : s.supplier_id)}
              disabled={!s.credit_pending.length}>
              {s.credit_pending.length ? (open === s.supplier_id ? <ChevronDown size={16} /> : <ChevronRight size={16} />) : <span className="w-4" />}
              <span className="font-medium text-[#1A2E2C]">{s.name}</span>
              <span className="ml-auto text-sm text-right">
                {s.due != null && <span className="block">Tally balance <b>{money(s.due)}</b></span>}
                {s.credit_pending.length > 0 && <span className="block text-xs text-[#B04A3A]">{s.credit_pending.length} returned item{s.credit_pending.length > 1 ? "s" : ""} waiting for credit · {money(s.credit_value)}{s.not_counted > 0 && `, ${s.not_counted} not counted`}</span>}
              </span>
            </button>
            {open === s.supplier_id && <CreditForm s={s} onDone={() => { setOpen(null); load(); }} />}
          </Card>
        ))}
        {data && rows.length === 0 && <p className="text-sm text-[#5B6F6B]">Nothing owed and no credit notes waiting.</p>}
      </div>
    </>
  );
}

export default function ShopReports() {
  const [tab, setTab] = useState("lost");
  return (
    <AppShell>
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-8 md:py-12">
        <PageHeader kicker="Reports" title="Shop reports" />
        <Tabs value={tab} onChange={setTab} tabs={[{ id: "lost", label: "Most asked-for (lost sales)" }, { id: "suppliers", label: "Supplier dues & credit notes" }]} />
        {tab === "lost" ? <LostSales /> : <Suppliers />}
      </div>
    </AppShell>
  );
}

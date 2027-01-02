import React, { useCallback, useEffect, useRef, useState } from "react";
import { useLiveRefresh } from "../lib/live";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Search, Check, AlertTriangle, History as HistoryIcon, BarChart3 } from "lucide-react";
import { CategoryBadge, categoryById } from "../lib/categories";
import DateField from "../components/DateField";
import { useFeatures } from "../lib/features";
import MedName from "../components/MedName";

const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const daysAgo = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return iso(d); };
const PRESETS = [
  ["Last 7 days", () => [daysAgo(6), iso(new Date())]],
  ["Last 30 days", () => [daysAgo(29), iso(new Date())]],
  ["This month", () => { const d = new Date(); return [iso(new Date(d.getFullYear(), d.getMonth(), 1)), iso(d)]; }],
  ["This year", () => { const d = new Date(); return [iso(new Date(d.getFullYear(), 0, 1)), iso(d)]; }],
  ["Everything", () => ["", ""]],
];
const PAGE = 200;

function DateRange({ from, to, setFrom, setTo }) {
  return (
    <div className="flex flex-wrap items-center gap-2">
      {PRESETS.map(([label, fn]) => (
        <button key={label} onClick={() => { const [a, b] = fn(); setFrom(a); setTo(b); }}
          className="pill-btn px-3 py-1.5 text-xs border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1]">{label}</button>
      ))}
      <DateField small value={from} onChange={(v) => v && setFrom(v)} testid="from-date" placeholder="From" />
      <span className="text-[#5B6F6B] text-sm">to</span>
      <DateField small value={to} onChange={(v) => v && setTo(v)} testid="to-date" placeholder="To" />
    </div>
  );
}

function Bars({ rows, label, value, extra }) {
  const max = Math.max(1, ...rows.map((r) => r[value] || 0));
  if (!rows.length) return <div className="text-sm text-[#5B6F6B] py-4">Nothing in this period.</div>;
  return (
    <ul className="space-y-1.5">
      {rows.map((r, i) => (
        <li key={i} className="text-sm">
          <div className="flex justify-between gap-3">
            <span className="truncate text-[#1A2E2C]">{label(r)}</span>
            <span className="text-[#5B6F6B] shrink-0">{r[value]}{extra ? extra(r) : ""}</span>
          </div>
          <div className="h-1.5 rounded-full bg-[#EAF3F1] mt-1">
            <div className="h-1.5 rounded-full bg-[#0F766E]" style={{ width: `${(100 * (r[value] || 0)) / max}%` }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

function Reports({ from, to }) {
  const [data, setData] = useState(null);
  const { urgent: urgentOn } = useFeatures();
  useEffect(() => {
    api.get("/reports", { params: { date_from: from || undefined, date_to: to || undefined } })
      .then((r) => setData(r.data)).catch((err) => toast.error(formatApiError(err.response?.data?.detail)));
  }, [from, to]);
  if (!data) return <div className="text-[#5B6F6B] py-10 text-center">Loading…</div>;
  const t = data.totals;
  const cards = [["Items noted", t.items], ["Ordered", t.ordered], ...(urgentOn ? [["Urgent", t.urgent]] : []), ["Days", t.days]];
  const card = "bg-white rounded-2xl border border-[#D9E6E3] p-5";
  return (
    <div className="space-y-5" data-testid="reports">
      <div className={`grid grid-cols-2 ${urgentOn ? "md:grid-cols-4" : "md:grid-cols-3"} gap-3`}>
        {cards.map(([k, v]) => (
          <div key={k} className={card}>
            <div className="text-xs uppercase tracking-wider text-[#5B6F6B]">{k}</div>
            <div className="font-serif text-4xl text-[#1A2E2C] mt-1">{(v || 0).toLocaleString()}</div>
          </div>
        ))}
      </div>
      <div className="grid lg:grid-cols-2 gap-5">
        <div className={card}>
          <h3 className="font-serif text-2xl text-[#1A2E2C] mb-1">Runs short most often</h3>
          <p className="text-xs text-[#5B6F6B] mb-3">Keep more of these in stock.</p>
          <table className="w-full text-sm" data-testid="top-items">
            <thead><tr className="text-left text-xs uppercase tracking-wider text-[#5B6F6B]">
              <th className="py-1">Medicine</th><th className="py-1 text-right">Times</th><th className="py-1 text-right">Ordered</th><th className="py-1 text-right">Last</th></tr></thead>
            <tbody>
              {data.top_items.map((r, i) => (
                <tr key={i} className="border-t border-[#EAF3F1]">
                  <td className="py-1.5 pr-2">{r.name}</td><td className="py-1.5 text-right font-medium">{r.times}</td>
                  <td className="py-1.5 text-right text-[#5B6F6B]">{r.ordered}</td><td className="py-1.5 text-right text-[#5B6F6B] whitespace-nowrap">{r.last_date}</td>
                </tr>
              ))}
              {!data.top_items.length && <tr><td colSpan={4} className="py-4 text-[#5B6F6B]">Nothing in this period.</td></tr>}
            </tbody>
          </table>
        </div>
        <div className="space-y-5">
          <div className={card}>
            <h3 className="font-serif text-2xl text-[#1A2E2C] mb-3">Ordered from each supplier</h3>
            <Bars rows={data.by_supplier} label={(r) => r.name} value="ordered" />
          </div>
          <div className={card}>
            <h3 className="font-serif text-2xl text-[#1A2E2C] mb-3">Month by month</h3>
            <Bars rows={data.by_month} label={(r) => r.month} value="items" extra={(r) => ` (${r.ordered} ordered)`} />
          </div>
          <div className="grid sm:grid-cols-2 gap-5">
            <div className={card}>
              <h3 className="font-serif text-xl text-[#1A2E2C] mb-3">Noted by</h3>
              <Bars rows={data.by_person} label={(r) => r.name} value="items" />
            </div>
            <div className={card}>
              <h3 className="font-serif text-xl text-[#1A2E2C] mb-3">Sections</h3>
              <Bars rows={data.by_category} label={(r) => (r.category ? categoryById(r.category)?.label || r.category : "No section")} value="items" />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

export default function HistoryPage() {
  const [tab, setTab] = useState("history");
  const { urgent: urgentOn } = useFeatures();
  const [from, setFrom] = useState(daysAgo(29));
  const [to, setTo] = useState(iso(new Date()));
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  useEffect(() => { if (!urgentOn && status === "urgent") setStatus(""); }, [urgentOn, status]);
  const [supplierId, setSupplierId] = useState("");
  const [suppliers, setSuppliers] = useState([]);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  useEffect(() => { api.get("/suppliers").then((r) => setSuppliers(r.data)).catch(() => {}); }, []);

  const params = useCallback((offset) => ({
    date_from: from || undefined, date_to: to || undefined, q: q || undefined,
    status: status || undefined, supplier_id: supplierId || undefined, limit: PAGE, offset,
  }), [from, to, q, status, supplierId]);

  const shownCount = useRef(0);
  shownCount.current = items.length;
  // quiet: a change made on another phone or computer - fetch the rows shown again, without "Loading…"
  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const p = params(0);
      if (quiet) p.limit = Math.max(p.limit || 0, shownCount.current);
      const r = await api.get("/history", { params: p });
      setItems(r.data); setTotal(Number(r.headers["x-total-count"] || r.data.length));
    } catch (err) { if (!quiet) toast.error(formatApiError(err.response?.data?.detail)); }
    finally { if (!quiet) setLoading(false); }
  }, [params]);
  useLiveRefresh(() => { if (tab === "history") load(true); });

  useEffect(() => { if (tab !== "history") return; const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load, tab]);

  const more = async () => {
    const r = await api.get("/history", { params: params(items.length) });
    setItems((p) => [...p, ...r.data]);
  };

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-6xl">
        <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Records</div>
        <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#1A2E2C]">History & reports</h1>
        <p className="mt-2 text-[#5B6F6B] text-sm">Everything the team noted, what was ordered and from whom.</p>

        <div className="flex gap-2 mt-6 mb-4">
          {[["history", "History", HistoryIcon], ["reports", "Reports", BarChart3]].map(([k, label, Icon]) => (
            <button key={k} data-testid={`tab-${k}`} onClick={() => setTab(k)}
              className={`pill-btn inline-flex items-center gap-2 px-5 py-2 text-sm border ${tab === k ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3]"}`}>
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>

        <div className="mb-5"><DateRange from={from} to={to} setFrom={setFrom} setTo={setTo} /></div>

        {tab === "reports" ? <Reports from={from} to={to} /> : (
          <>
            <div className="flex flex-wrap gap-2 mb-4">
              <div className="relative flex-1 min-w-[220px] max-w-md">
                <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search medicine or person…" data-testid="history-search" data-main-input
                  className="w-full pl-11 pr-4 py-2.5 rounded-full bg-white border border-[#D9E6E3] focus:outline-none" />
              </div>
              <select value={status} onChange={(e) => setStatus(e.target.value)} data-testid="history-status"
                className="px-4 py-2.5 rounded-full border border-[#D9E6E3] bg-white text-sm">
                <option value="">All items</option><option value="ordered">Ordered</option>
                <option value="pending">Not ordered</option>{urgentOn && <option value="urgent">Urgent</option>}
              </select>
              <select value={supplierId} onChange={(e) => setSupplierId(e.target.value)}
                className="px-4 py-2.5 rounded-full border border-[#D9E6E3] bg-white text-sm max-w-[14rem]">
                <option value="">All suppliers</option>
                {suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </div>
            <div className="bg-white rounded-2xl border border-[#D9E6E3] overflow-x-auto">
              <table className="w-full text-sm" data-testid="history-table">
                <thead className="bg-[#EAF3F1] text-left text-xs uppercase tracking-wider text-[#5B6F6B]">
                  <tr><th className="px-4 py-3">Date</th><th className="px-4 py-3">Medicine</th><th className="px-4 py-3">Left</th>
                    <th className="px-4 py-3">Noted by</th><th className="px-4 py-3">Ordered</th></tr>
                </thead>
                <tbody>
                  {loading ? <tr><td colSpan={5} className="px-4 py-10 text-center text-[#5B6F6B]">Loading…</td></tr>
                    : items.length === 0 ? <tr><td colSpan={5} className="px-4 py-10 text-center text-[#5B6F6B]">Nothing found.</td></tr>
                    : items.map((l) => (
                      <tr key={l.id} className="border-t border-[#D9E6E3] align-top">
                        <td className="px-4 py-2.5 whitespace-nowrap text-[#5B6F6B]">{l.date}</td>
                        <td className="px-4 py-2.5">
                          <div className="font-medium text-[#1A2E2C]">
                            {l.urgent && urgentOn ? <AlertTriangle size={13} className="inline text-[#B04A3A] mr-1 -mt-0.5" /> : null}<MedName name={l.medicine_name} id={l.medicine_id} />
                          </div>
                          {l.category && <div className="mt-1"><CategoryBadge id={l.category} /></div>}
                        </td>
                        <td className="px-4 py-2.5">{l.quantity || "—"}</td>
                        <td className="px-4 py-2.5 text-[#5B6F6B]">{l.added_by_name}</td>
                        <td className="px-4 py-2.5">
                          {l.ordered_supplier_name
                            ? <span className="inline-flex items-center gap-1 text-[#115E59]"><Check size={13} /> {l.ordered_supplier_name}
                                {l.ordered_by_name && <span className="text-xs text-[#5B6F6B]"> · {l.ordered_by_name}</span>}</span>
                            : <span className="text-[#B04A3A]">Not ordered{l.suppliers?.length ? ` (${l.suppliers.map((s) => s.name).join(", ")})` : ""}</span>}
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            {!loading && items.length > 0 && (
              <div className="mt-3 flex items-center justify-between text-sm text-[#5B6F6B]">
                <span>Showing {items.length.toLocaleString()} of {total.toLocaleString()}</span>
                {items.length < total && <button onClick={more} className="pill-btn px-5 py-2 border border-[#D9E6E3] bg-white">Show more</button>}
              </div>
            )}
          </>
        )}
      </div>
    </AppShell>
  );
}

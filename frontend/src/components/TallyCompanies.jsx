import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Building2 } from "lucide-react";
import { api } from "../lib/api";

const n = (x) => Number(x || 0).toLocaleString();
const day = (d) => (d ? new Date(`${d}T00:00:00`).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "");
const btn = "min-h-[40px] px-4 rounded-full text-sm font-medium disabled:opacity-50";

const about = (c) => {
  if (c.state === "on") return `On. ${n(c.bills)} purchase bills saved.`;
  if (c.state === "off") return `Off. ${n(c.bills)} purchase bills kept.`;
  if (c.state === "count") return c.count ? "Counted. Nothing is saved yet." : "Waiting for the shop computer to count it. Nothing is saved yet.";
  return "Not chosen. Nothing is read from it.";
};

/** Choose which Tally companies sync. A new one is only counted; its data is saved after "Start sync".
 *  Nothing shows until the connector has listed a company. */
export default function TallyCompanies({ refresh, onChange }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const load = useCallback(() => api.get("/tally/companies").then((r) => setData(r.data)).catch(() => { /* offline: keep what is shown */ }), []);
  useEffect(() => { load(); }, [load, refresh]);

  const act = async (c, action) => {
    if (action === "approve" && !window.confirm(`Start sync for ${c.name}?\n\nA backup is made first. Then its medicines and purchase bills are saved in Stockbook.${c.count?.suppliers_new ? `\n\n${n(c.count.suppliers_new)} new suppliers will be added with the names they have in Tally. To merge or rename them first, press Cancel and open "New suppliers from Tally".` : ""}`)) return;
    if (action === "off" && !window.confirm(`Turn off ${c.name}?\n\nNo new bills will come from it. Bills already saved are kept.`)) return;
    setBusy(c.name);
    try {
      const r = await api.put("/tally/companies", { name: c.name, action });
      setData(r.data);
      onChange?.();
    } catch (e) {
      toast.error(e?.response?.data?.detail || "Could not save. Please try again.");
    } finally { setBusy(""); }
  };

  if (!data?.companies?.length) return null;
  const anyOn = data.companies.some((c) => c.approved_at);
  return (
    <div className="mt-4 rounded-2xl border border-[#D9E6E3] p-4" data-testid="tally-companies">
      <div className="font-medium text-sm text-[#1A2E2C] flex items-center gap-2"><Building2 size={16} /> Tally companies</div>
      <p className="text-xs text-[#5B716D] mt-1">Only the companies you turn on are saved. A company must be open in Tally to sync.</p>
      <ul className="mt-2 divide-y divide-[#E6EFED]">
        {data.companies.map((c) => (
          <li key={c.name} className="py-3" data-testid={`tally-company-${c.name}`}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="min-w-0 flex-1 basis-48">
                <div className="text-sm font-medium text-[#1A2E2C] break-words">{c.name}</div>
                <div className="text-xs text-[#5B716D]">{about(c)}</div>
              </div>
              {c.state === "seen" || c.state === "off" ? (
                <button type="button" disabled={!!busy} onClick={() => act(c, "choose")} className={`${btn} bg-[#0F766E] text-white hover:bg-[#115E59]`}>
                  {c.approved_at ? "Turn on" : "Choose"}
                </button>
              ) : (
                <button type="button" disabled={!!busy} onClick={() => act(c, "off")} className={`${btn} border border-[#D9E6E3] text-[#B04A3A] hover:bg-[#FBEFEC]`}>
                  {c.state === "on" ? "Turn off" : "Cancel"}
                </button>
              )}
            </div>
            {c.count && (
              <div className="mt-3 rounded-xl bg-[#F3F8F7] p-3 text-sm text-[#1A2E2C]" data-testid="tally-count">
                <div><b>{n(c.count.bills)}</b> purchase bills{c.count.first_bill && `, ${day(c.count.first_bill)} to ${day(c.count.last_bill)}`}</div>
                <div><b>{n(c.count.medicines)}</b> medicines, {n(c.count.medicines_new)} of them new in Stockbook</div>
                {c.count.medicines_deleted > 0 && <div>{n(c.count.medicines_deleted)} medicines you deleted earlier will stay deleted</div>}
                <div><b>{n(c.count.suppliers)}</b> suppliers, {n(c.count.suppliers_new)} of them new</div>
                {c.count.suppliers_new > 0 && <div className="text-xs text-[#5B716D] mt-1">Check them first under New suppliers from Tally, below.</div>}
                <button type="button" disabled={!!busy} onClick={() => act(c, "approve")} className={`${btn} mt-3 bg-[#0F766E] text-white hover:bg-[#115E59]`}>
                  {busy === c.name ? "Making a backup…" : "Start sync"}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {data.old_bills > 0 && (
        <p className="text-xs text-[#5B716D] mt-1" data-testid="tally-old-bills">
          {n(data.old_bills)} older bills came before you chose a company. They are kept{anyOn ? ", but not used for rates, stock or expiry." : ". Once a company is on, they are no longer used for rates, stock or expiry."}
        </p>
      )}
    </div>
  );
}

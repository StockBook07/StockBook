import React, { useCallback, useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Store, Trash2 } from "lucide-react";
import SettingsSection from "./SettingsSection";
import SupplierPicker from "./SupplierPicker";

/** Settings: the Desk login (shop phone for visiting suppliers) and the suppliers shown first on it. */
export default function DeskCard({ suppliers }) {
  const [list, setList] = useState(null);
  const [adding, setAdding] = useState("");
  const load = useCallback(() => api.get("/desk/setup").then((r) => setList(r.data.suppliers)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn) => {
    try { const { data } = await fn(); if (data?.suppliers) setList(data.suppliers); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const add = (id) => { setAdding(""); if (id) run(() => api.post("/desk/visiting", { supplier_id: id })); };
  const taken = new Set((list || []).map((x) => x.id));

  return (
    <SettingsSection id="desk-card" title="Desk (shop phone for visiting suppliers)" icon={Store}
      keywords="desk supplier visiting local notebook shortage list lock phone can bring tick"
      desc="Visiting suppliers see today's shortage list on the shop phone and tick what they can bring — like the notebook.">
      <ol className="mt-4 text-sm text-[#1A2E2C] space-y-1.5 list-decimal pl-5">
        <li>In <b>Team accounts</b>, make a new login with the role <b>Desk</b>, and log in with it on the shop phone.</li>
        <li>When a supplier comes, tap their name, press <b>Lock</b> (top right) and give them the phone.</li>
        <li>They see only the medicines still to order and tick what they can bring — no supplier names, nothing to delete or change, no going back.</li>
        <li>To unlock: the Desk password, or the phone's own lock (fingerprint / PIN) in the Stockbook app.</li>
        <li>Their ticks show on Today's Board as <b>Can bring</b>. You decide whom to order from.</li>
      </ol>

      <div className="mt-5 text-xs uppercase tracking-wider text-[#5B6F6B]">Visiting suppliers (shown first on the Desk)</div>
      {list && list.length === 0 && <p className="mt-2 text-sm text-[#5B6F6B]">None yet. Every supplier can still be found by name on the Desk.</p>}
      {list && list.length > 0 && (
        <ul className="mt-2 divide-y divide-[#D9E6E3] rounded-xl border border-[#D9E6E3] bg-white" data-testid="desk-visiting">
          {list.map((x) => (
            <li key={x.id} className="flex items-center gap-3 px-3 py-2.5">
              <span className="flex-1 min-w-0 font-medium [overflow-wrap:anywhere]">{x.name}</span>
              <button type="button" title="Remove from the Desk's first list" onClick={() => run(() => api.delete(`/desk/visiting/${x.id}`))}
                className="p-2 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 max-w-sm">
        <SupplierPicker suppliers={suppliers.filter((s) => !taken.has(s.id))} value={adding} onChange={add}
          placeholder="Add a visiting supplier…" testid="desk-add" />
      </div>
    </SettingsSection>
  );
}

import React, { useCallback, useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Store, RefreshCw, Trash2, Tablet, Lock } from "lucide-react";
import SettingsSection from "./SettingsSection";
import SupplierPicker from "./SupplierPicker";
import { askConfirm } from "./ConfirmDialog";

/** Settings: the shop tablet for visiting suppliers (shortage list + "I can bring" ticks) and their PINs. */
export default function CounterCard({ suppliers }) {
  const [list, setList] = useState(null);
  const [adding, setAdding] = useState("");
  const load = useCallback(() => api.get("/counter/setup").then((r) => setList(r.data.suppliers)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  const run = async (fn) => {
    try { const { data } = await fn(); if (data?.suppliers) setList(data.suppliers); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const add = (id) => { setAdding(""); if (id) run(() => api.post("/counter/suppliers", { supplier_id: id })); };
  const makeDevice = async () => {
    if (!(await askConfirm("Make THIS device the supplier screen? You will be logged out here, and it will only show the shortage list. "
      + "To close it later, press 'Owner: close supplier screen' and type your username and password.", { yes: "Make supplier screen", title: "Supplier screen" }))) return;
    try {
      const { data } = await api.post("/counter/device");
      localStorage.setItem("sb-counter", data.token);
      localStorage.removeItem("access_token");
      window.location.href = "/";
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const lockAll = async () => {
    if (!(await askConfirm("Switch off the supplier screen on every device (for example, if the tablet is lost)? You can set one up again here.", { yes: "Switch off" }))) return;
    try { await api.post("/counter/lock-all"); toast.success("Supplier screens switched off"); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const taken = new Set((list || []).map((x) => x.supplier_id));

  return (
    <SettingsSection id="counter-card" title="Supplier screen (shop tablet)" icon={Store}
      keywords="supplier screen tablet visiting local supplier pin notebook shortage list kiosk counter can bring"
      desc="A tablet at the shop where visiting suppliers see today's shortage list and tick what they can bring — like the notebook.">
      <ul className="mt-4 text-sm text-[#2C312E] space-y-1 list-disc pl-5">
        <li>Suppliers see only the medicines still to order (name, company, quantity required) — no supplier names, nothing to delete or change.</li>
        <li>Each visiting supplier types their own 4-digit PIN. Nobody sees another supplier's ticks.</li>
        <li>Their ticks show on Today's Board as <b>Can bring</b>. You decide whom to order from.</li>
      </ul>

      <div className="mt-5 text-xs uppercase tracking-wider text-[#6B726C]">Visiting suppliers and their PINs</div>
      {list && list.length === 0 && <p className="mt-2 text-sm text-[#6B726C]">None yet. Add the suppliers who come to the shop.</p>}
      {list && list.length > 0 && (
        <ul className="mt-2 divide-y divide-[#E5E1DB] rounded-xl border border-[#E5E1DB] bg-white" data-testid="counter-suppliers">
          {list.map((x) => (
            <li key={x.supplier_id} className="flex items-center gap-3 px-3 py-2.5">
              <span className="flex-1 min-w-0 font-medium [overflow-wrap:anywhere]">{x.name}</span>
              <span className="font-mono text-xl tracking-[0.25em] font-semibold text-[#3D4D40]" data-testid="counter-pin">{x.pin}</span>
              <button type="button" title="Give a new PIN (the old one stops working)" onClick={() => run(() => api.post(`/counter/suppliers/${x.supplier_id}/new-pin`))}
                className="p-2 rounded-full text-[#6B726C] hover:bg-[#F2EFEB]"><RefreshCw size={15} /></button>
              <button type="button" title="Remove (their PIN stops working)" onClick={() => run(() => api.delete(`/counter/suppliers/${x.supplier_id}`))}
                className="p-2 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 max-w-sm">
        <SupplierPicker suppliers={suppliers.filter((s) => !taken.has(s.id))} value={adding} onChange={add}
          placeholder="Add a visiting supplier…" testid="counter-add" />
        <p className="mt-1 text-xs text-[#6B726C]">Not in the list? Add them under Suppliers first.</p>
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <button type="button" onClick={makeDevice} data-testid="counter-make-device"
          className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#4A5D4E] text-white text-sm">
          <Tablet size={16} /> Make this device the supplier screen
        </button>
        <button type="button" onClick={lockAll} className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#E5E1DB] bg-white text-sm text-[#B04A3A]">
          <Lock size={15} /> Switch off on all devices
        </button>
      </div>
      <p className="mt-2 text-xs text-[#6B726C]">Open Stockbook on the shop tablet, log in as admin, come here and press the green button on the tablet.</p>
    </SettingsSection>
  );
}

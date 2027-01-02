import React, { useState } from "react";
import { api, formatApiError } from "../lib/api";
import { saveDownload } from "../lib/device";
import { toast } from "sonner";
import { Download, FileSpreadsheet } from "lucide-react";
import PasswordInput from "./PasswordInput";
import SettingsSection from "./SettingsSection";

// An error that came instead of a file is inside the file
const reason = async (err) => {
  try { return JSON.parse(await err.response.data.text()).detail; } catch { return err.response?.data?.detail; }
};

// Settings card: all records of the shop as files that Excel and other programs open.
export default function DataExportCard() {
  const [phones, setPhones] = useState(false);
  const [mine, setMine] = useState("");
  const [busy, setBusy] = useState(false);

  const make = async () => {
    setBusy(true);
    try {
      const res = await api.post("/export/data", { customer_phones: phones, admin_password: phones ? mine : "" }, { responseType: "blob", timeout: 300000 });
      const name = /filename=([\w.-]+)/.exec(res.headers?.["content-disposition"] || "")?.[1] || "stockbook-data.zip";
      await saveDownload(res.data, name, "application/zip");
      setPhones(false);
    } catch (err) { toast.error(formatApiError(await reason(err))); }
    finally { setMine(""); setBusy(false); }
  };

  return (
    <SettingsSection id="data-export-card" keywords="export data excel csv download move records spreadsheet" title="Export your data" icon={FileSpreadsheet}
      desc="All your records as files that open in Excel">
      <p className="text-sm text-[#5B6F6B]">
        Medicines, suppliers, daily items, returns, credit book, customer orders and more, one file for each, with a list that explains every column.
        Passwords and photos are not in it. To restore Stockbook itself, use "Download full backup".
      </p>
      <label className="mt-3 flex items-start gap-2.5 text-sm cursor-pointer">
        <input type="checkbox" data-testid="export-phones" checked={phones} onChange={(e) => { setPhones(e.target.checked); setMine(""); }} className="mt-0.5 w-4 h-4 accent-[#0F766E]" />
        <span>Include customers' phone numbers and addresses</span>
      </label>
      {phones && (
        <div className="mt-3 rounded-2xl border border-[#F0D9A8] bg-[#FFF8E8] p-3 text-sm text-[#6B4E16]" data-testid="export-warning">
          <b>This is your customers' private information.</b> Anyone who gets the file can read it. Share it only with people you trust,
          and delete it when you no longer need it. Activity will show who made this export and when.
          <div className="mt-3 max-w-xs">
            <div className="mb-1 text-[#0F2E2A]">Your own login password</div>
            <PasswordInput testid="export-password" value={mine} onChange={setMine} placeholder="Your own login password" autoComplete="current-password"
              className="w-full px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
          </div>
        </div>
      )}
      <button data-testid="export-make" onClick={make} disabled={busy || (phones && !mine)}
        className="pill-btn mt-4 inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
        <Download size={15} /> {busy ? "Making the files…" : "Export my data"}
      </button>
    </SettingsSection>
  );
}

import React, { useState } from "react";
import { toast } from "sonner";
import { Download, PlugZap } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import PasswordInput from "./PasswordInput";

const btn = "min-h-[40px] px-4 rounded-full text-sm font-medium disabled:opacity-50";

/** One file, run once on the computer where Tally is. After that everything is done from Stockbook. */
export default function ConnectTally({ connected, onChange }) {
  const [open, setOpen] = useState(false);
  const [mine, setMine] = useState("");
  const [busy, setBusy] = useState(false);
  const [ready, setReady] = useState(false);

  const download = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await api.post("/tally/setup-file", { admin_password: mine });
      const url = URL.createObjectURL(new Blob([data], { type: "application/octet-stream" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = "Connect-Tally.bat";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10000);
      setMine("");
      setReady(true);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  const disconnect = async () => {
    if (!window.confirm("Disconnect the Tally computer?\n\nIt can't send anything until you connect it again. Everything saved stays.")) return;
    try { await api.delete("/tally/connector"); onChange?.(); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  return (
    <div className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4 text-sm text-[#3E4F4C]" data-testid="connect-tally">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0 flex-1 basis-48">
          <div className="font-medium text-[#1A2E2C]">{connected ? "Tally computer is set up" : "Connect the computer where Tally is"}</div>
          <div className="text-xs text-[#5B6F6B]">
            {connected ? "New versions come by themselves. Connect again only if you change the computer." : "Set it up once. Stockbook only reads Tally and never changes it."}
          </div>
        </div>
        {!open && (
          <div className="flex flex-wrap gap-2">
            {connected && <button type="button" onClick={disconnect} className={`${btn} border border-[#D9E6E3] bg-white text-[#B04A3A]`}>Disconnect</button>}
            <button type="button" onClick={() => setOpen(true)} data-testid="connect-tally-open"
              className={`${btn} inline-flex items-center gap-2 ${connected ? "border border-[#D9E6E3] bg-white" : "bg-[#0F766E] text-white hover:bg-[#115E59]"}`}>
              <PlugZap size={15} /> {connected ? "Connect again" : "Connect Tally"}
            </button>
          </div>
        )}
      </div>
      {open && (
        <>
          <ol className="list-decimal pl-5 mt-3 space-y-1">
            <li>Open this page <b>on the computer where Tally is</b>.</li>
            <li>In Tally: <b>F1</b> → Settings → Connectivity → TallyPrime acts as <b>Both</b>, port <b>9000</b>. Open your company.</li>
            <li>Type your Stockbook password and download the file. If the browser warns, choose <b>Keep</b>.</li>
            <li>Double-click <b>Connect-Tally.bat</b> within 30 minutes. If Windows asks, choose <b>Run</b>.</li>
          </ol>
          <p className="mt-3 text-xs text-[#5B6F6B]" data-testid="connect-tally-windows">
            For TallyPrime on Windows 7, 8, 10 or 11. Windows XP and Vista are too old. Once connected, you can sync from any phone or computer.
          </p>
          <form onSubmit={download} className="mt-3 flex flex-wrap items-center gap-2">
            <PasswordInput testid="connect-tally-password" value={mine} onChange={setMine} placeholder="Your password" autoComplete="current-password" required
              className="w-52 px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
            <button type="submit" disabled={busy || !mine} data-testid="connect-tally-download"
              className={`${btn} inline-flex items-center gap-2 bg-[#0F766E] text-white hover:bg-[#115E59]`}><Download size={15} /> Download file</button>
            <button type="button" onClick={() => { setOpen(false); setMine(""); setReady(false); }} className={`${btn} text-[#5B6F6B]`}>Close</button>
          </form>
          {ready && <p className="mt-2 text-[#115E59]" role="status">Downloaded. Double-click it now. Your Tally companies then show below.</p>}
        </>
      )}
    </div>
  );
}

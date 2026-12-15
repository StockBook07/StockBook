import React, { useState } from "react";
import { toast } from "sonner";
import { Copy, RefreshCw, Eye, Trash2 } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import PasswordInput from "./PasswordInput";

// A key for another computer (Tally upload, backup download). Only its end shows; the whole key shows after
// the owner types their own password (to type it into the helper script on that computer).
export default function ComputerKey({ name, label, info, copy, onChanged }) {
  const [ask, setAsk] = useState(""); // "show" | "new" | "remove"
  const [mine, setMine] = useState("");
  const [shown, setShown] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      if (ask === "show") {
        setShown((await api.post(`/keys/${name}/show`, { admin_password: mine })).data.key);
      } else if (ask === "new") {
        setShown((await api.post(`/keys/${name}/new`, { admin_password: mine })).data.key);
        toast.success("New key made. Type it on that computer: the old key no longer works.");
      } else {
        await api.delete(`/keys/${name}`, { data: { admin_password: mine } });
        setShown("");
        toast.success("Key removed. That computer can't connect until you make a new key.");
      }
      setAsk(""); setMine(""); onChanged();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const btn = "p-2 rounded-full hover:bg-white";
  const what = { show: "Show the key", new: "Make a new key (the old one stops working)", remove: "Remove the key (that computer stops connecting)" }[ask];

  return (
    <div className="rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] p-3" data-testid={`key-${name}`}>
      <div className="text-xs uppercase tracking-wider text-[#5B6F6B]">{label}</div>
      <div className="text-xs text-[#5B6F6B]">{info?.about}</div>
      <div className="flex items-center justify-between gap-2 mt-1">
        <code className="break-all" data-testid={`key-value-${name}`}>{shown || (info?.set ? info.masked : "Not made yet")}</code>
        <div className="flex shrink-0">
          {shown ? (
            <button onClick={() => copy(shown, label)} className={btn} title="Copy" data-testid={`key-copy-${name}`}><Copy size={14} /></button>
          ) : (
            <button onClick={() => setAsk(ask === "show" ? "" : "show")} className={btn} title="Show the whole key" data-testid={`key-show-${name}`}><Eye size={14} /></button>
          )}
          <button onClick={() => setAsk(ask === "new" ? "" : "new")} className={btn} title="Make a new key" data-testid={`key-new-${name}`}><RefreshCw size={14} /></button>
          {info?.set && <button onClick={() => setAsk(ask === "remove" ? "" : "remove")} className={btn} title="Remove the key" data-testid={`key-remove-${name}`}><Trash2 size={14} /></button>}
        </div>
      </div>
      {ask && (
        <form onSubmit={run} className="mt-2 flex flex-wrap items-center gap-2">
          <span className="text-xs text-[#1A2E2C] w-full">{what}: type your own password</span>
          <PasswordInput testid={`key-mine-${name}`} value={mine} onChange={setMine} placeholder="Your password" autoComplete="current-password" required
            className="w-52 px-3 py-1.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
          <button type="submit" disabled={busy || !mine} className="pill-btn px-4 py-1.5 bg-[#0F766E] text-white text-xs disabled:opacity-50" data-testid={`key-go-${name}`}>OK</button>
          <button type="button" onClick={() => { setAsk(""); setMine(""); }} className="px-3 py-1.5 text-xs text-[#5B6F6B]">Cancel</button>
        </form>
      )}
    </div>
  );
}

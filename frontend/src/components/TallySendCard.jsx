import React, { useCallback, useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Send, RefreshCw, RotateCcw, X, CheckCircle2, AlertTriangle, Clock } from "lucide-react";
import SettingsSection from "./SettingsSection";

const when = (s) => {
  try { return new Date(s).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch { return s; }
};

const STATUS = {
  waiting: { icon: Clock, text: "Waiting for the Tally computer", color: "text-[#6B726C]" },
  sent: { icon: RefreshCw, text: "Being put into Tally…", color: "text-[#6B726C]" },
  done: { icon: CheckCircle2, text: "In Tally", color: "text-[#4A5D4E]" },
  failed: { icon: AlertTriangle, text: "Tally didn't take it", color: "text-[#B04A3A]" },
};

/** Settings: two-way Tally — send new medicines to Tally, and see what was sent (purchase orders come from the board). */
export default function TallySendCard() {
  const [st, setSt] = useState(null);
  const [meds, setMeds] = useState(null);
  const [ticked, setTicked] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get("/tally/jobs").then((r) => setSt(r.data)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!st?.jobs?.some((j) => j.status === "waiting" || j.status === "sent")) return undefined;
    const t = setInterval(load, 20000); // the Tally computer checks every 2 minutes
    return () => clearInterval(t);
  }, [st, load]);
  if (!st) return null;
  const oldScript = st.agent_version != null && Number(st.agent_version || 0) < Number(st.script_version || 0);

  const showMeds = async () => {
    try {
      const { data } = await api.get("/tally/new-medicines");
      setMeds(data.items);
      setTicked(new Set(data.items.map((x) => x.id)));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const send = async () => {
    setBusy(true);
    try {
      await api.post("/tally/send-medicines", { medicine_ids: [...ticked] });
      toast.success("Sent — the Tally computer will add them within a few minutes");
      setMeds(null);
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const retry = async (j) => { await api.post(`/tally/jobs/${j.id}/retry`).catch(() => {}); load(); };
  const cancel = async (j) => { await api.delete(`/tally/jobs/${j.id}`).catch(() => {}); load(); };

  return (
    <SettingsSection id="tally-send" title="Send to Tally" icon={Send}
      keywords="tally send purchase order new medicines stock item two way export"
      desc="Put new medicines and purchase orders into Tally from here — no typing them again in Tally.">
      {oldScript && (
        <p className="mt-3 rounded-xl bg-[#FBF1EE] border border-[#E8C9C1] px-3 py-2 text-xs text-[#2C312E]" data-testid="tally-old-script">
          The Tally computer has an old upload script. Copy the new <b>upload-to-stockbook.ps1</b> into its Stockbook-Tally folder once —
          after that it updates itself.
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-3 text-sm">
        {st.new_medicines == null ? (
          <span className="text-[#6B726C]">After the next Tally sync, medicines that are here but not in Tally will show here.</span>
        ) : (
          <>
            <span className="text-[#2C312E]"><b>{st.new_medicines}</b> medicine{st.new_medicines === 1 ? " is" : "s are"} here but not in Tally.</span>
            {st.new_medicines > 0 && (
              <button type="button" onClick={showMeds} className="pill-btn px-4 py-1.5 border border-[#E5E1DB] bg-white text-xs" data-testid="tally-show-new">Choose & send</button>
            )}
          </>
        )}
      </div>
      {meds && (
        <div className="mt-3 rounded-xl border border-[#E5E1DB] p-3" data-testid="tally-new-list">
          <div className="flex items-center gap-2 mb-2 text-xs text-[#6B726C]">
            <button type="button" className="underline" onClick={() => setTicked(new Set(meds.map((x) => x.id)))}>All</button>
            <button type="button" className="underline" onClick={() => setTicked(new Set())}>None</button>
            <span className="ml-auto">{ticked.size} chosen</span>
          </div>
          <ul className="max-h-64 overflow-y-auto divide-y divide-[#F2EFEB] text-sm">
            {meds.map((m) => (
              <li key={m.id}>
                <label className="flex items-center gap-2 py-1.5 cursor-pointer">
                  <input type="checkbox" className="h-4 w-4 accent-[#4A5D4E]" checked={ticked.has(m.id)}
                    onChange={() => setTicked((t) => { const n = new Set(t); n.has(m.id) ? n.delete(m.id) : n.add(m.id); return n; })} />
                  <span className="text-[#2C312E]">{m.name}</span>
                  {m.company && <span className="text-xs text-[#6B726C]">{m.company}</span>}
                </label>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex gap-2 justify-end">
            <button type="button" onClick={() => setMeds(null)} className="pill-btn px-4 py-2 border border-[#E5E1DB] text-sm">Cancel</button>
            <button type="button" onClick={send} disabled={busy || !ticked.size} data-testid="tally-send-new"
              className="pill-btn inline-flex items-center gap-2 px-5 py-2 bg-[#4A5D4E] text-white text-sm disabled:opacity-50">
              <Send size={14} /> Send {ticked.size} to Tally
            </button>
          </div>
        </div>
      )}
      <p className="mt-3 text-xs text-[#6B726C]">
        Purchase orders: on <b>Today's Board</b>, use <b>Send to Tally</b> on a supplier's list. Tally must be open on the shop computer;
        if it isn't, it is sent as soon as it is.
      </p>
      {st.jobs.length > 0 && (
        <ul className="mt-3 divide-y divide-[#E5E1DB] text-sm" data-testid="tally-jobs">
          {st.jobs.map((j) => {
            const s = STATUS[j.status] || STATUS.waiting;
            const Icon = s.icon;
            return (
              <li key={j.id} className="py-2 flex items-start gap-2">
                <Icon size={15} className={`mt-0.5 shrink-0 ${s.color}`} />
                <div className="min-w-0">
                  <div className="text-[#2C312E]">{j.title}</div>
                  <div className={`text-xs ${s.color}`}>{j.result || s.text} · {when(j.created_at)}</div>
                </div>
                <div className="ml-auto flex gap-1 shrink-0">
                  {j.status === "failed" && <button type="button" onClick={() => retry(j)} title="Try again" className="p-1.5 rounded-full hover:bg-[#F2EFEB]"><RotateCcw size={14} /></button>}
                  {j.status !== "sent" && j.status !== "done" && <button type="button" onClick={() => cancel(j)} title="Cancel" className="p-1.5 rounded-full hover:bg-[#F2EFEB]"><X size={14} /></button>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </SettingsSection>
  );
}

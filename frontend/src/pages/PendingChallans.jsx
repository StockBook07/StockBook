import React, { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, ArrowLeft, Check, Plus, ReceiptText, Trash2 } from "lucide-react";
import { toast } from "sonner";
import AppShell from "../components/AppShell";
import AddChallans from "../components/AddChallans";
import ChallanDialog from "../components/ChallanDialog";
import { whenAdded } from "../components/ChallanBanner";
import { askConfirm } from "../components/ConfirmDialog";
import { api } from "../lib/api";
import { needsCheck, openChallan, readAgain, removeChallan, useChallans } from "../lib/challan/pending";

/** Challan photos on this phone that are being read or wait to be checked and saved. */
export default function PendingChallans() {
  const { list, now, loaded } = useChallans();
  const [suppliers, setSuppliers] = useState(null);
  const [adding, setAdding] = useState(false);
  const [open, setOpen] = useState(null); // { id, work }
  const loadSuppliers = useCallback(() => api.get("/suppliers").then(({ data }) => setSuppliers(data)).catch(() => setSuppliers((s) => s || [])), []);
  useEffect(() => { loadSuppliers(); }, [loadSuppliers]);

  const check = async (id) => {
    const work = await openChallan(id).catch(() => null);
    if (!work) { toast.error("This challan couldn't be opened. It may have been saved or removed."); return; }
    setOpen({ id, work });
  };
  const others = (id) => list.filter((c) => c.id !== id && c.status === "ready" && c.count > 0);
  const saved = async () => {
    const next = others(open.id)[0];
    setOpen(null);
    await loadSuppliers(); // a new supplier may have been added with this challan
    if (next) check(next.id);
  };
  const remove = async (c) => {
    if (await askConfirm("The photo and everything read from it will be removed from this phone. Nothing from it was saved.", { title: "Remove this challan?", yes: "Remove", no: "Keep" })) removeChallan(c.id);
  };

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-3xl">
        <Link to="/admin/medicines" className="inline-flex items-center gap-1.5 text-sm text-[#0F766E]"><ArrowLeft size={15} /> Medicine database</Link>
        <h1 className="font-serif text-3xl md:text-5xl mt-2 text-[#1A2E2C]">Pending challans</h1>
        <p className="mt-2 text-sm text-[#5B6F6B]">Check each list, then save. They stay on this phone until you do.</p>
        {loaded && !list.length && <p className="mt-6 rounded-2xl border border-[#D9E6E3] bg-white p-6 text-center text-[#5B6F6B]" data-testid="challans-empty">No challans are waiting.</p>}
        <ul className="mt-5 space-y-3">
          {list.map((c, i) => {
            const reading = now?.id === c.id;
            const unread = c.status === "failed" || (c.status === "ready" && !c.count);
            return (
              <li key={c.id} data-testid="pending-challan" className="flex items-center gap-3 rounded-2xl border border-[#D9E6E3] bg-white p-3">
                {c.thumb ? <img src={c.thumb} alt="" className="w-12 h-16 object-cover object-top rounded-lg border border-[#D9E6E3] shrink-0" />
                  : <span className="w-12 h-16 grid place-items-center rounded-lg bg-[#EAF3F1] text-[#0F766E] shrink-0"><ReceiptText size={20} /></span>}
                <div className="flex-1 min-w-0 text-xs text-[#5B6F6B]">
                  <b className="block text-sm text-[#1A2E2C] break-words">{c.supplier || `Photo ${i + 1}`}</b>
                  <span className="block">{c.count ? `${c.count} medicine${c.count === 1 ? "" : "s"}, ` : ""}{whenAdded(c.at)}</span>
                  {c.status === "waiting" && !reading && <span>{now ? "Waiting for its turn" : navigator.onLine === false ? "Waiting for the internet" : "Waiting to be read"}</span>}
                  {reading && (
                    <span className="block mt-1" aria-live="polite">{now.step === "ready" ? "Getting the photo reader ready…" : "Reading…"}
                      <span className="mt-1 block h-1.5 rounded-full bg-[#EAF3F1] overflow-hidden"><span className="block h-full bg-[#0F766E] transition-[width]" style={{ width: `${Math.round(now.part * 100)}%` }} /></span>
                    </span>
                  )}
                  {unread && <span className="block text-[#B04A3A]">{c.started ? "You stopped in between" : "Couldn't be read. Type it beside the photo"}</span>}
                  {c.status === "failed" && !c.started && <button type="button" onClick={() => readAgain(c.id)} className="mt-1 underline text-[#0F766E] py-1">Read again</button>}
                  {c.status === "ready" && !unread && (c.started ? <span className="text-[#115E59]">You stopped in between</span>
                    : c.doubts ? <span className="inline-flex items-center gap-1 text-[#7A5A10]"><AlertTriangle size={12} /> {c.doubts} line{c.doubts === 1 ? "" : "s"} to look at</span>
                      : <span className="inline-flex items-center gap-1 text-[#115E59]"><Check size={12} /> Ready to check</span>)}
                </div>
                {needsCheck(c) && <button type="button" onClick={() => check(c.id)} disabled={!suppliers} className={`pill-btn px-4 py-2 text-sm disabled:opacity-50 ${unread ? "border border-[#D9E6E3] bg-white" : "bg-[#0F766E] text-white hover:bg-[#115E59]"}`}>{c.started ? "Continue" : unread ? "Open" : "Check"}</button>}
                <button type="button" onClick={() => remove(c)} aria-label={`Remove ${c.supplier || `photo ${i + 1}`}`} className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#F7E9E4] hover:text-[#B04A3A] shrink-0"><Trash2 size={16} /></button>
              </li>
            );
          })}
        </ul>
        <button type="button" onClick={() => setAdding(true)} data-testid="challan-more" className="mt-5 pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#0F766E] bg-white text-sm text-[#0F766E] hover:bg-[#EAF3F1]"><Plus size={16} /> Add more photos</button>
      </div>
      {adding && <AddChallans onClose={() => setAdding(false)} />}
      {open && <ChallanDialog key={open.id} id={open.id} work={open.work} more={others(open.id).length} suppliers={suppliers} onClose={() => setOpen(null)} onSaved={saved} />}
    </AppShell>
  );
}

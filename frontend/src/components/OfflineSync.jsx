import React, { useEffect, useState, useCallback } from "react";
import { toast } from "sonner";
import { CloudOff, AlertTriangle, X, RotateCcw, Trash2, Users, Download } from "lucide-react";
import {
  flush, setQueueOwner, mineWaiting, othersWaiting, unknownOwner, failed, retryFailed, removeFailed,
  reviewUnknown, adoptUnknown, discardUnknown, exportUnknown,
} from "../lib/offlineQueue";
import { isShowingSaved } from "../lib/savedCopy";
import { useKeyboardOpen } from "../lib/keyboard";
import { useAuth } from "../context/AuthContext";

const describe = (e) => {
  if (e.body) return `${e.body.medicine_name || "Note"}${e.body.qty ? ` × ${e.body.qty}` : ""}`;
  const a = e.action || {};
  if (a.method === "delete") return "Delete an entry";
  if (/\/urgent$/.test(a.url)) return a.data?.urgent ? "Mark as urgent" : "Unmark urgent";
  if (/\/order$/.test(a.url) || /order-bulk$/.test(a.url)) return "Mark as ordered";
  return "A change to an entry";
};
const when = (iso) => { try { return new Date(iso).toLocaleString(); } catch { return ""; } };

/** Whole app: sends entries saved on this phone while offline as soon as the internet is back, shows a
 *  small note while there is no internet, and shows entries the server refused (never dropped silently).
 *  Only the person who made an entry sees it or can send it; another login only sees how many wait. */
export default function OfflineSync() {
  const { user } = useAuth();
  const [offline, setOffline] = useState(() => navigator.onLine === false || isShowingSaved());
  const [counts, setCounts] = useState({ mine: 0, others: 0, unknown: 0, failed: 0 });
  const [open, setOpen] = useState(false);
  const [, setTick] = useState(0);
  const typing = useKeyboardOpen();

  const count = useCallback(() => {
    setCounts({ mine: mineWaiting(), others: othersWaiting(), unknown: unknownOwner(), failed: failed().length });
    setTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const update = () => setOffline(navigator.onLine === false || isShowingSaved());
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    window.addEventListener("stockbook-saved-copy", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
      window.removeEventListener("stockbook-saved-copy", update);
    };
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    setQueueOwner(user); // before the first send: only this person's entries go
    const tryFlush = async () => {
      if (!mineWaiting()) { count(); return; }
      const before = failed().length;
      const sent = await flush();
      count();
      if (sent) {
        toast.success(`Internet is back: ${sent} change${sent === 1 ? "" : "s"} saved on this phone ${sent === 1 ? "was" : "were"} sent`);
        window.dispatchEvent(new Event("stockbook-changed"));
        window.dispatchEvent(new Event("stockbook-queue-sent"));
      }
      const refused = failed().length - before;
      if (refused > 0) toast.error(`${refused} saved ${refused === 1 ? "entry was" : "entries were"} refused by the server. Open "Couldn't send" to see why.`, { duration: 10000 });
    };
    tryFlush();
    const t = setInterval(tryFlush, 15000);
    window.addEventListener("online", tryFlush);
    window.addEventListener("stockbook-saved-copy", tryFlush);
    window.addEventListener("stockbook-queue", count);
    return () => {
      clearInterval(t);
      window.removeEventListener("online", tryFlush);
      window.removeEventListener("stockbook-saved-copy", tryFlush);
      window.removeEventListener("stockbook-queue", count);
    };
  }, [user, count]);

  if (!user) return null;
  const isAdmin = user.role === "admin";
  const problems = counts.failed + (isAdmin ? counts.unknown : 0);
  const showNote = !typing && (offline || counts.mine > 0);
  const old = isAdmin ? reviewUnknown() : [];
  const mineFailed = failed();

  return (
    <>
      {(showNote || problems > 0 || counts.others > 0 || counts.unknown > 0) && !typing && (
        <div className="fixed bottom-20 md:bottom-4 left-1/2 -translate-x-1/2 z-[60] flex flex-col items-center gap-1.5 print:hidden">
          {showNote && (
            <div className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#1A2E2C] text-white text-xs shadow-lg whitespace-nowrap" data-testid="offline-note">
              <CloudOff size={14} />
              {offline ? "Offline · showing the last saved copy" : "Sending notes…"}
              {counts.mine > 0 && <span className="px-2 py-0.5 rounded-full bg-white/15">{counts.mine} waiting</span>}
            </div>
          )}
          {(problems > 0 || counts.others > 0 || (!isAdmin && counts.unknown > 0)) && (
            <button type="button" onClick={() => setOpen(true)} data-testid="offline-problems"
              className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#FBF3E8] border border-[#E8C9A0] text-[#7A4B12] text-xs shadow-lg whitespace-nowrap">
              <AlertTriangle size={14} />
              {problems > 0 ? `${problems} couldn't be sent` : `${counts.others + counts.unknown} from another login on this phone`}
            </button>
          )}
        </div>
      )}
      {open && (
        <div className="fixed inset-0 z-[70] bg-black/40 flex items-end sm:items-center justify-center p-3" onClick={() => setOpen(false)}>
          <div className="w-full max-w-md max-h-[80vh] overflow-auto rounded-2xl bg-white p-4 shadow-xl text-sm text-[#1A2E2C]" onClick={(e) => e.stopPropagation()} data-testid="offline-panel">
            <div className="flex items-center justify-between">
              <h2 className="font-semibold text-base">Saved on this phone, not sent</h2>
              <button type="button" onClick={() => setOpen(false)} aria-label="Close" className="p-1"><X size={18} /></button>
            </div>

            {mineFailed.length > 0 && (
              <section className="mt-3">
                <h3 className="font-medium">Couldn't send ({mineFailed.length})</h3>
                <p className="text-xs text-[#5B6F6B]">The server refused these. Fix the reason (for example add the section back), then try again — or remove the entry.</p>
                <ul className="mt-2 space-y-2">
                  {mineFailed.map((f) => (
                    <li key={f.key} className="rounded-xl border border-[#E8C9A0] bg-[#FBF3E8] p-2.5" data-testid="failed-entry">
                      <div className="font-medium">{describe(f)}</div>
                      <div className="text-xs text-[#7A4B12]">{f.reason}</div>
                      <div className="text-[11px] text-[#5B6F6B]">Saved {when(f.saved_at)}</div>
                      <div className="mt-1.5 flex gap-2">
                        <button type="button" data-testid="failed-retry" className="pill-btn inline-flex items-center gap-1 px-3 py-1 bg-[#0F766E] text-white text-xs"
                          onClick={() => { retryFailed(f.key); count(); flush().then(count); }}><RotateCcw size={12} /> Try again</button>
                        <button type="button" data-testid="failed-remove" className="pill-btn inline-flex items-center gap-1 px-3 py-1 border border-[#D9E6E3] text-xs"
                          onClick={() => { if (window.confirm(`Remove "${describe(f)}" from this phone? It was never saved on the server.`)) { removeFailed(f.key); count(); } }}><Trash2 size={12} /> Remove</button>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {old.length > 0 && (
              <section className="mt-4">
                <h3 className="font-medium">From an older app version ({old.length})</h3>
                <p className="text-xs text-[#5B6F6B]">Saved on this phone by an older Stockbook version, which did not record who made them or for which shop. They were NOT sent and nothing is sent by itself. Save them to a file first; add one to your shop only if you are sure it is your shop's (it will be saved under your name).</p>
                <button type="button" data-testid="unknown-export" className="mt-2 pill-btn inline-flex items-center gap-1 px-3 py-1 border border-[#D9E6E3] text-xs"
                  onClick={() => {
                    const text = exportUnknown();
                    if (!text) return;
                    const a = document.createElement("a");
                    a.href = URL.createObjectURL(new Blob([text], { type: "application/json" }));
                    a.download = `stockbook-older-offline-entries-${new Date().toISOString().slice(0, 10)}.json`;
                    document.body.appendChild(a); a.click(); a.remove();
                  }}><Download size={12} /> Save all to a file</button>
                <ul className="mt-2 space-y-2">
                  {old.map((e) => (
                    <li key={e.key} className="rounded-xl border border-[#D9E6E3] p-2.5" data-testid="unknown-entry">
                      <div className="font-medium">{describe(e)}</div>
                      <div className="text-[11px] text-[#5B6F6B]">Saved {when(e.saved_at)}</div>
                      <div className="mt-1.5 flex gap-2">
                        <button type="button" className="pill-btn px-3 py-1 bg-[#0F766E] text-white text-xs" data-testid="unknown-adopt"
                          onClick={() => { if (window.confirm(`Nobody knows which login or shop saved "${describe(e)}".\n\nAdd it to ${user.shop?.name || "your shop"} under YOUR name? Only do this if you are sure it belongs to your shop.`)) { adoptUnknown(e.key); count(); flush().then(count); } }}>Add to my shop</button>
                        <button type="button" className="pill-btn px-3 py-1 border border-[#D9E6E3] text-xs" data-testid="unknown-discard"
                          onClick={() => { if (window.confirm(`Delete "${describe(e)}" from this phone for good? It was never saved on the server. (Tip: "Save all to a file" first.)`)) { discardUnknown(e.key); count(); } }}>Delete</button>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            )}

            {(counts.others > 0 || (!isAdmin && counts.unknown > 0)) && (
              <section className="mt-4 rounded-xl bg-[#F5FAF9] p-2.5 text-xs text-[#5B6F6B] flex gap-2">
                <Users size={16} className="shrink-0 mt-0.5" />
                <span>
                  {counts.others > 0 && <>{counts.others} {counts.others === 1 ? "entry" : "entries"} made under another login wait on this phone. They are sent only when that person logs in here again.{" "}</>}
                  {!isAdmin && counts.unknown > 0 && <>{counts.unknown} older {counts.unknown === 1 ? "entry needs" : "entries need"} your shop admin to log in on this phone and check {counts.unknown === 1 ? "it" : "them"}.</>}
                </span>
              </section>
            )}
          </div>
        </div>
      )}
    </>
  );
}

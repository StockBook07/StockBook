import React, { useEffect, useRef, useState, useCallback } from "react";
import { toast } from "sonner";
import { CloudOff, AlertTriangle, X, RotateCcw, Trash2, Users, Download, Clock, Check, Camera, ChevronUp, RefreshCw } from "lucide-react";
import {
  flush, setQueueOwner, mineWaiting, othersWaiting, unknownOwner, failed, retryFailed, removeFailed,
  myWaiting, recentlySent, PHONE_FULL,
  reviewUnknown, adoptUnknown, discardUnknown, exportUnknown,
} from "../lib/offlineQueue";
import { isShowingSaved } from "../lib/savedCopy";
import { useKeyboardOpen } from "../lib/keyboard";
import { setOfflineNow, OPEN_WAITING } from "../lib/offlineNote";
import { useAuth } from "../context/AuthContext";

const describe = (e) => {
  if (e.body) {
    const name = e.body.medicine_name || "Note";
    if (e.log_id) return `Photo of ${name}`;
    return `${name}${e.body.quantity ? ` · left ${e.body.quantity}` : ""}${e.photo || e.photo_kept ? " · with photo" : ""}`;
  }
  const a = e.action || {};
  const name = e.about || a.data?.medicine_name;
  const what = (text) => (name ? `${name} · ${text.toLowerCase()}` : text);
  if (a.method === "delete") return what("Delete");
  if (/\/urgent$/.test(a.url)) return what(a.data?.urgent ? "Mark as urgent" : "Unmark urgent");
  if (/order-bulk$/.test(a.url)) return `${a.data?.ordered ? "Mark as ordered" : "Unmark as ordered"} (${a.data?.log_ids?.length || 0} items)`;
  if (/\/order$/.test(a.url)) return what(a.data?.supplier_id ? "Mark as ordered" : "Unmark as ordered");
  return what("Change");
};
const when = (iso) => { try { return new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }); } catch { return ""; } };

const NOTE_MS = 5000; // the note at the bottom, then only the sign in the top bar (OfflineSign) stays
const QUIET_MS = 60000; // slow internet goes on and off: don't bring the note back every time

/** Whole app: sends entries saved on this phone while offline as soon as the internet is back, shows a
 *  note for a few seconds when the internet goes or an entry has to wait, and shows entries the server refused (never dropped silently).
 *  Only the person who made an entry sees it or can send it; another login only sees how many wait. */
export default function OfflineSync() {
  const { user } = useAuth();
  const [offline, setOffline] = useState(() => navigator.onLine === false || isShowingSaved());
  const [counts, setCounts] = useState({ mine: 0, unsafe: 0, others: 0, unknown: 0, failed: 0 });
  const [open, setOpen] = useState(false);
  const [, setTick] = useState(0);
  const typing = useKeyboardOpen();

  const [sending, setSending] = useState(false);
  const sendNow = async () => { setSending(true); try { await flush(); } finally { setSending(false); count(); } };

  const count = useCallback(() => {
    setCounts({ mine: mineWaiting(), unsafe: myWaiting().filter((e) => !e.safe).length, others: othersWaiting(), unknown: unknownOwner(), failed: failed().length });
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

  // The note covers the page: it shows for a few seconds, when the internet goes or one more entry has to wait.
  const [noted, setNoted] = useState(0); // goes up each time it is shown; 0 = hidden
  const last = useRef({ offline: false, mine: 0, at: -Infinity });
  const signedIn = !!user;
  useEffect(() => {
    if (!signedIn) return;
    const before = last.current;
    const wentOff = offline && !before.offline && Date.now() - before.at > QUIET_MS;
    const show = wentOff || counts.mine > before.mine;
    last.current = { offline, mine: counts.mine, at: show ? Date.now() : before.at };
    if (show) setNoted((n) => n + 1);
  }, [signedIn, offline, counts.mine]);
  useEffect(() => {
    if (!noted) return undefined;
    const t = setTimeout(() => setNoted(0), NOTE_MS);
    return () => clearTimeout(t);
  }, [noted]);

  useEffect(() => { setOfflineNow(signedIn && offline, signedIn ? counts.mine : 0); }, [signedIn, offline, counts.mine]);
  useEffect(() => {
    const show = () => { count(); setOpen(true); };
    window.addEventListener(OPEN_WAITING, show);
    return () => window.removeEventListener(OPEN_WAITING, show);
  }, [count]);

  useEffect(() => {
    if (!user) return undefined;
    setQueueOwner(user); // before the first send: only this person's entries go
    const tryFlush = async () => {
      const before = failed().length;
      const sent = await flush();
      if (mineWaiting()) window.dispatchEvent(new Event("stockbook-queue")); // the screens show what waits, also what was put back
      count();
      if (sent) {
        toast.success(`Internet is back: ${sent} change${sent === 1 ? "" : "s"} saved on this phone ${sent === 1 ? "was" : "were"} sent`);
        window.dispatchEvent(new Event("stockbook-changed"));
        window.dispatchEvent(new Event("stockbook-queue-sent"));
      }
      const refused = failed().length - before;
      if (refused > 0) toast.error(`${refused} saved ${refused === 1 ? "entry was" : "entries were"} not accepted. Open "couldn't be sent" to see why.`, { duration: 10000 });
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
  const showNote = noted > 0 && (offline || counts.mine > 0);
  const old = isAdmin ? reviewUnknown() : [];
  const allFailed = failed();
  const mineFailed = allFailed.filter((f) => !f.conflict);
  const conflicts = allFailed.filter((f) => f.conflict);
  const waiting = open ? myWaiting() : [];
  const sentLately = open ? recentlySent() : [];
  const again = (f) => { if (!retryFailed(f.key)) toast.error(PHONE_FULL, { duration: 12000 }); count(); flush().then(count); };
  const drop = (f) => { if (window.confirm(`Remove "${describe(f)}" from this phone? It was never saved on the server.`)) { removeFailed(f.key); count(); } };
  const refusedItem = (f) => (
    <li key={f.key} className="rounded-xl border border-[#E8C9A0] bg-[#FBF3E8] p-2.5" data-testid={f.conflict ? "conflict-entry" : "failed-entry"}>
      <div className="font-medium">{describe(f)}</div>
      <div className="text-xs text-[#7A4B12]">{f.reason}</div>
      <div className="text-[11px] text-[#5B6F6B]">Noted {when(f.saved_at)}</div>
      <div className="mt-1.5 flex gap-2">
        <button type="button" data-testid="failed-retry" className="pill-btn inline-flex items-center gap-1 px-3 py-1 bg-[#0F766E] text-white text-xs"
          onClick={() => again(f)}><RotateCcw size={12} /> Try again</button>
        <button type="button" data-testid="failed-remove" className="pill-btn inline-flex items-center gap-1 px-3 py-1 border border-[#D9E6E3] text-xs"
          onClick={() => drop(f)}><Trash2 size={12} /> Remove</button>
      </div>
    </li>
  );

  return (
    <>
      {(showNote || counts.unsafe > 0 || problems > 0 || counts.others > 0 || counts.unknown > 0) && !typing && (
        <div className="fixed bottom-[calc(5.75rem+env(safe-area-inset-bottom))] md:bottom-4 left-1/2 -translate-x-1/2 z-[60] flex flex-col items-center gap-1.5 print:hidden">
          {showNote && (
            <button type="button" onClick={() => setOpen(true)} title="See what is waiting on this phone"
              className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#1A2E2C] text-white text-xs shadow-lg whitespace-nowrap" data-testid="offline-note">
              <CloudOff size={14} />
              {offline ? "Offline · showing the last saved copy" : "Sending notes…"}
              {counts.mine > 0 && <span className="px-2 py-0.5 rounded-full bg-white/15">{counts.mine} waiting</span>}
              <ChevronUp size={13} className="opacity-70" />
            </button>
          )}
          {counts.unsafe > 0 && (
            <button type="button" onClick={() => setOpen(true)} data-testid="offline-unsafe"
              className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#FBF3E8] border border-[#E8C9A0] text-[#7A4B12] text-xs shadow-lg whitespace-nowrap">
              <AlertTriangle size={14} />
              {counts.unsafe} not safely stored · keep the app open
            </button>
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
              <h2 className="font-semibold text-base">Entries on this phone</h2>
              <button type="button" onClick={() => setOpen(false)} aria-label="Close" className="p-1"><X size={18} /></button>
            </div>

            <section className="mt-3">
              <div className="flex items-center justify-between gap-2">
                <h3 className="font-medium">Waiting to be sent ({waiting.length})</h3>
                {waiting.length > 0 && (
                  <button type="button" onClick={sendNow} disabled={sending} data-testid="send-now"
                    className="pill-btn inline-flex items-center gap-1 px-3 py-1 border border-[#D9E6E3] text-xs disabled:opacity-50">
                    <RefreshCw size={12} className={sending ? "animate-spin" : ""} /> {sending ? "Sending…" : "Send now"}
                  </button>
                )}
              </div>
              {waiting.length === 0
                ? <p className="text-xs text-[#5B6F6B]">Nothing is waiting.{allFailed.length === 0 && " Everything you noted has reached the shop's list."}</p>
                : <p className="text-xs text-[#5B6F6B]" data-testid="waiting-safety">{waiting.every((w) => w.safe)
                  ? "Safe on this phone. They go by themselves when the internet is back. Don't clear the app's data until then."
                  : "They go by themselves when the internet is back. Some are not safely stored yet: keep Stockbook open until they are sent."}</p>}
              <ul className="mt-2 space-y-1.5">
                {waiting.map((w) => (
                  <li key={w.key} className="rounded-xl border border-dashed border-[#B7CBC7] bg-[#F5FAF9] px-2.5 py-2" data-testid="waiting-entry">
                    <div className="font-medium break-words">{describe(w)}</div>
                    <div className="text-[11px] text-[#5B6F6B]"><Clock size={11} className="inline mr-1 -mt-0.5" />Noted {when(w.saved_at)}</div>
                    {!w.safe && <div className="text-xs text-[#B04A3A]" data-testid="not-safe"><AlertTriangle size={12} className="inline mr-1 -mt-0.5" />Not safely stored yet. Closing the app now could lose it.</div>}
                    {w.photo_lost && <div className="text-xs text-[#B04A3A]"><Camera size={12} className="inline mr-1 -mt-0.5" />The photo was not saved: the phone was full. Take it again.</div>}
                  </li>
                ))}
              </ul>
            </section>

            {conflicts.length > 0 && (
              <section className="mt-4">
                <h3 className="font-medium">Conflict ({conflicts.length})</h3>
                <p className="text-xs text-[#5B6F6B]">Someone else changed or deleted the entry before yours arrived. Nothing was overwritten.</p>
                <ul className="mt-2 space-y-2">{conflicts.map(refusedItem)}</ul>
              </section>
            )}

            {mineFailed.length > 0 && (
              <section className="mt-4">
                <h3 className="font-medium">Couldn't send ({mineFailed.length})</h3>
                <p className="text-xs text-[#5B6F6B]">The server refused these. Fix the reason (for example add the section back), then try again, or remove the entry.</p>
                <ul className="mt-2 space-y-2">{mineFailed.map(refusedItem)}</ul>
              </section>
            )}

            {sentLately.length > 0 && (
              <section className="mt-4">
                <h3 className="font-medium">Sent lately</h3>
                <ul className="mt-1 divide-y divide-[#EAF3F1]">
                  {sentLately.map((e) => (
                    <li key={`${e.key}-${e.sent_at}`} className="py-1.5 flex gap-2" data-testid="sent-entry">
                      <Check size={14} className="shrink-0 mt-0.5 text-[#0F766E]" />
                      <div className="min-w-0">
                        <div className="break-words">{describe({ ...e, log_id: null })}</div>
                        <div className="text-[11px] text-[#5B6F6B]">Noted {when(e.saved_at)} · sent {when(e.sent_at)}{e.note ? ` · ${e.note}` : ""}</div>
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
                          onClick={() => { if (window.confirm(`Nobody knows which login or shop saved "${describe(e)}".\n\nAdd it to ${user.shop?.name || "your shop"} under YOUR name? Only do this if you are sure it belongs to your shop.`)) { if (!adoptUnknown(e.key)) toast.error(PHONE_FULL, { duration: 12000 }); count(); flush().then(count); } }}>Add to my shop</button>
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

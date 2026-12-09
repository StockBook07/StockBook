import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { CloudOff } from "lucide-react";
import { flush, pending } from "../lib/offlineQueue";
import { isShowingSaved } from "../lib/savedCopy";
import { useKeyboardOpen } from "../lib/keyboard";
import { useAuth } from "../context/AuthContext";

/** Whole app: sends notes saved on this phone while offline as soon as the internet is back,
 *  and shows a small note while there is no internet (lists shown are the last saved copy). */
export default function OfflineSync() {
  const { user } = useAuth();
  const [offline, setOffline] = useState(() => navigator.onLine === false || isShowingSaved());
  const [waiting, setWaiting] = useState(() => pending().length);
  const typing = useKeyboardOpen();

  useEffect(() => {
    const update = () => setOffline(navigator.onLine === false || isShowingSaved());
    const onSaved = () => update();
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    window.addEventListener("stockbook-saved-copy", onSaved);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
      window.removeEventListener("stockbook-saved-copy", onSaved);
    };
  }, []);

  useEffect(() => {
    if (!user) return undefined;
    const count = () => setWaiting(pending().length);
    const tryFlush = async () => {
      if (!pending().length) return;
      const sent = await flush();
      count();
      if (sent) {
        toast.success(`Internet is back: ${sent} change${sent === 1 ? "" : "s"} saved on this phone ${sent === 1 ? "was" : "were"} sent`);
        window.dispatchEvent(new Event("stockbook-changed"));
        window.dispatchEvent(new Event("stockbook-queue-sent"));
      }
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
  }, [user]);

  if (!user || typing || (!offline && !waiting)) return null;
  return (
    <div className="fixed bottom-20 md:bottom-4 left-1/2 -translate-x-1/2 z-[60] pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#1A2E2C] text-white text-xs shadow-lg whitespace-nowrap print:hidden" data-testid="offline-note">
      <CloudOff size={14} />
      {offline ? "Offline · showing the last saved copy" : "Sending notes…"}
      {waiting > 0 && <span className="px-2 py-0.5 rounded-full bg-white/15">{waiting} waiting</span>}
    </div>
  );
}

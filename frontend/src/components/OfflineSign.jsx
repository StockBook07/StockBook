import React from "react";
import { CloudOff, CloudUpload } from "lucide-react";
import { useOfflineNow, openWaiting } from "../lib/offlineNote";

/** Top bar: a small sign for as long as the phone is offline or entries wait on it. It covers nothing, so it can
 *  stay after the note at the bottom has gone. A tap opens the list of what waits. */
export default function OfflineSign() {
  const { offline, waiting } = useOfflineNow();
  if (!offline && !waiting) return null;
  const label = `${offline ? "Offline" : "Sending notes"}${waiting ? `, ${waiting} waiting` : ""}`;
  return (
    <button type="button" onClick={openWaiting} data-testid="offline-sign" aria-label={label} title={label}
      className="pill-btn inline-flex items-center gap-1.5 px-3 py-2 border border-[#E8C9A0] bg-[#FBF3E8] text-[#7A4B12] text-sm font-medium">
      {offline ? <CloudOff size={16} /> : <CloudUpload size={16} />}
      {waiting > 0 && <span>{waiting}</span>}
    </button>
  );
}

import React from "react";
import { Clock } from "lucide-react";

const LATE_MS = 5 * 60 * 1000; // a slow connection isn't worth mentioning
const when = (iso) => new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** On an entry written without internet: when it was written and when it reached the shop's list. Nothing on others. */
export default function LateNote({ log }) {
  if (!log?.noted_at || !log.created_at) return null;
  const late = new Date(log.created_at) - new Date(log.noted_at) > LATE_MS;
  const clock = log.time_check === "corrected" ? "The phone's clock was wrong; the time was corrected"
    : log.time_check !== "uncertain" ? ""
      : log.noted_at === log.created_at ? "The phone's time could not be used; this is when it arrived"
        : late ? "time not certain, the phone's clock could not be checked" : "";
  if (!late && !clock) return null;
  return (
    <div className="mt-0.5 text-[0.6875rem] text-[#8A6D3B] whitespace-normal" data-testid={`late-${log.id}`}>
      <Clock size={11} className="inline mr-1 -mt-0.5" />
      {late && <>Noted {when(log.noted_at)}, no internet · arrived {when(log.created_at)}</>}
      {late && clock && " · "}{clock}
    </div>
  );
}

import React from "react";
import { Link } from "react-router-dom";
import { Bell } from "lucide-react";
import { needsCheck, useChallans } from "../lib/challan/pending";

export const whenAdded = (at) => {
  const d = new Date(at), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(at).setHours(0, 0, 0, 0)) / 86400000);
  const time = d.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true });
  return `${days === 0 ? "today" : days === 1 ? "yesterday" : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" })}, ${time}`;
};

/** On the Board and the Medicine Database, as long as challans wait to be checked. */
export default function ChallanBanner() {
  const ready = useChallans().list.filter(needsCheck);
  if (!ready.length) return null;
  return (
    <div className="px-3 sm:px-4 md:px-10 pt-4 print:hidden" data-testid="challan-banner">
      <div className="max-w-6xl flex items-center gap-3 rounded-2xl border border-[#E3BE62] bg-[#FFF8E6] px-4 py-3 text-[#7A5A10]">
        <Bell size={20} className="shrink-0" />
        <p className="flex-1 min-w-0"><b className="block text-sm">{ready.length === 1 ? "1 challan is" : `${ready.length} challans are`} pending</b><span className="text-xs">Since {whenAdded(ready[0].at)}</span></p>
        <Link to="/admin/challans" className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] whitespace-nowrap">Check now</Link>
      </div>
    </div>
  );
}

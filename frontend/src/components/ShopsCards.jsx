import React from "react";
import { Link } from "react-router-dom";
import { Store, ChevronRight, Clock } from "lucide-react";

/** Settings (server owner): the way to the list of all shops on this server. */
export function OwnerShopsLink() {
  return (
    <Link to="/admin/shops" data-testid="owner-shops-link"
      className="mb-3 flex items-center gap-3 rounded-2xl border border-[#D9E6E3] bg-white p-4 hover:bg-[#F5FAF9]">
      <span className="grid place-items-center w-10 h-10 rounded-xl bg-[#E6F4F1] text-[#0F766E] shrink-0"><Store size={20} /></span>
      <span className="min-w-0 flex-1">
        <span className="block font-semibold text-[#1A2E2C]">All shops</span>
        <span className="block text-sm text-[#5B6F6B]">Shops using Stockbook on your server: free trials, plans, pause.</span>
      </span>
      <ChevronRight size={18} className="text-[#5B6F6B]" />
    </Link>
  );
}

/** Settings (any other shop): its free trial / plan. */
export function ShopPlanCard({ shop }) {
  if (!shop || shop.owner || shop.days_left == null) return null;
  const left = shop.days_left;
  const trial = shop.status === "trial";
  const soon = left <= 5;
  return (
    <div data-testid="shop-plan-card"
      className={`mb-3 flex items-center gap-3 rounded-2xl border p-4 ${soon ? "border-[#E8C9A0] bg-[#FBF3E8]" : "border-[#D9E6E3] bg-white"}`}>
      <span className="grid place-items-center w-10 h-10 rounded-xl bg-[#E6F4F1] text-[#0F766E] shrink-0"><Clock size={20} /></span>
      <span className="min-w-0">
        <span className="block font-semibold text-[#1A2E2C]">
          {trial ? "Free trial" : "Your plan"}: {left <= 0 ? "ends today" : `${left} day${left === 1 ? "" : "s"} left`}
        </span>
        <span className="block text-sm text-[#5B6F6B]">
          {trial ? "To keep using Stockbook after the trial, contact Stockbook." : "Contact Stockbook to renew before it ends."}
        </span>
      </span>
    </div>
  );
}

import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Store, ChevronRight, Clock, Crown } from "lucide-react";
import PasswordInput from "./PasswordInput";
import { api, formatApiError } from "../lib/api";
import { MASTER_TOKEN } from "../lib/master";
import { clearSavedCopies } from "../lib/savedCopy";

/** Settings (server owner, once): make the separate Stockbook Master login. After that the server's
 *  settings and all shops are only in Master, and this shop is a normal shop. */
export function MasterSetupCard() {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ username: "", name: "", password: "", again: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === "string" ? v : v.target.value }));
  const box = "w-full px-3 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
  const submit = async (e) => {
    e.preventDefault();
    if (f.password !== f.again) { toast.error("The two passwords are not the same"); return; }
    if (!window.confirm("Set up Stockbook Master now?\n\nAfter this, updates, server space, health alerts and all shops are managed only in Stockbook Master, with this new login. This shop becomes a normal shop.")) return;
    setBusy(true);
    try {
      const { data } = await api.post("/master/setup", { username: f.username.trim(), name: f.name.trim(), password: f.password });
      localStorage.setItem(MASTER_TOKEN, data.token);
      await clearSavedCopies(); // this shop's login no longer has the owner's settings
      toast.success("Stockbook Master is ready. Opening it…");
      setTimeout(() => { window.location.href = "/master"; }, 800);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      setBusy(false);
    }
  };
  return (
    <div data-testid="master-setup-card" className="mb-3 rounded-2xl border border-[#C7C2F0] bg-[#F4F3FD] p-4">
      <div className="flex items-start gap-3">
        <span className="grid place-items-center w-10 h-10 rounded-xl bg-[#3B2F8F] text-[#F5C451] shrink-0"><Crown size={20} /></span>
        <span className="min-w-0 flex-1">
          <span className="block font-semibold text-[#1A2E2C]">Set up Stockbook Master</span>
          <span className="block text-sm text-[#5B6F6B]">Your own separate app to run the server and all shops: updates, server space, health alerts, every shop's trial, plan and backup. Nobody with a shop login can open it.</span>
        </span>
      </div>
      {!open ? (
        <button type="button" onClick={() => setOpen(true)} data-testid="master-setup-open"
          className="pill-btn mt-3 inline-flex items-center gap-2 px-4 py-2 bg-[#3B2F8F] text-white text-sm">
          <Crown size={15} /> Set up now
        </button>
      ) : (
        <form onSubmit={submit} className="mt-3 space-y-2.5">
          <input className={box} placeholder="Master login name (e.g. your name, no spaces)" value={f.username} onChange={set("username")}
            autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="off" data-testid="master-setup-username" required />
          <input className={box} placeholder="Your name (optional)" value={f.name} onChange={set("name")} data-testid="master-setup-name" />
          <PasswordInput className={box} placeholder="New Master password (8 or more letters / numbers)" value={f.password} onChange={set("password")} testid="master-setup-password" required />
          <PasswordInput className={box} placeholder="Same password again" value={f.again} onChange={set("again")} testid="master-setup-again" required />
          <p className="text-xs text-[#5B6F6B]">Use a different password from your shop login, and keep it to yourself. If you forget it, a code comes to your health-alert email.</p>
          <div className="flex flex-wrap gap-2">
            <button type="submit" disabled={busy} data-testid="master-setup-submit"
              className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#3B2F8F] text-white text-sm disabled:opacity-50">
              {busy ? "Setting up…" : "Set up Stockbook Master"}
            </button>
            <button type="button" onClick={() => setOpen(false)} className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm">Cancel</button>
          </div>
        </form>
      )}
    </div>
  );
}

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

import React, { useEffect } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ReceiptText } from "lucide-react";
import { toast } from "sonner";
import { useAuth } from "../context/AuthContext";
import { onChallansRead, startChallans, useChallans } from "../lib/challan/pending";
import { useKeyboardOpen } from "../lib/keyboard";

/** Whole app, admins only: goes on reading challan photos behind every page, shows how far it is, and says when it is done. */
export default function ChallanWatch() {
  const { user, loading } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const typing = useKeyboardOpen();
  const { list, now, done } = useChallans();
  const admin = user?.role === "admin" ? user : null;
  useEffect(() => { if (!loading) startChallans(admin); }, [loading, admin?.id, admin?.shop?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => onChallansRead((said) => {
    if (window.location.pathname === "/admin/challans") return;
    toast.success(said.title, { description: said.text, duration: 10000, action: { label: "Check", onClick: () => navigate("/admin/challans") } });
  }), [navigate]);

  if (!admin || !now || typing || pathname === "/admin/challans") return null;
  const total = done + list.filter((c) => c.status === "waiting").length;
  const part = now.step === "read" ? now.part : 0;
  return (
    <Link to="/admin/challans" data-testid="challan-progress"
      className="fixed z-30 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] md:bottom-6 inset-x-3 md:left-auto md:right-6 md:w-80 block rounded-2xl border border-[#0F766E] bg-white px-4 py-3 shadow-lg print:hidden">
      <span className="flex items-center gap-2 text-sm text-[#0F766E]">
        <ReceiptText size={18} className="shrink-0" />
        <b className="flex-1 text-[#1A2E2C]">{now.step === "ready" && now.part > 0 && now.part < 1 ? "Getting the photo reader ready…" : `Reading challans: ${done} of ${total} done`}</b>
        <span className="font-semibold">View</span>
      </span>
      <span className="mt-2 block h-1.5 rounded-full bg-[#EAF3F1] overflow-hidden"><span className="block h-full bg-[#0F766E] transition-[width]" style={{ width: `${Math.round(((done + part) / Math.max(1, total)) * 100)}%` }} /></span>
    </Link>
  );
}

import React, { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { ClipboardList, Mic, AlertTriangle, WifiOff, ChevronLeft, ChevronRight, X } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useFeatures } from "../lib/features";

const seenKey = (user) => `stockbook-guide-${user?.id || "x"}`;

/** Show the guide on this phone the first time a staff member opens their home screen. */
export function useFirstDayGuide() {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (user?.role === "employee" && !localStorage.getItem(seenKey(user))) {
      const t = setTimeout(() => setOpen(true), 600); // after the screen has opened
      return () => clearTimeout(t);
    }
    return undefined;
  }, [user]);
  const close = () => { localStorage.setItem(seenKey(user), "1"); setOpen(false); };
  return [open, close];
}

/** A few simple screens for someone's first day: how to note an item, speak it, mark it urgent,
 *  and what happens without internet. */
export default function StaffGuide({ open, onClose }) {
  const { urgent } = useFeatures();
  const [step, setStep] = useState(0);
  useEffect(() => { if (open) setStep(0); }, [open]);
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;

  const steps = [
    { icon: ClipboardList, color: "#0F766E", bg: "#E3F2EF", title: "Note what's running low",
      text: "Find the right section (Ethical, Generic, Ayurvedic…), type the medicine and pick it from the list. Then enter how many are left on the shelf. That's it: the owner sees it straight away." },
    { icon: Mic, color: "#7C3AED", bg: "#EFE9FB", title: "Or just say it",
      text: "Tap the mic and say the name and how many, like \"Dolo 650 do patta\". Tap EN / हि next to the mic to speak in Hindi." },
    urgent
      ? { icon: AlertTriangle, color: "#B45309", bg: "#FBF0DF", title: "Customer waiting? Mark it urgent",
        text: "Turn on Urgent when a customer is waiting, so it is ordered first. Hard-to-read name? Add a photo of the strip." }
      : { icon: AlertTriangle, color: "#B45309", bg: "#FBF0DF", title: "Hard-to-read name?",
        text: "Add a photo of the strip, so the owner orders exactly the right one." },
    { icon: WifiOff, color: "#1D4ED8", bg: "#E6EEFB", title: "No internet? Keep going",
      text: "Your notes are kept on the phone and sent by themselves when the net is back. Made a mistake? Tap the pencil to change it, or Undo after deleting." },
  ];
  const s = steps[step];
  const last = step === steps.length - 1;

  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center bg-[#1A2E2C]/50 backdrop-blur-sm sm:px-4" data-testid="staff-guide">
      <div role="dialog" aria-modal="true" aria-label="Quick guide"
        className="anim-sheet bg-white w-full sm:max-w-md rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] px-6 pt-5 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:p-8">
        <div className="flex items-center justify-between mb-5">
          <span className="text-[0.6875rem] uppercase tracking-[0.2em] text-[#5B6F6B]">Quick guide · {step + 1} of {steps.length}</span>
          <button type="button" onClick={onClose} data-testid="staff-guide-skip" className="inline-flex items-center gap-1 text-sm text-[#5B6F6B] px-2 py-1 rounded-full hover:bg-[#EAF3F1]">
            Skip <X size={14} />
          </button>
        </div>
        <div className="w-16 h-16 rounded-2xl flex items-center justify-center mb-4" style={{ backgroundColor: s.bg, color: s.color }}>
          <s.icon size={30} />
        </div>
        <h2 className="font-serif text-2xl sm:text-3xl text-[#1A2E2C] leading-tight" data-testid="staff-guide-title">{s.title}</h2>
        <p className="mt-3 text-[#3D524E] leading-relaxed">{s.text}</p>
        <div className="flex items-center gap-1.5 mt-6" aria-hidden="true">
          {steps.map((_, i) => <span key={i} className={`h-1.5 rounded-full transition-all ${i === step ? "w-6 bg-[#0F766E]" : "w-1.5 bg-[#D9E6E3]"}`} />)}
        </div>
        <div className="flex items-center gap-2 mt-6">
          {step > 0 && (
            <button type="button" onClick={() => setStep(step - 1)} className="pill-btn inline-flex items-center gap-1 px-4 py-3 border border-[#D9E6E3] bg-white text-sm">
              <ChevronLeft size={16} /> Back
            </button>
          )}
          <button type="button" data-testid="staff-guide-next" autoFocus
            onClick={() => (last ? onClose() : setStep(step + 1))}
            className="pill-btn flex-1 inline-flex items-center justify-center gap-1 px-5 py-3 bg-[#0F766E] text-white text-sm font-semibold hover:bg-[#115E59]">
            {last ? "Start noting" : <>Next <ChevronRight size={16} /></>}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}

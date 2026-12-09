import React, { useEffect } from "react";
import { X } from "lucide-react";

/**
 * A form that slides up from the bottom on phones (a centred box on computers).
 * Back / Escape / tapping outside closes it.
 */
export default function Sheet({ open, onClose, title, children, testid }) {
  useEffect(() => {
    if (!open) return;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = prev; window.removeEventListener("keydown", onKey); };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm sm:px-4" onClick={onClose} data-testid={testid}>
      <div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}
        className="anim-sheet bg-white w-full sm:max-w-2xl rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-h-[92vh] overflow-y-auto px-5 pt-3 pb-[calc(1.25rem+env(safe-area-inset-bottom))] sm:p-7">
        <div className="sm:hidden mx-auto mb-3 h-1.5 w-10 rounded-full bg-[#D9E6E3]" aria-hidden="true" />
        <div className="flex items-center gap-3 mb-4">
          <h2 className="font-serif text-2xl text-[#1A2E2C] flex-1">{title}</h2>
          <button type="button" onClick={onClose} aria-label="Close" data-esc-close className="p-2 -mr-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={20} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** Friendly message for an empty list, with one useful button. */
export function EmptyState({ icon: Icon, title, text, action, onAction, testid }) {
  return (
    <div className="flex flex-col items-center text-center px-6 py-10 rounded-3xl border border-dashed border-[#C9DCD8] bg-white/60" data-testid={testid || "empty-state"}>
      {Icon && <span className="w-14 h-14 rounded-2xl bg-[#E3F4F0] text-[#0F766E] flex items-center justify-center"><Icon size={26} /></span>}
      <div className="mt-3 font-serif text-xl text-[#1A2E2C]">{title}</div>
      {text && <p className="mt-1 text-sm text-[#5B6F6B] max-w-sm">{text}</p>}
      {action && (
        <button type="button" onClick={onAction} className="mt-4 pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm hover:bg-[#115E59]">
          {action} <span aria-hidden="true">→</span>
        </button>
      )}
    </div>
  );
}

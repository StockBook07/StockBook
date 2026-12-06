import React, { createContext, useContext, useEffect, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";

/** The words typed in the Settings search box: cards that don't match hide, matching ones open. */
export const SettingsSearch = createContext("");

/** Does the card's heading, description or keywords contain every typed word? */
export function cardMatches(text, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  const hay = text.toLowerCase();
  return words.every((w) => hay.includes(w));
}

/**
 * A Settings card that shows only its heading and a short description; the arrow on the left
 * opens it. Cards always start closed, and close again when you leave the app
 * (close it, or press the phone's home button).
 */
export default function SettingsSection({ id, title, icon: Icon, desc, children, right, className = "mt-3", keywords = "" }) {
  const [open, setOpen] = useState(false);
  const toggle = () => setOpen((v) => !v);
  const query = useContext(SettingsSearch).trim();
  const headRef = useRef(null);
  const openedBySearch = useRef(false);
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    if (!query) {
      setHidden(false);
      if (openedBySearch.current) { openedBySearch.current = false; setOpen(false); } // search cleared: close what it opened
      return;
    }
    const hit = cardMatches(`${headRef.current?.textContent || ""} ${keywords}`, query);
    setHidden(!hit);
    if (hit && query.length >= 3) setOpen((was) => { if (!was) openedBySearch.current = true; return true; });
  }, [query, keywords]);
  useEffect(() => {
    const closeWhenLeft = () => { if (document.hidden) setOpen(false); };
    document.addEventListener("visibilitychange", closeWhenLeft);
    return () => document.removeEventListener("visibilitychange", closeWhenLeft);
  }, []);
  return (
    <section className={`${className} bg-white rounded-2xl border border-[#E5E1DB] ${hidden ? "hidden" : ""}`} data-testid={id} data-settings-card={hidden ? "hidden" : "shown"}>
      <div className="flex items-start gap-2" ref={headRef}>
        <button type="button" onClick={toggle} aria-expanded={open} data-testid={`${id}-toggle`}
          className="flex-1 min-w-0 flex items-start gap-2.5 text-left px-3 py-3.5 sm:px-5 sm:py-4 rounded-2xl hover:bg-[#F9F8F6] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#4A5D4E]/30">
          <span className="mt-0.5 shrink-0 w-7 h-7 rounded-full border border-[#E5E1DB] bg-white flex items-center justify-center text-[#4A5D4E]">
            <ChevronRight size={16} strokeWidth={2.25} className={`transition-transform duration-200 ${open ? "rotate-90" : ""}`} />
          </span>
          <span className="min-w-0 flex-1">
            <span className="font-serif font-bold text-xl sm:text-2xl text-[#2C312E] flex items-center gap-2">
              {Icon && <Icon size={19} className="shrink-0" />} <span className="min-w-0">{title}</span>
            </span>
            {desc && <span className="block text-sm text-[#6B726C] mt-0.5">{desc}</span>}
          </span>
        </button>
        {right && <div className="shrink-0 pt-4 pr-3 sm:pr-5">{right}</div>}
      </div>
      {open && <div className="px-3 pb-4 sm:px-5 sm:pb-6" data-testid={`${id}-body`}>{children}</div>}
    </section>
  );
}

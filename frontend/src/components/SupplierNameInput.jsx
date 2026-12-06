import React, { useEffect, useMemo, useRef, useState } from "react";
import { smartMatch } from "../lib/search";
import { byName } from "../lib/sort";
import { keepInView } from "../lib/listScroll";
import { markPicked } from "../lib/tally";

/**
 * Type a supplier name; matching suppliers are suggested, a new name can be typed too.
 * onEnter(name) (optional): Enter finishes at once with the highlighted supplier, else the one typed
 * (or the first suggestion when only part of a name was typed), e.g. to move ticked items there.
 */
export default function SupplierNameInput({ value, onChange, suppliers, placeholder, testid, step, onEnter, inputRef }) {
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(-1); // line picked with the arrow keys
  const box = useRef(null);
  const listRef = useRef(null);
  const matches = useMemo(
    () => (value.trim() ? suppliers.filter((s) => smartMatch(s.name, value)) : [...suppliers]).sort(byName),
    [suppliers, value]
  );
  useEffect(() => { setHi(-1); }, [value]);
  useEffect(() => { keepInView(listRef.current, hi); }, [hi]);
  useEffect(() => {
    const close = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  return (
    <div ref={box} className="relative">
      <input
        ref={inputRef}
        data-testid={testid}
        data-step={step}
        enterKeyHint={step ? "next" : undefined}
        value={value}
        onChange={(e) => { onChange(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onBlur={() => { setOpen(false); setHi(-1); }}
        onKeyDown={(e) => {
          const listShown = open && matches.length > 0;
          if (e.key === "ArrowDown" && matches.length) { e.preventDefault(); setOpen(true); setHi((h) => Math.min(h + 1, matches.length - 1)); }
          else if (e.key === "ArrowUp" && listShown) { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
          else if (e.key === "Enter" && onEnter && value.trim()) {
            e.preventDefault();
            const typed = value.trim().replace(/\s+/g, " ");
            const exact = matches.find((s) => s.name.toLowerCase() === typed.toLowerCase());
            const name = (listShown && matches[hi]?.name) || exact?.name || matches[0]?.name || typed;
            onChange(name); setOpen(false); onEnter(name);
          }
          else if (e.key === "Enter" && listShown && matches[hi]) { e.preventDefault(); markPicked(e); onChange(matches[hi].name); setOpen(false); }
          else if (e.key === "Enter") setOpen(false);
          else if (e.key === "Escape" && open) { e.preventDefault(); setOpen(false); } // first Esc only closes the list
        }}
        placeholder={placeholder}
        className="w-full px-4 py-2.5 rounded-xl bg-white border border-[#E5E1DB] text-sm focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
      />
      {open && matches.length > 0 && !(matches.length === 1 && matches[0].name === value) && (
        <ul ref={listRef} className="absolute z-30 left-0 right-0 mt-1 max-h-60 overflow-y-auto rounded-xl border border-[#E5E1DB] bg-white shadow-lg py-1">
          {matches.map((s, i) => (
            <li key={s.id}>
              <button type="button" tabIndex={-1} onMouseDown={(e) => e.preventDefault()} onClick={() => { onChange(s.name); setOpen(false); }}
                className={`w-full text-left px-4 py-2 text-sm ${i === hi ? "bg-[#F2EFEB]" : "hover:bg-[#F2EFEB]"}`}>{s.name}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

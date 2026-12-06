import React, { useEffect, useMemo, useRef, useState } from "react";
import { smartMatch } from "../lib/search";
import { byName } from "../lib/sort";

/** Type a supplier name; matching suppliers are suggested, a new name can be typed too. */
export default function SupplierNameInput({ value, onChange, suppliers, placeholder, testid, step }) {
  const [open, setOpen] = useState(false);
  const box = useRef(null);
  const matches = useMemo(
    () => (value.trim() ? suppliers.filter((s) => smartMatch(s.name, value)) : [...suppliers]).sort(byName),
    [suppliers, value]
  );
  useEffect(() => {
    const close = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  return (
    <div ref={box} className="relative">
      <input
        data-testid={testid}
        data-step={step}
        enterKeyHint={step ? "next" : undefined}
        value={value}
        onChange={(e) => { onChange(e.target.value); setOpen(true); }}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => {
          if (e.key === "Enter") setOpen(false);
          else if (e.key === "Escape" && open) { e.preventDefault(); setOpen(false); } // first Esc only closes the list
        }}
        placeholder={placeholder}
        className="w-full px-4 py-2.5 rounded-xl bg-white border border-[#E5E1DB] text-sm focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40"
      />
      {open && matches.length > 0 && !(matches.length === 1 && matches[0].name === value) && (
        <ul className="absolute z-30 left-0 right-0 mt-1 max-h-60 overflow-y-auto rounded-xl border border-[#E5E1DB] bg-white shadow-lg py-1">
          {matches.map((s) => (
            <li key={s.id}>
              <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => { onChange(s.name); setOpen(false); }}
                className="w-full text-left px-4 py-2 text-sm hover:bg-[#F2EFEB]">{s.name}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

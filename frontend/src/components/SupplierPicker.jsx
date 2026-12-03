import React, { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Search, X } from "lucide-react";
import { smartMatch } from "../lib/search";

/** Type-to-search supplier dropdown (instead of a long list of every supplier). */
export default function SupplierPicker({ suppliers, value, onChange, placeholder = "Search supplier…", exclude, testid }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [hi, setHi] = useState(0);
  const box = useRef(null);
  const listRef = useRef(null);
  const selected = suppliers.find((s) => s.id === value);

  const matches = useMemo(() => {
    const t = q.trim().toLowerCase();
    return suppliers
      .filter((s) => s.id !== exclude && (!t || smartMatch(s.name, t)))
      .slice(0, 60);
  }, [suppliers, q, exclude]);

  useEffect(() => {
    const close = (e) => { if (box.current && !box.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  useEffect(() => { setHi(0); }, [q]);
  useEffect(() => {
    listRef.current?.children[hi]?.scrollIntoView({ block: "nearest" });
  }, [hi]);

  const pick = (s) => { onChange(s ? s.id : ""); setQ(""); setOpen(false); };
  const onKey = (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setHi((h) => Math.min(h + 1, matches.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
    else if (e.key === "Enter" && open && matches[hi]) { e.preventDefault(); pick(matches[hi]); }
    else if (e.key === "Escape") setOpen(false);
  };

  return (
    <div ref={box} className="relative scroll-mt-24" data-testid={testid}>
      <div className="flex items-center gap-2 px-3 py-2 rounded-xl border border-[#E5E1DB] bg-white focus-within:ring-2 focus-within:ring-[#4A5D4E]/30">
        <Search size={15} strokeWidth={1.75} className="text-[#9AA09B] shrink-0" />
        <input
          value={open ? q : selected?.name || ""}
          onChange={(e) => { setQ(e.target.value); setOpen(true); }}
          onFocus={() => {
            setQ(""); setOpen(true);
            // Phones: move the box to the top so the list isn't hidden behind the keyboard
            if (window.innerWidth < 768) setTimeout(() => box.current?.scrollIntoView({ block: "start", behavior: "smooth" }), 300);
          }}
          onKeyDown={onKey}
          placeholder={selected ? selected.name : placeholder}
          className="flex-1 min-w-0 bg-transparent text-sm text-[#2C312E] placeholder:text-[#9AA09B] focus:outline-none"
          data-testid={testid ? `${testid}-input` : undefined}
        />
        {selected && !open ? (
          <button type="button" onClick={() => pick(null)} title="Clear" className="text-[#9AA09B] hover:text-[#2C312E]"><X size={15} strokeWidth={1.75} /></button>
        ) : (
          <ChevronDown size={16} strokeWidth={1.75} className="text-[#9AA09B] shrink-0" />
        )}
      </div>
      {open && (
        <ul ref={listRef} className="absolute z-40 mt-1 w-full max-h-[45vh] md:max-h-64 overflow-auto overscroll-contain rounded-xl border border-[#E5E1DB] bg-white shadow-lg py-1 text-sm">
          {matches.length === 0 && <li className="px-3 py-2 text-[#6B726C]">No supplier found</li>}
          {matches.map((s, i) => (
            <li key={s.id}
              onMouseDown={(e) => { e.preventDefault(); pick(s); }}
              onMouseEnter={() => setHi(i)}
              className={`px-3 py-2.5 md:py-2 cursor-pointer break-words ${i === hi ? "bg-[#EEF3EE]" : ""} ${s.id === value ? "font-medium text-[#3D4D40]" : "text-[#2C312E]"}`}>
              {s.name}
            </li>
          ))}
          {matches.length === 60 && <li className="px-3 py-1.5 text-xs text-[#6B726C]">Type more letters to find others…</li>}
        </ul>
      )}
    </div>
  );
}

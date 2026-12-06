import React, { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, Search, X } from "lucide-react";
import { smartMatch } from "../lib/search";
import { byName } from "../lib/sort";
import { keepInView } from "../lib/listScroll";

/** Type-to-search supplier dropdown (instead of a long list of every supplier). */
export default function SupplierPicker({ suppliers, value, onChange, placeholder = "Search supplier…", exclude, testid,
  autoFocus = false, onDismiss, emptyLabel, className = "" }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [hi, setHi] = useState(0);
  const box = useRef(null);
  const listRef = useRef(null);
  const selected = suppliers.find((s) => s.id === value);
  const dismissRef = useRef(onDismiss);
  dismissRef.current = onDismiss;

  const matches = useMemo(() => {
    const t = q.trim().toLowerCase();
    return suppliers
      .filter((s) => s.id !== exclude && (!t || smartMatch(s.name, t)))
      .sort(byName); // every supplier, number-wise A to Z
  }, [suppliers, q, exclude]);

  useEffect(() => {
    const close = (e) => {
      if (box.current && !box.current.contains(e.target) && !(listRef.current && listRef.current.contains(e.target))) {
        setOpen(false); dismissRef.current?.();
      }
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  useEffect(() => { setHi(0); }, [q]);

  // The list floats above the page, so it is never cut off inside a scrolling card or table
  const [pos, setPos] = useState(null);
  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const r = box.current?.getBoundingClientRect();
      if (!r) return;
      const below = window.innerHeight - r.bottom;
      const up = below < 220 && r.top > below;
      const maxH = Math.max(140, Math.min(window.innerWidth < 768 ? window.innerHeight * 0.45 : 256, (up ? r.top : below) - 12));
      setPos({ left: r.left, width: Math.max(r.width, 200), maxH, ...(up ? { bottom: window.innerHeight - r.top + 4 } : { top: r.bottom + 4 }) });
    };
    place();
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    return () => { window.removeEventListener("scroll", place, true); window.removeEventListener("resize", place); };
  }, [open]);
  const keyMove = useRef(false); // the highlight moved by an arrow key (not the mouse)
  useEffect(() => {
    if (keyMove.current) keepInView(listRef.current, hi);
    keyMove.current = false;
  }, [hi]);
  useEffect(() => { if (listRef.current) listRef.current.scrollTop = 0; }, [q]); // new letters: start at the top

  const pick = (s) => { onChange(s ? s.id : ""); setQ(""); setOpen(false); };
  const onKey = (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") keyMove.current = true;
    if (e.key === "ArrowDown") { e.preventDefault(); setOpen(true); setHi((h) => Math.min(h + 1, matches.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
    else if (e.key === "Enter" && open && matches[hi]) { e.preventDefault(); pick(matches[hi]); }
    else if (e.key === "Escape") { e.preventDefault(); setOpen(false); onDismiss?.(); }
  };

  return (
    <div ref={box} className={`relative scroll-mt-24 ${className}`} data-testid={testid}>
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
          autoFocus={autoFocus}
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
      {open && pos && createPortal(
        <ul ref={listRef} style={{ position: "fixed", left: pos.left, width: pos.width, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxH }}
          className="z-[60] overflow-auto overscroll-contain rounded-xl border border-[#E5E1DB] bg-white shadow-lg py-1 text-sm"
          data-testid={testid ? `${testid}-list` : undefined}>
          {emptyLabel && !q.trim() && (
            <li onMouseDown={(e) => { e.preventDefault(); onChange(""); setQ(""); setOpen(false); }}
              className="px-3 py-2.5 md:py-2 cursor-pointer text-[#6B726C] italic border-b border-[#F2EFEB]">{emptyLabel}</li>
          )}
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
        </ul>,
        document.body
      )}
    </div>
  );
}

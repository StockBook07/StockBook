import React, { useEffect, useMemo, useRef, useState } from "react";
import { keepInView } from "../lib/listScroll";
import { Search, Check } from "lucide-react";
import { smartMatch } from "../lib/search";
import { byName } from "../lib/sort";

/** Tick several suppliers, then "Add". Used to copy an item into more supplier lists at once. */
export default function SupplierMultiPicker({ suppliers, onDone, onCancel, testid, className = "" }) {
  const [q, setQ] = useState("");
  const [picked, setPicked] = useState([]); // in the order ticked: the first one ticked is the first list
  const matches = useMemo(
    () => suppliers.filter((s) => !q.trim() || smartMatch(s.name, q)).sort(byName),
    [suppliers, q]
  );
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  // Keyboard: ↑ ↓ move, Space ticks, Enter adds (the highlighted / first supplier found, plus any ticked)
  const [hi, setHi] = useState(-1);
  const listRef = useRef(null);
  useEffect(() => { setHi(-1); }, [q]);
  useEffect(() => { if (hi >= 0) keepInView(listRef.current, hi); }, [hi]);
  const onKey = (e) => {
    if (e.key === "Escape") { e.preventDefault(); onCancel?.(); return; }
    if (e.key === "ArrowDown") { e.preventDefault(); setHi((h) => Math.min(h + 1, matches.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHi((h) => Math.max(h - 1, 0)); }
    else if (e.key === " " && hi >= 0 && matches[hi]) { e.preventDefault(); toggle(matches[hi].id); }
    else if (e.key === "Enter") {
      e.preventDefault();
      const target = matches[hi >= 0 ? hi : 0];
      const ids = q.trim() && target && !picked.includes(target.id) ? [...picked, target.id] : picked;
      if (ids.length) onDone(ids);
    }
  };
  return (
    <div className={`rounded-xl border border-[#D9E6E3] bg-white ${className}`} data-testid={testid}
      onMouseDown={(e) => e.stopPropagation()} onTouchStart={(e) => e.stopPropagation()}>
      <div className="flex items-center gap-2 px-3 py-2 border-b border-[#D9E6E3]">
        <Search size={15} strokeWidth={1.75} className="text-[#8BA09B] shrink-0" />
        <input
          autoFocus
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={onKey}
          placeholder="Search supplier…"
          data-testid={testid && `${testid}-search`}
          className="flex-1 min-w-0 bg-transparent text-sm text-[#1A2E2C] placeholder:text-[#8BA09B] focus:outline-none"
        />
      </div>
      <ul ref={listRef} className="relative max-h-52 overflow-y-auto py-1">
        {matches.length === 0 && <li className="px-3 py-2 text-xs text-[#5B6F6B]">No supplier found</li>}
        {matches.map((s, i) => {
          const on = picked.includes(s.id);
          return (
            <li key={s.id}>
              <button type="button" onClick={() => toggle(s.id)} data-testid={testid && `${testid}-opt-${s.id}`}
                className={`w-full flex items-center gap-2 px-3 py-2 text-left text-sm ${on ? "bg-[#E3F1EF]" : i === hi ? "bg-[#EAF3F1]" : "hover:bg-[#EAF3F1]"} ${i === hi ? "ring-1 ring-inset ring-[#0F766E]/40" : ""}`}>
                <span className={`w-4 h-4 shrink-0 rounded border flex items-center justify-center ${on ? "bg-[#0F766E] border-[#0F766E] text-white" : "border-[#B7CBC7]"}`}>
                  {on && <Check size={11} />}
                </span>
                <span className="truncate">{s.name}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <div className="flex items-center justify-end gap-2 px-3 py-2 border-t border-[#D9E6E3]">
        <button type="button" onClick={onCancel} className="pill-btn px-3 py-1.5 text-xs border border-[#D9E6E3]">Cancel</button>
        <button type="button" disabled={!picked.length} onClick={() => onDone(picked)} data-testid={testid && `${testid}-done`}
          className="pill-btn px-3 py-1.5 text-xs bg-[#0F766E] text-white disabled:opacity-40">
          Add to {picked.length || ""} supplier{picked.length === 1 ? "" : "s"}
        </button>
      </div>
    </div>
  );
}

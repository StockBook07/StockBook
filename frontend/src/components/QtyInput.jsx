import React, { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";

// The QTY boxes' own memory: quantities typed before anywhere in the app ("1pc", "2 strip", "1 bottle"…),
// not tied to any item. Fetched once and kept for a short while; forgotten after any save.
const KEEP_MS = 30 * 1000;
let memory = null; // { list, at }
let loading = null;
function loadMemory() {
  if (memory && Date.now() - memory.at < KEEP_MS) return Promise.resolve(memory.list);
  if (!loading) {
    loading = api.get("/quantities")
      .then(({ data }) => { memory = { list: Array.isArray(data) ? data : [], at: Date.now() }; return memory.list; })
      .catch(() => (memory ? memory.list : []))
      .finally(() => { loading = null; });
  }
  return loading;
}
api.interceptors.response.use((res) => {
  if ((res.config?.method || "get").toLowerCase() !== "get") memory = null; // a new quantity may have been saved
  return res;
});

/** Typed "1" -> "1pc", "1 strip", … (starting with it first, then containing it). Empty -> the most used ones. */
function matches(list, typed) {
  const t = (typed || "").trim().toLowerCase();
  if (!t) return list.slice(0, 8);
  const starts = [], has = [];
  list.forEach((q) => {
    const l = q.toLowerCase();
    if (l === t) return;
    if (l.startsWith(t)) starts.push(q);
    else if (l.includes(t)) has.push(q);
  });
  return [...starts, ...has].slice(0, 8);
}

/**
 * A QTY box with its own suggestions. Arrow keys + Enter or a tap picks one; Enter without choosing
 * from the list works as before (adds / saves).
 */
export default function QtyInput({ value, onChange, className = "", wrapClassName = "", testid, onKeyDown: onKeyDownOuter, onFocus: onFocusOuter, ...rest }) {
  const [list, setList] = useState([]);
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const wrapRef = useRef(null);
  const shown = open ? matches(list, value) : [];

  const show = () => { loadMemory().then((l) => { setList(l); setOpen(true); setHighlight(-1); }); };

  useEffect(() => {
    const onClickOutside = (e) => { if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const pick = (q) => { onChange(q); setOpen(false); setHighlight(-1); };

  const onKeyDown = (e) => {
    handleListKeys(e);
    if (!e.defaultPrevented) onKeyDownOuter?.(e); // e.g. Enter = add / save, as before
  };
  const handleListKeys = (e) => {
    if (!shown.length) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setHighlight((h) => Math.min(h + 1, shown.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHighlight((h) => Math.max(h - 1, -1)); }
    else if (e.key === "Enter" && highlight >= 0 && shown[highlight]) { e.preventDefault(); pick(shown[highlight]); }
    else if (e.key === "Escape") { setOpen(false); }
    else if (e.key === "Tab") { setOpen(false); }
  };

  return (
    <div ref={wrapRef} className={`relative ${wrapClassName}`}>
      <input
        {...rest}
        data-testid={testid}
        value={value}
        onChange={(e) => { onChange(e.target.value); if (!open) show(); else setHighlight(-1); }}
        onFocus={(e) => { show(); onFocusOuter?.(e); }}
        onKeyDown={onKeyDown}
        autoComplete="off"
        className={className}
      />
      {shown.length > 0 && (
        <ul data-testid="qty-suggestions"
          className="absolute z-30 left-0 mt-1 min-w-full w-max max-w-[16rem] max-h-64 overflow-y-auto rounded-xl bg-white border border-[#E5E1DB] shadow-[0_10px_30px_rgba(74,93,78,0.12)]">
          {shown.map((q, i) => (
            <li key={q}
              className={`px-4 py-2 text-sm cursor-pointer border-b border-[#F2EFEB] last:border-b-0 text-[#2C312E] ${i === highlight ? "bg-[#F2EFEB]" : "hover:bg-[#F9F8F6]"}`}
              onMouseDown={(e) => { e.preventDefault(); pick(q); }}
              onMouseEnter={() => setHighlight(i)}>
              {q}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

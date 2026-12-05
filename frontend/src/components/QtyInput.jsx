import React, { useEffect, useRef, useState } from "react";
import { api } from "../lib/api";
import { X } from "lucide-react";
import { markPicked } from "../lib/tally";

// Each QTY box has its own memory (quantities typed before in that kind of box, not tied to any item):
// "left" = Quantity left (noting short items), "return" = Quantity on return lists, "order" = how much to order.
// Fetched once and kept for a short while; forgotten after any save.
const KEEP_MS = 30 * 1000;
const memory = {}; // kind -> { list, at }
const loading = {}; // kind -> Promise
function loadMemory(kind) {
  const m = memory[kind];
  if (m && Date.now() - m.at < KEEP_MS) return Promise.resolve(m.list);
  if (!loading[kind]) {
    loading[kind] = api.get("/quantities", { params: { kind } })
      .then(({ data }) => { memory[kind] = { list: Array.isArray(data) ? data : [], at: Date.now() }; return memory[kind].list; })
      .catch(() => (memory[kind] ? memory[kind].list : []))
      .finally(() => { delete loading[kind]; });
  }
  return loading[kind];
}
api.interceptors.response.use((res) => {
  if ((res.config?.method || "get").toLowerCase() !== "get") Object.keys(memory).forEach((k) => delete memory[k]); // a new quantity may have been saved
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
export default function QtyInput({ value, onChange, className = "", wrapClassName = "", testid, kind = "left", onKeyDown: onKeyDownOuter, onFocus: onFocusOuter, onBlur: onBlurOuter, ...rest }) {
  const [list, setList] = useState([]);
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(-1);
  const wrapRef = useRef(null);
  const shown = open ? matches(list, value) : [];

  const focused = useRef(false);
  const show = () => { loadMemory(kind).then((l) => { if (focused.current) { setList(l); setOpen(true); setHighlight(-1); } }); };
  // × on a suggestion: remove it from this box's memory (for everyone)
  const forget = (q) => {
    setList((l) => l.filter((x) => x !== q));
    setHighlight(-1);
    api.post("/quantities/hide", { kind, quantity: q }).catch(() => {});
  };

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
    else if (e.key === "Enter" && highlight >= 0 && shown[highlight]) { e.preventDefault(); markPicked(e); pick(shown[highlight]); }
    else if (e.key === "Escape") { e.preventDefault(); setOpen(false); } // first Esc only closes the list
    else if (e.key === "Tab") { setOpen(false); }
  };

  return (
    <div ref={wrapRef} className={`relative ${wrapClassName}`}>
      <input
        {...rest}
        data-testid={testid}
        value={value}
        onChange={(e) => { onChange(e.target.value); if (!open) show(); else setHighlight(-1); }}
        onFocus={(e) => { focused.current = true; show(); onFocusOuter?.(e); }}
        onBlur={(e) => { focused.current = false; setOpen(false); setHighlight(-1); onBlurOuter?.(e); }}
        onKeyDown={onKeyDown}
        autoComplete="off"
        className={className}
      />
      {shown.length > 0 && (
        <ul data-testid="qty-suggestions"
          className="absolute z-30 left-0 mt-1 min-w-full w-max max-w-[16rem] max-h-64 overflow-y-auto rounded-xl bg-white border border-[#E5E1DB] shadow-[0_10px_30px_rgba(74,93,78,0.12)]">
          {shown.map((q, i) => (
            <li key={q}
              className={`flex items-center gap-2 pl-4 pr-1 text-sm cursor-pointer border-b border-[#F2EFEB] last:border-b-0 text-[#2C312E] ${i === highlight ? "bg-[#F2EFEB]" : "hover:bg-[#F9F8F6]"}`}
              onMouseDown={(e) => { e.preventDefault(); pick(q); }}
              onMouseEnter={() => setHighlight(i)}>
              <span className="flex-1 py-2">{q}</span>
              <button type="button" tabIndex={-1} aria-label={`Remove ${q} from suggestions`} title="Remove from suggestions"
                data-testid="qty-suggestion-remove"
                onMouseDown={(e) => { e.preventDefault(); e.stopPropagation(); forget(q); }}
                className="shrink-0 w-8 h-8 inline-flex items-center justify-center rounded-full text-[#8A908B] hover:text-[#B04A3A] hover:bg-white">
                <X size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

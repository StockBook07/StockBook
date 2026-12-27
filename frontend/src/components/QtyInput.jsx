import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { X } from "lucide-react";
import { markPicked } from "../lib/tally";
import { capFirst } from "../lib/text";
import { sortNatural } from "../lib/sort";
import { keepInView } from "../lib/listScroll";
import { enterPick } from "../lib/enterPick";

// Each QTY box has its own memory (quantities typed before in that kind of box, not tied to any item):
// "left" = Quantity left (noting short items), "return" = Quantity on return lists, "order" = how much to order.
// The same box is used for company names (source "companies": one memory for every Company box).
// Fetched once and kept for a short while; forgotten after any save.
const KEEP_MS = 30 * 1000;
const STEP = 100; // suggestion lines drawn at a time
const memory = {}; // "source:kind" -> { list, at }
const loading = {}; // "source:kind" -> Promise
function loadMemory(source, kind) {
  const key = `${source}:${kind}`;
  const m = memory[key];
  if (m && Date.now() - m.at < KEEP_MS) return Promise.resolve(m.list);
  if (!loading[key]) {
    loading[key] = api.get(`/${source}`, { params: source === "quantities" ? { kind } : {} })
      .then(({ data }) => { memory[key] = { list: Array.isArray(data) ? data : [], at: Date.now() }; return memory[key].list; })
      .catch(() => (memory[key] ? memory[key].list : []))
      .finally(() => { delete loading[key]; });
  }
  return loading[key];
}
// Saved on another phone or computer (e.g. a company renamed in Settings): fetch the memory again next time
window.addEventListener("stockbook-changed", () => Object.keys(memory).forEach((k) => delete memory[k]));
api.interceptors.response.use((res) => {
  if ((res.config?.method || "get").toLowerCase() !== "get") Object.keys(memory).forEach((k) => delete memory[k]); // a new quantity may have been saved
  return res;
});

/** Typed "1" -> "1pc", "1 strip", … (starting with it first, then containing it). Empty -> all of them.
 * Every match is shown (the list scrolls), number-wise A to Z (list comes sorted). */
function matches(list, typed) {
  const t = (typed || "").trim().toLowerCase();
  if (!t) return list;
  const starts = [], has = [];
  list.forEach((q) => {
    const l = q.toLowerCase();
    if (l === t) return;
    if (l.startsWith(t)) starts.push(q);
    else if (l.includes(t)) has.push(q);
  });
  return [...starts, ...has]; // the list is already in order
}

/**
 * A QTY box with its own suggestions. Arrow keys + Enter or a tap picks one; Enter without choosing
 * from the list works as before (adds / saves). Company boxes: the first name starting with the typed
 * letters is highlighted by itself, so Enter takes it (never for QTY: "10" must stay "10").
 */
export default function QtyInput({ value, onChange, className = "", wrapClassName = "", testid, kind = "left", source = "quantities", capitalize = false,
  onKeyDown: onKeyDownOuter, onFocus: onFocusOuter, onBlur: onBlurOuter, ...rest }) {
  const isCompany = source === "companies";
  const [list, setList] = useState([]);
  const [open, setOpen] = useState(false);
  const [moved, setHighlight] = useState(null); // line chosen with the arrows or mouse; null = not chosen yet
  const [typing, setTyping] = useState(false); // letters typed since coming into the box (a filled-in name is left alone)
  const wrapRef = useRef(null);
  const listRef = useRef(null);
  const sorted = useMemo(() => sortNatural(list), [list]); // sorted once, not on every letter
  const shown = useMemo(() => (open ? matches(sorted, value) : []), [open, sorted, value]);
  const auto = useMemo(() => (isCompany && typing ? enterPick(shown, value, sorted) : -1), [isCompany, typing, shown, value, sorted]);
  const highlight = moved ?? auto;
  // Long lists (thousands of companies) are drawn 100 at a time; more appear as you scroll or press ↓
  const [drawn, setDrawn] = useState(STEP);
  useEffect(() => { setDrawn(STEP); }, [value, open]);
  useEffect(() => { if (highlight >= drawn - 5) setDrawn((d) => d + STEP); }, [highlight, drawn]);
  const onListScroll = (e) => {
    const el = e.currentTarget;
    if (el.scrollTop + el.clientHeight > el.scrollHeight - 200 && drawn < shown.length) setDrawn((d) => d + STEP);
  };
  const keyMove = useRef(false); // the highlight moved by an arrow key (not the mouse)
  useEffect(() => {
    if (keyMove.current || highlight < 0) keepInView(listRef.current, highlight);
    keyMove.current = false;
  }, [highlight]);

  const focused = useRef(false);
  const show = () => { loadMemory(source, kind).then((l) => { if (focused.current) { setList(l); setOpen(true); setHighlight(null); } }); };
  // × on a suggestion: remove it from this box's memory (for everyone)
  const forget = (q) => {
    setList((l) => l.filter((x) => x !== q));
    setHighlight(null);
    api.post(`/${source}/hide`, isCompany ? { company: q } : { kind, quantity: q }).catch(() => {});
  };

  useEffect(() => {
    const onClickOutside = (e) => { if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const pick = (q) => { onChange(q); setOpen(false); setHighlight(null); setTyping(false); };

  const onKeyDown = (e) => {
    handleListKeys(e);
    if (!e.defaultPrevented) onKeyDownOuter?.(e); // e.g. Enter = add / save, as before
  };
  const handleListKeys = (e) => {
    if (!shown.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") keyMove.current = true;
    if (e.key === "ArrowDown") { e.preventDefault(); setHighlight(Math.min(highlight + 1, shown.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHighlight(Math.max(highlight - 1, -1)); }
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
        onChange={(e) => { onChange(capitalize ? capFirst(e.target.value) : e.target.value); setTyping(true); if (!open) show(); else setHighlight(null); }}
        onFocus={(e) => { focused.current = true; setTyping(false); show(); onFocusOuter?.(e); }}
        onBlur={(e) => { focused.current = false; setOpen(false); setHighlight(null); onBlurOuter?.(e); }}
        onKeyDown={onKeyDown}
        autoComplete="off"
        className={className}
      />
      {shown.length > 0 && (
        <ul ref={listRef} onScroll={onListScroll} data-testid={isCompany ? "company-suggestions" : "qty-suggestions"}
          className={`absolute z-30 left-0 mt-1 min-w-full w-max ${isCompany ? "max-w-[22rem]" : "max-w-[16rem]"} max-h-64 overflow-y-auto rounded-xl bg-white border border-[#D9E6E3] shadow-[0_10px_30px_rgba(74,93,78,0.12)]`}>
          {shown.slice(0, drawn).map((q, i) => (
            <li key={q}
              className={`flex items-center gap-2 pl-4 pr-1 text-sm cursor-pointer border-b border-[#EAF3F1] last:border-b-0 text-[#1A2E2C] ${i === highlight ? "bg-[#EAF3F1]" : "hover:bg-[#F5FAF9]"}`}
              onMouseDown={(e) => { e.preventDefault(); pick(q); }}
              onMouseEnter={() => setHighlight(i)}>
              <span className="flex-1 py-2">{q}</span>
              <button type="button" tabIndex={-1} aria-label={`Remove ${q} from suggestions`} title="Remove from suggestions"
                data-testid={isCompany ? "company-suggestion-remove" : "qty-suggestion-remove"}
                onMouseDown={(e) => { e.preventDefault(); e.stopPropagation(); forget(q); }}
                className="shrink-0 w-8 h-8 inline-flex items-center justify-center rounded-full text-[#7E928E] hover:text-[#B04A3A] hover:bg-white">
                <X size={14} />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

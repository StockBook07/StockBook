import React, { useState, useEffect, useRef } from "react";
import { keepInView } from "../lib/listScroll";
import { api } from "../lib/api";
import { capFirst } from "../lib/text";
import { markPicked } from "../lib/tally";
import { searchMedicines, refreshMedicines } from "../lib/medIndex";
import { searchKey } from "../lib/search";
import { loginNumber } from "../lib/savedCopy";

// Answers already fetched: going back (backspace) or typing the same thing again is instant.
// Kept only briefly, and forgotten after any save, so a medicine added a moment ago
// (here, in the Medicine Database, on a return list or on another phone) shows up when typed again.
const KEEP_MS = 30 * 1000;
const suggestCache = new Map();
const remember = (q, data) => {
  suggestCache.set(q, { data, at: Date.now() });
  if (suggestCache.size > 300) suggestCache.delete(suggestCache.keys().next().value);
};
// Something was saved (maybe a medicine), or another person logs in: ask again
if (typeof window !== "undefined") {
  for (const e of ["stockbook-changed", "stockbook-forget"]) window.addEventListener(e, () => suggestCache.clear());
}
const cached = (q) => {
  const hit = suggestCache.get(q);
  if (!hit) return null;
  if (Date.now() - hit.at > KEEP_MS) { suggestCache.delete(q); return null; }
  return hit.data;
};

/** Ask the server afresh next time (a medicine, its MRP or packing may have changed). */
export function forgetSuggestions() { suggestCache.clear(); }
export const forgetReturnSuggestions = forgetSuggestions;

// Anything saved (add, edit, import, merge, delete, return item…) can change what the list should show.
api.interceptors.response.use((res) => {
  if ((res.config?.method || "get").toLowerCase() !== "get") forgetSuggestions();
  return res;
});

export default function MedicineAutocomplete({
  value, onChange, onSelect, testid = "medicine-input",
  placeholder = "Start typing a medicine or company…", compact = false, autoFocus = false,
  returns = false, // Item Return List: also show the MRP and packing used last time for each item
  onDetails = null, // with returns: (name, { last_mrp, pack }, chosen) — the database's MRP and packing, a moment after onSelect
  onEnter = null, // keyboard Next/Enter with nothing chosen from the list: called with the typed name
  step, // Tally-style keys (lib/tally.js): this box's place in the row
  enterKeyHint,
}) {
  const [suggestions, setSuggestions] = useState([]);
  const [shown, setShown] = useState(40); // rows drawn so far (more while scrolling): typing stays smooth on phones
  useEffect(() => { refreshMedicines(); }, []); // the medicine list on this device, for instant suggestions
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const wrapRef = useRef(null);
  const listRef = useRef(null);
  const keyMove = useRef(false); // the highlight moved by an arrow key (not the mouse)
  useEffect(() => {
    if (keyMove.current) keepInView(listRef.current, highlight);
    keyMove.current = false;
  }, [highlight]);
  useEffect(() => { if (listRef.current) listRef.current.scrollTop = 0; }, [suggestions]); // new results: start at the top
  const picked = useRef(null); // name just chosen from the list: don't open the list again for it

  useEffect(() => {
    if (!value || value.trim().length < 1) {
      setSuggestions([]);
      setOpen(false);
      return;
    }
    if (picked.current !== null && value === picked.current) { setOpen(false); return; }
    picked.current = null;
    const key = (returns ? "r:" : "") + value.trim().toLowerCase();
    const show = (data) => { setSuggestions(data); setOpen(true); setHighlight(0); setShown(40); };
    const hit = cached(key);
    if (hit) { show(hit); return; }
    // Instant: searched on this device. The server is asked too only for what it adds:
    // close spellings when little matched, and the MRP / packing on the Item Return List.
    const local = searchMedicines(value);
    if (local) {
      show(local);
      const fewMatches = local.length < 8 && searchKey(value).length >= 4;
      if (!returns && !fewMatches) { remember(key, local); return; }
    }
    let cancel = false;
    const mine = loginNumber();
    const t = setTimeout(async () => {
      if (mine !== loginNumber()) return;
      try {
        const { data } = await api.get(`/medicines/suggest`, { params: { q: value, ...(returns ? { returns: true } : {}) }, timeout: 5000, noRetry: true });
        if (mine !== loginNumber()) return; // logged out or another login meanwhile: not theirs to see or keep
        remember(key, data);
        if (!cancel) {
          setSuggestions(data);
          setOpen(true);
          if (!local) { setHighlight(0); setShown(40); }
        }
      } catch (err) {
        console.error("Medicine suggest failed:", err);
      }
    }, local ? 250 : 120);
    return () => { cancel = true; clearTimeout(t); };
  }, [value, returns]);

  useEffect(() => {
    const onClickOutside = (e) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target)) setOpen(false);
    };
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  const pick = (s) => {
    picked.current = s.name;
    onSelect(s);
    setOpen(false);
    // Suggestions found on this device have no MRP or packing: get them for the chosen medicine
    if (returns && onDetails && s.id) {
      const mine = loginNumber();
      api.get(`/medicines/${s.id}/return-details`, { timeout: 8000 })
        .then(({ data }) => { if (mine === loginNumber()) onDetails(s.name, data, s); })
        .catch((err) => console.error("MRP and packing not loaded:", err));
    }
  };

  // Next / Go / Enter on the keyboard: take the highlighted (or best) match from the list, so the
  // next box opens by itself. Nothing matches: it's a new name (onEnter).
  const enterNow = async () => {
    const typed = value.trim();
    const key = (returns ? "r:" : "") + typed.toLowerCase();
    const mine = loginNumber();
    let data = cached(key);
    if (!data) { const local = searchMedicines(typed); if (local && local.length) data = local; }
    if (!data) {
      try { data = (await api.get(`/medicines/suggest`, { params: { q: typed, ...(returns ? { returns: true } : {}) }, timeout: 5000, noRetry: true })).data; if (mine === loginNumber()) remember(key, data); }
      catch { data = []; }
      if (mine !== loginNumber()) return; // logged out or another login meanwhile: nothing is chosen or kept
    }
    if (data.length) pick(data[0]); else onEnter(typed);
  };

  const handleKey = (e) => {
    if (onEnter && e.key === "Enter" && !(open && suggestions[highlight])) {
      if (!value.trim() || (picked.current !== null && value === picked.current)) return;
      e.preventDefault();
      enterNow();
      return;
    }
    if (!open || suggestions.length === 0) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") keyMove.current = true;
    if (e.key === "ArrowDown") { e.preventDefault(); setHighlight((h) => Math.min(h + 1, suggestions.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setHighlight((h) => Math.max(h - 1, 0)); }
    else if (e.key === "Enter" && suggestions[highlight]) {
      e.preventDefault();
      markPicked(e);
      pick(suggestions[highlight]);
    } else if (e.key === "Escape") { e.preventDefault(); setOpen(false); } // first Esc only closes the list
  };

  return (
    <div ref={wrapRef} className="relative">
      <input
        data-testid={testid}
        autoFocus={autoFocus}
        type="text"
        enterKeyHint={enterKeyHint || (onEnter ? "next" : undefined)}
        data-step={step}
        value={value}
        onChange={(e) => onChange(capFirst(e.target.value))} // first letter capital on its own
        onFocus={() => { picked.current = null; if (value) setOpen(suggestions.length > 0); }} // back in the box (Esc/Backspace): Enter picks again
        onKeyDown={handleKey}
        placeholder={placeholder}
        className={`w-full bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E] ${
          compact ? "px-4 py-2.5 text-[0.9375rem] rounded-xl" : "px-5 py-4 text-lg rounded-2xl"
        }`}
        autoComplete="off"
      />
      {open && suggestions.length > 0 && (
        <ul
          ref={listRef}
          data-testid="suggestion-list"
          onScroll={(e) => {
            const el = e.currentTarget;
            if (shown < suggestions.length && el.scrollTop + el.clientHeight > el.scrollHeight - 300) setShown((n) => n + 60);
          }}
          className="absolute z-20 left-0 right-0 mt-2 max-h-80 overflow-y-auto rounded-2xl bg-white border border-[#D9E6E3] shadow-[0_10px_30px_rgba(74,93,78,0.12)]"
        >
          {suggestions.slice(0, Math.max(shown, highlight + 10)).map((s, i) => (
            <li
              key={s.id}
              data-testid={`suggestion-${s.id}`}
              className={`px-5 py-3 cursor-pointer flex items-baseline justify-between gap-4 border-b border-[#EAF3F1] last:border-b-0 ${
                i === highlight ? "bg-[#EAF3F1]" : "hover:bg-[#F5FAF9]"
              }`}
              onMouseDown={(e) => { e.preventDefault(); pick(s); }}
              onMouseEnter={() => setHighlight(i)}
            >
              <div className="min-w-0">
                <div className="font-medium text-[#1A2E2C]">{s.name}</div>
                {s.company && <div className="text-xs text-[#5B6F6B] mt-0.5">{s.company}</div>}
              </div>
              {(s.pack || s.last_mrp) && (
                <div className="shrink-0 text-right text-xs text-[#0F766E] leading-tight" data-testid={`suggestion-memory-${s.id}`}>
                  {s.pack && <div>Pack {s.pack}</div>}
                  {s.last_mrp && <div className="font-medium">MRP {s.last_mrp}</div>}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

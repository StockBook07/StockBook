import React, { startTransition, useEffect, useRef, useState } from "react";
import { Search, X } from "lucide-react";

/** A find box that stays smooth on big lists: the letters show at once, and the (heavy) list
 *  underneath is filtered as a background job that never holds up typing. */
export default function FindBox({ value, onChange, placeholder, testid, className = "", inputClassName = "", onKeyDown, onFocus, autoFocus, iconSize = 15, iconClassName = "left-3" }) {
  const [text, setText] = useState(value || "");
  const box = useRef(null);
  // Cleared or filled from outside (after jumping to an item, or from the one search box): show it too.
  // Not while typing here, so a late background update never overwrites newer letters.
  useEffect(() => { if (!value) setText(""); else if (document.activeElement !== box.current) setText(value); }, [value]);
  const set = (v) => { setText(v); startTransition(() => onChange(v)); };
  return (
    <div className={`relative ${className}`}>
      <Search size={iconSize} className={`absolute ${iconClassName} top-1/2 -translate-y-1/2 text-[#8BA09B] pointer-events-none`} />
      <input
        ref={box}
        data-testid={testid}
        value={text}
        autoFocus={autoFocus}
        onChange={(e) => set(e.target.value)}
        onFocus={onFocus}
        onKeyDown={(e) => { if (e.key === "Escape") set(""); onKeyDown && onKeyDown(e); }}
        placeholder={placeholder}
        className={inputClassName || "w-full pl-9 pr-8 py-2 rounded-full bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40"}
      />
      {text && (
        <button type="button" onClick={() => set("")} title="Clear" aria-label="Clear" className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]">
          <X size={13} />
        </button>
      )}
    </div>
  );
}

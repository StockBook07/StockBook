import React, { useEffect, useState } from "react";
import { TEXT_SIZES, getTextSize, setTextSize } from "../lib/textSize";

const LETTER = { s: "text-[0.75rem]", m: "text-[0.875rem]", l: "text-base", xl: "text-lg" };

/** A A A A: text size for this phone or computer only. */
export default function TextSizeSwitch({ className = "" }) {
  const [size, setSize] = useState(getTextSize);
  useEffect(() => {
    const on = () => setSize(getTextSize());
    window.addEventListener("stockbook-text-size", on);
    return () => window.removeEventListener("stockbook-text-size", on);
  }, []);
  return (
    <div role="radiogroup" aria-label="Text size" data-testid="text-size-switch"
      className={`inline-flex items-center gap-0.5 p-0.5 rounded-full border border-[#D9E6E3] bg-white ${className}`}>
      {TEXT_SIZES.map(({ id, label }) => {
        const on = size === id;
        return (
          <button key={id} type="button" role="radio" aria-checked={on} aria-label={label} title={label} data-testid={`text-size-${id}`} onClick={() => setTextSize(id)}
            className={`w-9 h-8 rounded-full font-semibold leading-none transition-colors ${LETTER[id]} ${on ? "bg-[#0F766E] text-white" : "text-[#5B6F6B] hover:bg-[#EAF3F1]"}`}>
            A
          </button>
        );
      })}
    </div>
  );
}

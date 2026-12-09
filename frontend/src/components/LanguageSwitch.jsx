import React from "react";
import { LANGS, getLang, setLang } from "../lib/lang";

/** English / हिन्दी, for this phone or computer only. */
export default function LanguageSwitch({ className = "" }) {
  const lang = getLang();
  return (
    <div role="radiogroup" aria-label="Language" data-testid="lang-switch" data-no-translate
      className={`inline-flex items-center gap-0.5 p-0.5 rounded-full border border-[#D9E6E3] bg-white ${className}`}>
      {LANGS.map(({ id, label }) => {
        const on = lang === id;
        return (
          <button key={id} type="button" role="radio" aria-checked={on} data-testid={`lang-${id}`} onClick={() => setLang(id)}
            className={`px-3 py-1 rounded-full text-xs transition-colors ${on ? "bg-[#0F766E] text-white" : "text-[#5B6F6B] hover:bg-[#EAF3F1]"}`}>
            {label}
          </button>
        );
      })}
    </div>
  );
}

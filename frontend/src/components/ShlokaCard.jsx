import React, { useState } from "react";
import { ChevronLeft, ChevronRight, ChevronDown, Share2 } from "lucide-react";
import { SHLOKAS, shlokaIndexFor } from "../lib/shlokas";
import { whatsappUrl, openExternal } from "../lib/device";

const OPEN_KEY = "stockbook-shloka-open";
const LANG_KEY = "stockbook-shloka-lang";
const read = (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };

const shareText = (s) => `${s.sa.join("\n")}\n\n${s.en}\n${s.hi}\n\n— Bhagavad Gita ${s.ref}`;

function Lotus({ className = "" }) {
  return (
    <svg viewBox="0 0 64 40" className={className} aria-hidden="true">
      <g fill="currentColor">
        <path d="M32 4c6 7 8 15 0 30C24 19 26 11 32 4z" opacity=".95" />
        <path d="M32 34C22 30 14 22 12 10c10 2 17 9 20 24z" opacity=".7" />
        <path d="M32 34c10-4 18-12 20-24-10 2-17 9-20 24z" opacity=".7" />
        <path d="M32 35C20 35 8 30 2 22c10-2 21 2 30 13z" opacity=".45" />
        <path d="M32 35c12 0 24-5 30-13-10-2-21 2-30 13z" opacity=".45" />
      </g>
    </svg>
  );
}

/**
 * "Shloka of the day" from the Bhagavad Gita, as a quote card.
 * variant: "card" (pages; can be folded to one line), "hero" (white text on the teal login panel),
 * "compact" (one short line, e.g. on the supplier desk).
 */
export default function ShlokaCard({ variant = "card", className = "" }) {
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(() => read(OPEN_KEY, "1") === "1");
  const [lang, setLang] = useState(() => read(LANG_KEY, "en"));
  const s = SHLOKAS[shlokaIndexFor(new Date(), offset)];
  const meaning = lang === "hi" ? s.hi : s.en;
  const setL = (l) => { setLang(l); write(LANG_KEY, l); };
  const toggle = () => { setOpen((o) => { write(OPEN_KEY, o ? "0" : "1"); return !o; }); };

  if (variant === "compact") {
    return (
      <div className={`flex items-start gap-2 ${className}`} data-testid="shloka-compact">
        <Lotus className="w-6 h-4 mt-1.5 text-[#C9822B] shrink-0" />
        <div className="min-w-0">
          <p className="font-sanskrit text-[15px] leading-snug text-[#3E4F4C]">{s.sa[0]}</p>
          <p className="font-quote italic text-[17px] leading-snug text-[#5B6F6B]">“{s.en}” <span className="not-italic text-xs text-[#7E928E] font-sans">— Gita {s.ref}</span></p>
        </div>
      </div>
    );
  }

  const hero = variant === "hero";
  const ink = hero ? "text-white" : "text-[#1A2E2C]";
  const soft = hero ? "text-white/75" : "text-[#5B6F6B]";
  const btn = hero ? "text-white/80 hover:bg-white/10" : "text-[#5B6F6B] hover:bg-white";

  const nav = (
    <div className="flex items-center gap-0.5 shrink-0">
      <button type="button" onClick={() => setOffset((o) => o - 1)} aria-label="Previous shloka" data-testid="shloka-prev" className={`p-1.5 rounded-full ${btn}`}><ChevronLeft size={16} /></button>
      <button type="button" onClick={() => setOffset((o) => o + 1)} aria-label="Next shloka" data-testid="shloka-next" className={`p-1.5 rounded-full ${btn}`}><ChevronRight size={16} /></button>
    </div>
  );

  if (!hero && !open) {
    return (
      <button type="button" onClick={toggle} data-testid="shloka-card"
        className={`w-full flex items-center gap-3 text-left rounded-2xl border border-[#D9E6E3] bg-gradient-to-r from-[#FFF7EC] via-white to-[#E3F4F0] px-4 py-2.5 ${className}`}>
        <Lotus className="w-7 h-5 text-[#C9822B] shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block text-[10px] uppercase tracking-[0.22em] text-[#9A6B1F]">Shloka of the day · Gita {s.ref}</span>
          <span className="block font-sanskrit text-[15px] text-[#3E4F4C] truncate">{s.sa[0]}</span>
        </span>
        <ChevronDown size={16} className="text-[#5B6F6B] shrink-0" />
      </button>
    );
  }

  return (
    <figure data-testid="shloka-card"
      className={`relative overflow-hidden rounded-3xl ${hero ? "bg-white/10 border border-white/20 backdrop-blur-sm" : "border border-[#EBDCC4] bg-gradient-to-br from-[#FFF7EC] via-white to-[#E3F4F0] shadow-[0_1px_2px_rgba(15,118,110,0.05)]"} px-5 py-4 sm:px-6 sm:py-5 ${className}`}>
      {/* big soft quote mark */}
      <span aria-hidden="true" className={`absolute -top-6 right-3 font-quote text-[120px] leading-none select-none ${hero ? "text-white/10" : "text-[#C9822B]/10"}`}>”</span>
      <div className="relative flex items-center gap-2">
        <Lotus className={`w-7 h-5 shrink-0 ${hero ? "text-[#FFD9A0]" : "text-[#C9822B]"}`} />
        <div className={`flex-1 min-w-0 text-[10px] sm:text-[11px] uppercase tracking-[0.22em] ${hero ? "text-[#FFE2B8]" : "text-[#9A6B1F]"}`}>Shloka of the day</div>
        {nav}
        {!hero && <button type="button" onClick={toggle} aria-label="Fold" data-testid="shloka-fold" className={`p-1.5 rounded-full ${btn}`}><ChevronDown size={16} className="rotate-180" /></button>}
      </div>
      <blockquote className="relative mt-3">
        <p className={`font-sanskrit text-lg sm:text-xl leading-relaxed ${ink}`} lang="sa" data-testid="shloka-sanskrit">
          {s.sa[0]}<br />{s.sa[1]}
        </p>
        <p className={`mt-3 font-quote italic text-xl sm:text-[22px] leading-snug ${hero ? "text-white/90" : "text-[#3E4F4C]"} ${lang === "hi" ? "font-sanskrit not-italic text-base sm:text-lg" : ""}`}
          lang={lang === "hi" ? "hi" : "en"} data-testid="shloka-meaning">
          “{meaning}”
        </p>
      </blockquote>
      <figcaption className="relative mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className={`text-sm font-medium ${soft}`}>— Bhagavad Gita {s.ref}</span>
        <span className="flex-1" />
        <span className={`inline-flex rounded-full p-0.5 text-xs ${hero ? "bg-white/10" : "bg-[#EAF3F1]"}`} role="group" aria-label="Meaning in">
          {[["en", "English"], ["hi", "हिंदी"]].map(([k, label]) => (
            <button key={k} type="button" onClick={() => setL(k)} aria-pressed={lang === k} data-testid={`shloka-lang-${k}`}
              className={`px-2.5 py-1 rounded-full ${lang === k ? (hero ? "bg-white text-[#0F766E]" : "bg-white text-[#0F766E] shadow-sm") : soft}`}>{label}</button>
          ))}
        </span>
        <button type="button" onClick={() => openExternal(whatsappUrl("", shareText(s)))} data-testid="shloka-share"
          aria-label="Share on WhatsApp" className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-xs ${hero ? "text-white/85 hover:bg-white/10" : "text-[#0F766E] hover:bg-white"}`}>
          <Share2 size={13} /> <span className="hidden sm:inline">Share</span>
        </button>
      </figcaption>
    </figure>
  );
}

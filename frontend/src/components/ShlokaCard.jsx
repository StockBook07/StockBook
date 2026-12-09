import React, { useState } from "react";
import { ChevronLeft, ChevronRight, ChevronDown, Share2, ImageDown, Bell, BellOff, HeartPulse, Sprout } from "lucide-react";
import { toast } from "sonner";
import { shlokaFor, thoughtFor, tipFor } from "../lib/shlokas";
import { whatsappUrl, openExternal } from "../lib/device";
import { useDaily, quoteStyleOf } from "../lib/daily";
import { dailyImage, shareImage } from "../lib/shareImage";
import { morningAvailable, morningOn, setMorningOn, MORNING_HOUR } from "../lib/morning";

const OPEN_KEY = "stockbook-shloka-open-v2"; // starts folded to one line (work pages stay calm)
const LANG_KEY = "stockbook-shloka-lang";
const read = (k, d) => { try { return localStorage.getItem(k) || d; } catch { return d; } };
const write = (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } };

const shareText = (s, t, shop) => `${s.sa.join("\n")}\n\n“${s.en}”\n“${s.hi}”\n— Bhagavad Gita ${s.ref}\n\n♥ Health tip: ${t.en}\n${t.hi}` + (shop ? `\n\n— ${shop}` : "");

export function Lotus({ className = "" }) {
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
 * "Shloka of the day" from the Bhagavad Gita + "Health tip of the day", as a quote card.
 * variant: "card" (pages; can be folded to one line), "hero" (white text on the teal login panel),
 * "compact" (one short line, e.g. on the supplier desk).
 */
export default function ShlokaCard({ variant = "card", className = "" }) {
  const daily = useDaily();
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(() => read(OPEN_KEY, "0") === "1");
  const [lang, setLang] = useState(() => read(LANG_KEY, "en"));
  const [bell, setBell] = useState(morningOn);
  const [making, setMaking] = useState(false);
  const now = new Date();
  const s = shlokaFor(now, offset);
  const t = tipFor(now, offset);
  const meaning = lang === "hi" ? s.hi : s.en;
  const setL = (l) => { setLang(l); write(LANG_KEY, l); };
  const toggle = () => { setOpen((o) => { write(OPEN_KEY, o ? "0" : "1"); return !o; }); };
  const toggleBell = () => {
    const on = !bell; setBell(on); setMorningOn(on);
    toast.success(on ? `Morning note on this phone: every day at ${MORNING_HOUR}:00 AM` : "Morning note off on this phone");
  };
  const style = quoteStyleOf(daily);
  const picture = async () => {
    setMaking(true);
    try {
      const blob = await dailyImage({ shloka: s, tip: t, lang, shopName: daily.shop_name });
      const how = await shareImage(blob, `shloka-${s.ref.replace(".", "-")}.png`, `Bhagavad Gita ${s.ref}`);
      if (how === "saved") toast.success("Picture saved — share it on WhatsApp status");
    } catch { toast.error("Couldn't make the picture"); }
    finally { setMaking(false); }
  };

  if (style === "off") return null;
  if (style === "thoughts") {
    return <ThoughtCard variant={variant} className={className} offset={offset} setOffset={setOffset}
      open={open} toggle={toggle} bell={bell} toggleBell={toggleBell} shopName={daily.shop_name} />;
  }

  if (variant === "compact") {
    return (
      <div className={`flex items-start gap-2 ${className}`} data-testid="shloka-compact">
        <Lotus className="w-6 h-4 mt-1.5 text-[#C9822B] shrink-0" />
        <div className="min-w-0">
          <p className="font-sanskrit text-[0.9375rem] leading-snug text-[#3E4F4C]">{s.sa[0]}</p>
          <p className="font-quote italic text-[1.0625rem] leading-snug text-[#5B6F6B]">“{s.en}” <span className="not-italic text-xs text-[#7E928E] font-sans">— Gita {s.ref}</span></p>
        </div>
      </div>
    );
  }

  const hero = variant === "hero";
  const ink = hero ? "text-white" : "text-[#1A2E2C]";
  const soft = hero ? "text-white/75" : "text-[#5B6F6B]";
  const btn = hero ? "text-white/80 hover:bg-white/10" : "text-[#5B6F6B] hover:bg-white";

  if (!hero && !open) {
    return (
      <button type="button" onClick={toggle} data-testid="shloka-card"
        className={`w-full flex items-center gap-3 text-left rounded-2xl border border-[#D9E6E3] bg-gradient-to-r from-[#FFF7EC] via-white to-[#E3F4F0] px-4 py-2.5 ${className}`}>
        <Lotus className="w-7 h-5 text-[#C9822B] shrink-0 anim-breathe" />
        <span className="min-w-0 flex-1">
          <span className="block text-[0.625rem] uppercase tracking-[0.22em] text-[#9A6B1F]">Shloka of the day · Gita {s.ref}</span>
          <span className="block font-sanskrit text-[0.9375rem] text-[#3E4F4C] truncate">{s.sa[0]}</span>
        </span>
        <ChevronDown size={16} className="text-[#5B6F6B] shrink-0" />
      </button>
    );
  }

  return (
    <figure data-testid="shloka-card"
      className={`anim-rise relative overflow-hidden rounded-3xl ${hero ? "bg-white/10 border border-white/20 backdrop-blur-sm" : "border border-[#EBDCC4] bg-gradient-to-br from-[#FFF7EC] via-white to-[#E3F4F0] shadow-[0_1px_2px_rgba(15,118,110,0.05)]"} px-5 py-4 sm:px-6 sm:py-5 ${className}`}>
      <span aria-hidden="true" className={`absolute -top-6 right-3 font-quote text-[120px] leading-none select-none ${hero ? "text-white/10" : "text-[#C9822B]/10"}`}>”</span>
      <div className="relative flex items-center gap-1.5">
        <Lotus className={`w-7 h-5 shrink-0 anim-breathe ${hero ? "text-[#FFD9A0]" : "text-[#C9822B]"}`} />
        <div className={`flex-1 min-w-0 text-[0.625rem] sm:text-[0.6875rem] uppercase tracking-[0.22em] ${hero ? "text-[#FFE2B8]" : "text-[#9A6B1F]"}`}>Shloka of the day</div>
        <button type="button" onClick={() => setOffset((o) => o - 1)} aria-label="Previous shloka" data-testid="shloka-prev" className={`p-1.5 rounded-full ${btn}`}><ChevronLeft size={16} /></button>
        <button type="button" onClick={() => setOffset((o) => o + 1)} aria-label="Next shloka" data-testid="shloka-next" className={`p-1.5 rounded-full ${btn}`}><ChevronRight size={16} /></button>
        {!hero && morningAvailable() && (
          <button type="button" onClick={toggleBell} aria-label={bell ? "Turn off the morning shloka" : "Turn on the morning shloka"} title={`Morning shloka at ${MORNING_HOUR}:00 AM`}
            data-testid="shloka-bell" className={`p-1.5 rounded-full ${btn} ${bell ? "!text-[#C9822B]" : ""}`}>{bell ? <Bell size={16} /> : <BellOff size={16} />}</button>
        )}
        {!hero && <button type="button" onClick={toggle} aria-label="Fold" data-testid="shloka-fold" className={`p-1.5 rounded-full ${btn}`}><ChevronDown size={16} className="rotate-180" /></button>}
      </div>
      <blockquote className="relative mt-3">
        <p className={`anim-fade font-sanskrit text-lg sm:text-xl leading-relaxed ${ink}`} lang="sa" data-testid="shloka-sanskrit" key={s.ref}>
          {s.sa[0]}<br />{s.sa[1]}
        </p>
        <p className={`anim-fade mt-3 ${lang === "hi" ? "font-sanskrit text-base sm:text-lg" : "font-quote italic text-xl sm:text-[1.375rem]"} leading-snug ${hero ? "text-white/90" : "text-[#3E4F4C]"}`}
          lang={lang === "hi" ? "hi" : "en"} data-testid="shloka-meaning" key={`${s.ref}-${lang}`}>
          “{meaning}”
        </p>
      </blockquote>
      <figcaption className="relative mt-3 flex flex-wrap items-center gap-x-2 gap-y-2">
        <span className={`text-sm font-medium ${soft}`}>— Bhagavad Gita {s.ref}</span>
        <span className="flex-1" />
        <span className={`inline-flex rounded-full p-0.5 text-xs ${hero ? "bg-white/10" : "bg-[#EAF3F1]"}`} role="group" aria-label="Meaning in">
          {[["en", "English"], ["hi", "हिंदी"]].map(([k, label]) => (
            <button key={k} type="button" onClick={() => setL(k)} aria-pressed={lang === k} data-testid={`shloka-lang-${k}`}
              className={`px-2.5 py-1 rounded-full ${lang === k ? "bg-white text-[#0F766E] shadow-sm" : soft}`}>{label}</button>
          ))}
        </span>
      </figcaption>
      {!hero && (
        <div className="relative mt-4 pt-3 border-t border-[#EBDCC4]/70 flex items-start gap-2.5" data-testid="health-tip">
          <span className="mt-0.5 w-7 h-7 rounded-full bg-[#E3F4F0] text-[#0F766E] flex items-center justify-center shrink-0"><HeartPulse size={15} /></span>
          <div className="min-w-0 flex-1">
            <div className="text-[0.625rem] sm:text-[0.6875rem] uppercase tracking-[0.22em] text-[#0F766E]">Health tip of the day</div>
            <p className={`mt-0.5 text-[0.9375rem] leading-snug text-[#1A2E2C] ${lang === "hi" ? "font-sanskrit" : ""}`} data-testid="health-tip-text">{lang === "hi" ? t.hi : t.en}</p>
          </div>
        </div>
      )}
      <div className="relative mt-3 flex flex-wrap items-center justify-end gap-1.5">
        <button type="button" onClick={picture} disabled={making} data-testid="shloka-picture"
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium disabled:opacity-50 ${hero ? "bg-white/15 text-white hover:bg-white/25" : "bg-[#0F766E] text-white hover:bg-[#115E59]"}`}>
          <ImageDown size={14} /> {making ? "Making…" : "Picture for status"}
        </button>
        <button type="button" onClick={() => openExternal(whatsappUrl("", shareText(s, t, daily.shop_name)))} data-testid="shloka-share" aria-label="Share on WhatsApp"
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs ${hero ? "text-white/85 hover:bg-white/10" : "text-[#0F766E] border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1]"}`}>
          <Share2 size={13} /> Share text
        </button>
      </div>
    </figure>
  );
}

/** The same card for shops that chose "Thought of the day": a good thought for everyone + the health tip (English). */
function ThoughtCard({ variant, className, offset, setOffset, open, toggle, bell, toggleBell, shopName }) {
  const [making, setMaking] = useState(false);
  const now = new Date();
  const th = thoughtFor(now, offset);
  const t = tipFor(now, offset);
  if (!th) return null;
  const text = `“${th.en}”\n\n♥ Health tip: ${t.en}` + (shopName ? `\n\n— ${shopName}` : "");
  const picture = async () => {
    setMaking(true);
    try {
      const blob = await dailyImage({ thought: th, tip: t, shopName });
      const how = await shareImage(blob, "thought-of-the-day.png", "Thought of the day");
      if (how === "saved") toast.success("Picture saved — share it on WhatsApp status");
    } catch { toast.error("Couldn't make the picture"); }
    finally { setMaking(false); }
  };
  if (variant === "compact") {
    return (
      <p className={`font-quote italic text-[1.0625rem] leading-snug text-[#5B6F6B] ${className}`} data-testid="thought-compact">“{th.en}”</p>
    );
  }
  const hero = variant === "hero";
  const btn = hero ? "text-white/80 hover:bg-white/10" : "text-[#5B6F6B] hover:bg-white";
  if (!hero && !open) {
    return (
      <button type="button" onClick={toggle} data-testid="shloka-card"
        className={`w-full flex items-center gap-3 text-left rounded-2xl border border-[#D9E6E3] bg-gradient-to-r from-[#F1F8F6] via-white to-[#E3F4F0] px-4 py-2.5 ${className}`}>
        <Sprout className="w-5 h-5 text-[#0F766E] shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block text-[0.625rem] uppercase tracking-[0.22em] text-[#0F766E]">Thought of the day</span>
          <span className="block text-[0.9375rem] text-[#3E4F4C] truncate">{th.en}</span>
        </span>
        <ChevronDown size={16} className="text-[#5B6F6B] shrink-0" />
      </button>
    );
  }
  return (
    <figure data-testid="shloka-card"
      className={`anim-rise relative overflow-hidden rounded-3xl ${hero ? "bg-white/10 border border-white/20 backdrop-blur-sm" : "border border-[#D9E6E3] bg-gradient-to-br from-[#F1F8F6] via-white to-[#E3F4F0]"} px-5 py-4 sm:px-6 sm:py-5 ${className}`}>
      <div className="relative flex items-center gap-1.5">
        <Sprout className={`w-5 h-5 shrink-0 ${hero ? "text-[#BFF0E4]" : "text-[#0F766E]"}`} />
        <div className={`flex-1 min-w-0 text-[0.625rem] sm:text-[0.6875rem] uppercase tracking-[0.22em] ${hero ? "text-[#BFF0E4]" : "text-[#0F766E]"}`}>Thought of the day</div>
        <button type="button" onClick={() => setOffset((o) => o - 1)} aria-label="Previous thought" data-testid="shloka-prev" className={`p-1.5 rounded-full ${btn}`}><ChevronLeft size={16} /></button>
        <button type="button" onClick={() => setOffset((o) => o + 1)} aria-label="Next thought" data-testid="shloka-next" className={`p-1.5 rounded-full ${btn}`}><ChevronRight size={16} /></button>
        {!hero && morningAvailable() && (
          <button type="button" onClick={toggleBell} aria-label={bell ? "Turn off the morning note" : "Turn on the morning note"} title={`Morning note at ${MORNING_HOUR}:00 AM`}
            data-testid="shloka-bell" className={`p-1.5 rounded-full ${btn} ${bell ? "!text-[#0F766E]" : ""}`}>{bell ? <Bell size={16} /> : <BellOff size={16} />}</button>
        )}
        {!hero && <button type="button" onClick={toggle} aria-label="Fold" data-testid="shloka-fold" className={`p-1.5 rounded-full ${btn}`}><ChevronDown size={16} className="rotate-180" /></button>}
      </div>
      <blockquote className="relative mt-3">
        <p className={`anim-fade font-quote italic text-xl sm:text-[1.375rem] leading-snug ${hero ? "text-white" : "text-[#1A2E2C]"}`} data-testid="thought-text" key={th.en}>“{th.en}”</p>
      </blockquote>
      {!hero && (
        <div className="relative mt-4 pt-3 border-t border-[#D9E6E3] flex items-start gap-2.5" data-testid="health-tip">
          <span className="mt-0.5 w-7 h-7 rounded-full bg-[#E3F4F0] text-[#0F766E] flex items-center justify-center shrink-0"><HeartPulse size={15} /></span>
          <div className="min-w-0 flex-1">
            <div className="text-[0.625rem] sm:text-[0.6875rem] uppercase tracking-[0.22em] text-[#0F766E]">Health tip of the day</div>
            <p className="mt-0.5 text-[0.9375rem] leading-snug text-[#1A2E2C]" data-testid="health-tip-text">{t.en}</p>
          </div>
        </div>
      )}
      <div className="relative mt-3 flex flex-wrap items-center justify-end gap-1.5">
        <button type="button" onClick={picture} disabled={making} data-testid="shloka-picture"
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium disabled:opacity-50 ${hero ? "bg-white/15 text-white hover:bg-white/25" : "bg-[#0F766E] text-white hover:bg-[#115E59]"}`}>
          <ImageDown size={14} /> {making ? "Making…" : "Picture for status"}
        </button>
        <button type="button" onClick={() => openExternal(whatsappUrl("", text))} data-testid="shloka-share" aria-label="Share on WhatsApp"
          className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs ${hero ? "text-white/85 hover:bg-white/10" : "text-[#0F766E] border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1]"}`}>
          <Share2 size={13} /> Share text
        </button>
      </div>
    </figure>
  );
}

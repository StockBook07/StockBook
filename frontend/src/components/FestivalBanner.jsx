import React, { useState } from "react";
import { X, ImageDown, Share2 } from "lucide-react";
import { toast } from "sonner";
import { festivalFor, shlokaFor, localIso } from "../lib/shlokas";
import { useDaily, festivalsOf, dailyNow, quoteStyleOf } from "../lib/daily";
import { themeOf } from "../lib/festivalThemes";
import { festivalImage, shareImage } from "../lib/shareImage";
import { whatsappUrl, openExternal } from "../lib/device";

const HIDE_KEY = "stockbook-festival-hidden";
const DECO = { diya: "🪔", colours: "🎨", chakra: "🇮🇳", flute: "🦚", moon: "🌙", stars: "✨", lotus: "🪷", plus: "💚", kites: "🪁", confetti: "🎉" };

export const festivalTitle = (f) => (/^happy\b/i.test(f.name) ? f.name : `Happy ${f.name}!`);

/** Make and share the greeting picture for a festival (also used by the Settings list). */
export async function shareFestivalPicture(festival, shopName) {
  try {
    const blob = await festivalImage({ festival, shopName, shloka: quoteStyleOf(dailyNow()) === "gita" ? shlokaFor() : null });
    const name = `${festival.name.toLowerCase().replace(/[^a-z0-9]+/g, "-")}.png`;
    const how = await shareImage(blob, name, festivalTitle(festival));
    if (how === "saved") toast.success("Picture saved — share it on WhatsApp status");
  } catch { toast.error("Couldn't make the picture"); }
}

/** A coloured greeting strip on festival days (and health days like World Pharmacist Day). */
export default function FestivalBanner({ className = "", date }) {
  const daily = useDaily();
  const today = localIso(date || new Date());
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(HIDE_KEY) === today; } catch { return false; } });
  const [making, setMaking] = useState(false);
  const f = festivalFor(date || new Date(), festivalsOf(daily));
  if (!f || hidden) return null;
  const t = themeOf(f.theme);
  const bg = t.via ? `linear-gradient(100deg, ${t.from}, ${t.via} 55%, ${t.to})` : `linear-gradient(100deg, ${t.from}, ${t.to})`;
  const hide = () => { try { localStorage.setItem(HIDE_KEY, today); } catch { /* private mode */ } setHidden(true); };
  const picture = async () => { setMaking(true); await shareFestivalPicture(f, daily.shop_name); setMaking(false); };
  const text = `${festivalTitle(f)}\n${f.greeting || ""}`.trim() + (daily.shop_name ? `\n\n— ${daily.shop_name}` : "");
  const btn = t.light ? "bg-white/70 hover:bg-white" : "bg-white/15 hover:bg-white/25";

  return (
    <div role="note" data-testid="festival-banner" className={`anim-rise relative overflow-hidden rounded-2xl px-4 py-3 sm:px-5 sm:py-3.5 shadow-sm ${className}`}
      style={{ background: bg, color: t.text }}>
      <span aria-hidden="true" className="anim-glint" />
      <span aria-hidden="true" className="absolute -right-2 -top-3 text-[64px] opacity-20 select-none anim-float-small">{DECO[t.deco] || "🎉"}</span>
      <div className="relative flex flex-wrap items-center gap-x-3 gap-y-2 pr-7">
        <span aria-hidden="true" className={`text-3xl leading-none inline-block anim-float-small ${t.deco === "diya" ? "anim-flicker" : ""}`}>{DECO[t.deco] || "🎉"}</span>
        <div className="min-w-0 flex-1 basis-56">
          <div className="font-serif text-lg sm:text-xl leading-tight" style={{ color: t.text }} data-testid="festival-title">{festivalTitle(f)}</div>
          {f.greeting && <div className="text-sm opacity-90 leading-snug">{f.greeting}</div>}
        </div>
        <div className="flex items-center gap-1.5">
          <button type="button" onClick={picture} disabled={making} data-testid="festival-picture"
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium disabled:opacity-50 ${btn}`} style={{ color: t.light ? t.accent : t.text }}>
            <ImageDown size={14} /> {making ? "Making…" : "Greeting picture"}
          </button>
          <button type="button" onClick={() => openExternal(whatsappUrl("", text))} aria-label="Share greeting on WhatsApp" data-testid="festival-share"
            className={`p-2 rounded-full ${btn}`} style={{ color: t.light ? t.accent : t.text }}><Share2 size={14} /></button>
        </div>
      </div>
      <button type="button" onClick={hide} aria-label="Hide for today" data-testid="festival-hide"
        className="absolute right-2 top-2 p-1 rounded-full opacity-70 hover:opacity-100"><X size={16} /></button>
    </div>
  );
}

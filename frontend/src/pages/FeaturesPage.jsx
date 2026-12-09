import React, { useState } from "react";
import { Link } from "react-router-dom";
import { toast } from "sonner";
import { Check, Download, Share2, Phone, ArrowRight, Loader2 } from "lucide-react";
import { LogoMark } from "../components/Logo";
import { useAppFeatures, GROUP_ICONS, shareBrochure, downloadBrochure } from "../lib/appFeatures";

/** Public page (no login): what Stockbook can do — to show other pharmacists. Same list as Settings → Features. */
export default function FeaturesPage() {
  const { data, failed } = useAppFeatures();
  const [busy, setBusy] = useState("");

  const run = async (what, fn) => {
    setBusy(what);
    try { await fn(); } catch { toast.error("Couldn't get the PDF. Check the internet and try again."); }
    setBusy("");
  };

  if (!data) {
    return (
      <div className="min-h-screen grid place-items-center bg-[#F5FAF9] text-[#5B6F6B] text-sm">
        {failed ? "Couldn't load. Check the internet and reload." : <Loader2 className="animate-spin" />}
      </div>
    );
  }
  const phone = (data.contact.match(/\+?\d[\d\s-]{8,}\d/) || [""])[0].replace(/[\s-]/g, "");

  return (
    <div className="min-h-screen bg-[#F5FAF9] text-[#1A2E2C]" data-testid="features-page">
      <header className="relative overflow-hidden bg-gradient-to-br from-[#0F766E] to-[#0B5F58] text-white">
        <div className="absolute -right-16 -top-16 w-64 h-64 rounded-full bg-white/5" aria-hidden />
        <div className="absolute right-24 bottom-[-5rem] w-48 h-48 rounded-full bg-white/5" aria-hidden />
        <div className="relative max-w-4xl mx-auto px-5 sm:px-8 pt-10 pb-12 anim-rise">
          <div className="flex items-center gap-3">
            <LogoMark size={44} />
            <div className="leading-none">
              <span className="font-serif text-3xl sm:text-4xl">{data.name}</span>
              {data.subtitle && <p className="mt-1.5 text-[0.6875rem] uppercase tracking-[0.25em] text-[#BFE5DF]">{data.subtitle}</p>}
            </div>
          </div>
          <h1 className="mt-6 text-2xl sm:text-4xl font-semibold leading-tight max-w-2xl">{data.tagline}</h1>
          <p className="mt-3 text-[#D7F0EC] max-w-2xl text-[0.9375rem] sm:text-base leading-relaxed">{data.intro}</p>
          <div className="mt-6 flex flex-wrap gap-2 print:hidden">
            <button type="button" onClick={() => run("dl", downloadBrochure)} data-testid="features-download"
              className="pill-btn inline-flex items-center gap-2 px-4 py-2.5 bg-white text-[#0F766E] text-sm font-semibold">
              {busy === "dl" ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />} Download PDF
            </button>
            <button type="button" onClick={() => run("share", () => shareBrochure(`${data.name} — ${data.tagline}`))} data-testid="features-share"
              className="pill-btn inline-flex items-center gap-2 px-4 py-2.5 border border-white/40 text-sm font-semibold hover:bg-white/10">
              {busy === "share" ? <Loader2 size={16} className="animate-spin" /> : <Share2 size={16} />} Share
            </button>
          </div>
        </div>
      </header>

      <main className="max-w-4xl mx-auto px-5 sm:px-8">
        <section className="relative z-10 -mt-6 grid gap-3 sm:grid-cols-3">
          {data.highlights.map((h, i) => (
            <div key={h.title} className="anim-rise rounded-2xl bg-white border border-[#D9E6E3] p-5 shadow-sm" style={{ animationDelay: `${80 + i * 70}ms` }}>
              <div className="w-8 h-1.5 rounded-full bg-[#0F766E]" />
              <h2 className="mt-3 font-semibold text-[1.0625rem]">{h.title}</h2>
              <p className="mt-1 text-sm text-[#5B6F6B] leading-relaxed">{h.text}</p>
            </div>
          ))}
        </section>

        <div className="mt-10 flex items-baseline justify-between gap-3">
          <h2 className="font-serif text-2xl sm:text-3xl">Everything inside</h2>
          <span className="text-sm text-[#5B6F6B]">{data.count} features</span>
        </div>

        <section className="mt-4 sm:columns-2 gap-4">
          {data.groups.map((g) => {
            const Icon = GROUP_ICONS[g.icon] || Check;
            return (
              <article key={g.id} className="anim-rise break-inside-avoid mb-4 rounded-2xl bg-white border border-[#D9E6E3] p-5" data-testid={`features-group-${g.id}`}>
                <div className="flex items-center gap-3">
                  <span className="w-10 h-10 rounded-xl bg-[#EAF3F1] text-[#0F766E] grid place-items-center shrink-0"><Icon size={20} /></span>
                  <div>
                    <h3 className="font-semibold text-[1.0625rem] leading-tight">{g.title}</h3>
                    {g.lead && <p className="text-xs text-[#5B6F6B] mt-0.5">{g.lead}</p>}
                  </div>
                </div>
                <ul className="mt-4 space-y-3">
                  {g.items.map((it) => (
                    <li key={it.title} className="flex gap-2.5">
                      <Check size={16} className="text-[#0F766E] mt-0.5 shrink-0" />
                      <div>
                        <p className="text-[0.9375rem] font-medium leading-snug">
                          {it.title}
                          {it.new && <span className="ml-2 align-middle text-[0.625rem] font-bold tracking-wide text-[#B45309] bg-[#FEF3C7] rounded-full px-1.5 py-0.5">NEW</span>}
                        </p>
                        <p className="text-sm text-[#5B6F6B] leading-relaxed">{it.text}</p>
                      </div>
                    </li>
                  ))}
                </ul>
              </article>
            );
          })}
        </section>

        {(data.reviews || []).length > 0 && (
          <section className="mt-6" data-testid="features-reviews">
            <h2 className="font-serif text-2xl sm:text-3xl mb-3">What shop owners say</h2>
            <div className="grid gap-3 sm:grid-cols-2">
              {data.reviews.map((r, i) => (
                <figure key={i} className="rounded-2xl bg-white border border-[#D9E6E3] p-5">
                  <blockquote className="font-quote italic text-xl leading-snug text-[#1A2E2C]">“{r.text}”</blockquote>
                  {(r.name || r.shop || r.city) && (
                    <figcaption className="mt-3 text-sm text-[#5B6F6B]">— {[r.name, r.shop, r.city].filter(Boolean).join(", ")}</figcaption>
                  )}
                </figure>
              ))}
            </div>
          </section>
        )}

        <section className="mt-4 mb-10 rounded-3xl bg-[#0F766E] text-white p-6 sm:p-8">
          <h2 className="font-serif text-2xl sm:text-3xl">{data.closing.title}</h2>
          <p className="mt-2 text-[#D7F0EC]">{data.closing.text}</p>
          {data.contact && (
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <span className="font-semibold">{data.contact}</span>
              {phone && (
                <a href={`tel:${phone}`} className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-white text-[#0F766E] text-sm font-semibold print:hidden">
                  <Phone size={15} /> Call
                </a>
              )}
            </div>
          )}
        </section>

        <p className="pb-8 text-center text-xs text-[#5B6F6B] print:hidden">
          Already using {data.name}? <Link to="/login" className="text-[#0F766E] font-medium inline-flex items-center gap-1">Log in <ArrowRight size={12} /></Link>
          <span className="mx-2">·</span><Link to="/privacy" className="text-[#0F766E]" data-testid="features-privacy">Your data is yours</Link>
        </p>
      </main>
    </div>
  );
}

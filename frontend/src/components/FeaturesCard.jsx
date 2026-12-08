import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Check, Download, ExternalLink, Gift, Loader2, MessageCircle, Share2 } from "lucide-react";
import SettingsSection from "./SettingsSection";
import { api, formatApiError } from "../lib/api";
import { openExternal } from "../lib/device";
import { useAppFeatures, GROUP_ICONS, shareBrochure, downloadBrochure, shareFeaturesLink, featuresLink } from "../lib/appFeatures";

/** Settings → Features: everything Stockbook can do, to show or send to another pharmacist (page, PDF or link). */
export default function FeaturesCard({ className = "mt-3" }) {
  const { data, failed, setContact } = useAppFeatures();
  const [busy, setBusy] = useState("");
  const [contact, setContactText] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (data) setContactText(data.contact || ""); }, [data?.contact]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = async (what, fn) => {
    setBusy(what);
    try { await fn(); } catch { toast.error("Couldn't get the PDF. Check the internet and try again."); }
    setBusy("");
  };
  const saveContact = async () => {
    setSaving(true);
    try {
      const { data: r } = await api.put("/app-features/contact", { contact });
      setContact(r.contact);
      toast.success(r.contact ? "Saved — it shows at the bottom of the page and the PDF" : "Contact removed");
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Couldn't save");
    }
    setSaving(false);
  };

  const btn = "pill-btn inline-flex items-center gap-1.5 px-3.5 py-2 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]";
  const newOnes = data ? data.groups.flatMap((g) => g.items.filter((i) => i.new)) : [];

  return (
    <SettingsSection id="features-card" className={className} icon={Gift} title="Features"
      keywords="features brochure share pdf what can app do list sell show pharmacist retailer demo"
      desc={data ? `${data.count} features — show or send them to another pharmacist.` : "Everything Stockbook can do."}>
      {!data ? (
        <p className="mt-3 text-sm text-[#5B6F6B]">{failed ? "Couldn't load the list. Check the internet." : "Loading…"}</p>
      ) : (
        <div className="mt-3" data-testid="features-card-body">
          <p className="text-sm text-[#5B6F6B]">
            A clean page and a 2-page PDF that explain Stockbook in simple words. The page opens without a login, so anyone can see it.
          </p>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className={`${btn} bg-[#0F766E] text-white border-[#0F766E] hover:bg-[#0B5F58]`} onClick={() => openExternal(featuresLink())} data-testid="features-open">
              <ExternalLink size={15} /> Open page
            </button>
            <button type="button" className={btn} onClick={() => run("share", () => shareBrochure(`${data.name} — ${data.tagline}`))} data-testid="features-share-pdf">
              {busy === "share" ? <Loader2 size={15} className="animate-spin" /> : <Share2 size={15} />} Share PDF
            </button>
            <button type="button" className={btn} onClick={() => run("dl", downloadBrochure)} data-testid="features-download-pdf">
              {busy === "dl" ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} Download PDF
            </button>
            <button type="button" className={btn} onClick={() => shareFeaturesLink(data)} data-testid="features-share-link">
              <MessageCircle size={15} /> Send link on WhatsApp
            </button>
          </div>

          <label className="block mt-4 text-sm font-medium text-[#1A2E2C]" htmlFor="brochure-contact">Your name and phone (printed at the bottom)</label>
          <div className="mt-1.5 flex gap-2">
            <input id="brochure-contact" value={contact} onChange={(e) => setContactText(e.target.value)} maxLength={110}
              onKeyDown={(e) => { if (e.key === "Enter") saveContact(); }} placeholder="e.g. Your name · 98xxxxxxxx" data-testid="features-contact"
              className="flex-1 min-w-0 px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-base focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
            <button type="button" onClick={saveContact} disabled={saving || contact.trim() === (data.contact || "")} data-testid="features-contact-save"
              className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40">{saving ? "Saving…" : "Save"}</button>
          </div>

          {newOnes.length > 0 && (
            <p className="mt-4 text-sm"><span className="text-[10px] font-bold tracking-wide text-[#B45309] bg-[#FEF3C7] rounded-full px-1.5 py-0.5 mr-1.5">NEW</span>
              {newOnes.map((i) => i.title).join(", ")}</p>
          )}

          <div className="mt-4 space-y-3">
            {data.groups.map((g) => {
              const Icon = GROUP_ICONS[g.icon] || Check;
              return (
                <div key={g.id} className="rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-3.5">
                  <p className="flex items-center gap-2 font-semibold text-[15px] text-[#1A2E2C]">
                    <span className="w-7 h-7 rounded-lg bg-white text-[#0F766E] grid place-items-center"><Icon size={15} /></span>
                    {g.title}
                    <span className="ml-auto text-xs font-normal text-[#5B6F6B]">{g.items.length}</span>
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    {g.items.map((it) => (
                      <li key={it.title} className="flex gap-2 text-sm">
                        <Check size={14} className="text-[#0F766E] mt-0.5 shrink-0" />
                        <span><span className="font-medium text-[#1A2E2C]">{it.title}</span>
                          {it.new && <span className="ml-1.5 text-[9px] font-bold text-[#B45309] bg-[#FEF3C7] rounded-full px-1.5 py-0.5 align-middle">NEW</span>}
                          <span className="text-[#5B6F6B]"> — {it.text}</span></span>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
          <p className="mt-3 text-xs text-[#5B6F6B]">This list grows by itself whenever a new feature is added to Stockbook.</p>
        </div>
      )}
    </SettingsSection>
  );
}

import React, { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Loader2, MessageCircle, Phone, Plus, RefreshCw, Trash2 } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { contactPhone, contactWhatsapp } from "../lib/appFeatures";
import { onReturn } from "../lib/master";
import { whatsappUrl, openExternal } from "../lib/device";
import { askConfirm } from "./ConfirmDialog";

const when = (iso) => new Date(iso).toLocaleString([], { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

/** Stockbook Master → Feedback: what shops wrote, and the name/phone and reviews that every shop sees but can't change. */
export default function FeedbackPanel({ onSeen }) {
  const [d, setD] = useState(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const loading = useRef(false);
  const fresh = useRef(new Set()); // the "NEW" marks stay on this screen until it is opened again
  const load = useCallback(async () => {
    if (loading.current) return;
    loading.current = true;
    setBusy(true);
    setFailed(false);
    try {
      const { data } = await api.get("/master/feedback");
      const unread = data.items.filter((f) => !f.read_at);
      unread.forEach((f) => fresh.current.add(f.id));
      setD(data);
      if (unread.length) {
        const { data: r } = await api.post("/master/feedback/read", { up_to: data.items[0].id });
        onSeen(r.unread);
      }
    } catch { setFailed(true); }
    loading.current = false;
    setBusy(false);
  }, [onSeen]);
  useEffect(() => { load(); return onReturn(load); }, [load]);

  const remove = async (f) => {
    if (!(await askConfirm(`Delete the feedback from ${f.shop}? It can't be brought back.`))) return;
    try {
      await api.delete(`/master/feedback/${f.id}`);
      setD((old) => ({ ...old, items: old.items.filter((x) => x.id !== f.id) }));
      toast.success("Feedback deleted");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
  };

  if (!d) {
    return failed
      ? <p className="text-sm text-[#5C5A7A]">Couldn't load. Check the internet. <button type="button" onClick={load} className="underline text-[#3B2F8F]">Try again</button></p>
      : <Loader2 className="animate-spin text-[#5C5A7A]" />;
  }
  return (
    <>
      <div className="mb-3 flex items-center gap-3">
        <button type="button" onClick={load} disabled={busy} data-testid="feedback-refresh"
          className="pill-btn inline-flex items-center gap-1.5 px-3.5 py-2 bg-white border border-[#D6D3EE] text-sm text-[#3B2F8F] disabled:opacity-60">
          <RefreshCw size={14} className={busy ? "animate-spin" : ""} /> Refresh</button>
        {failed && <span className="text-sm text-[#B42318]">Couldn't refresh. Check the internet.</span>}
      </div>
      {d.items.length === 0 ? (
        <p className="bg-white rounded-2xl border border-[#E4E1F5] p-5 text-sm text-[#5C5A7A]" data-testid="feedback-empty">No feedback yet. Shops send it from Settings → Features.</p>
      ) : (
        <ul className="space-y-3" data-testid="feedback-list">
          {d.items.map((f) => {
            const wa = contactWhatsapp(f.phone);
            return (
              <li key={f.id} className="bg-white rounded-2xl border border-[#E4E1F5] p-4" data-testid={`feedback-${f.id}`}>
                <div className="flex items-start gap-2">
                  <div className="flex-1 min-w-0">
                    <p className="font-semibold text-[#1E1A4D] break-words">{f.shop}
                      {fresh.current.has(f.id) && <span className="ml-2 align-middle text-[0.625rem] font-bold text-[#B45309] bg-[#FEF3C7] rounded-full px-1.5 py-0.5">NEW</span>}</p>
                    <p className="text-xs text-[#5C5A7A] break-words">{when(f.at)} · {f.phone}
                      {" · "}Account: {f.account || "deleted shop"}{f.sent_by && ` (${f.sent_by})`}</p>
                  </div>
                  <button type="button" onClick={() => remove(f)} aria-label="Delete feedback" data-testid={`feedback-delete-${f.id}`}
                    className="p-2 rounded-full text-[#B42318] hover:bg-[#FEECEC]"><Trash2 size={16} /></button>
                </div>
                <p className="mt-2 text-[15px] text-[#1E1A4D] whitespace-pre-wrap break-words">{f.text}</p>
                <div className="mt-3 flex gap-2">
                  <button type="button" onClick={() => openExternal(whatsappUrl(wa, `Hello ${f.shop}, thank you for your feedback about Stockbook.`))}
                    className="pill-btn inline-flex items-center gap-1.5 px-3.5 py-2 border border-[#D6D3EE] text-sm text-[#3B2F8F]"><MessageCircle size={15} /> WhatsApp</button>
                  <a href={`tel:${contactPhone(f.phone)}`} className="pill-btn inline-flex items-center gap-1.5 px-3.5 py-2 border border-[#D6D3EE] text-sm text-[#3B2F8F]"><Phone size={15} /> Call</a>
                </div>
              </li>
            );
          })}
        </ul>
      )}

      <h3 className="mt-8 font-serif font-bold text-xl text-[#1E1A4D]">What every shop sees</h3>
      <p className="text-sm text-[#5C5A7A]">Shown on the Features page and its PDF. Shops can see it, but only you can change it.</p>
      <ContactEditor contact={d.contact} onSaved={(contact) => setD((old) => ({ ...old, contact }))} />
      <ReviewsEditor reviews={d.reviews} onSaved={(reviews) => setD((old) => ({ ...old, reviews }))} />
    </>
  );
}

function ContactEditor({ contact: saved, onSaved }) {
  const [contact, setContact] = useState(saved);
  const [saving, setSaving] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      const { data: r } = await api.put("/master/brochure/contact", { contact });
      setContact(r.contact); onSaved(r.contact);
      toast.success(r.contact ? "Saved. Every shop sees it now." : "Contact removed");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    setSaving(false);
  };
  return (
    <form onSubmit={save} className="mt-3 bg-white rounded-2xl border border-[#D9E6E3] p-4 sm:p-5">
      <label className="block text-sm font-medium text-[#1A2E2C]" htmlFor="brochure-contact">Your name and phone</label>
      <p className="text-xs text-[#5B6F6B]">Also the WhatsApp and Call buttons on every shop's Help page.</p>
      <div className="mt-2 flex gap-2">
        <input id="brochure-contact" value={contact} onChange={(e) => setContact(e.target.value)} maxLength={110}
          placeholder="e.g. Your name · 98xxxxxxxx" data-testid="features-contact"
          className="flex-1 min-w-0 px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-base focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
        <button type="submit" disabled={saving || contact.trim() === saved} data-testid="features-contact-save"
          className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40">{saving ? "Saving…" : "Save"}</button>
      </div>
    </form>
  );
}

/** Real words from shops that use Stockbook: shown on the page and the PDF (only what you type here). */
function ReviewsEditor({ reviews, onSaved }) {
  const blank = { name: "", shop: "", city: "", text: "" };
  const [f, setF] = useState(blank);
  const [busy, setBusy] = useState(false);
  const save = async (list, msg) => {
    setBusy(true);
    try {
      const { data: r } = await api.put("/master/brochure/reviews", { reviews: list });
      onSaved(r.reviews); toast.success(msg); return true;
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); return false; }
    finally { setBusy(false); }
  };
  const add = async () => {
    if (!f.text.trim()) { toast.error("Type what the shop owner said"); return; }
    if (await save([...reviews, f], "Review added — it shows on the page and the PDF")) setF(blank);
  };
  const box = "px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
  return (
    <div className="mt-3 bg-white rounded-2xl border border-[#D9E6E3] p-4 sm:p-5" data-testid="reviews-editor">
      <p className="text-sm font-medium text-[#1A2E2C]">What shop owners say</p>
      <p className="text-xs text-[#5B6F6B]">When a shop likes Stockbook, ask them for one or two lines and add them here. Only add real words, with their permission.</p>
      {reviews.length > 0 && (
        <ul className="mt-3 space-y-2">
          {reviews.map((r, i) => (
            <li key={i} className="flex gap-2 items-start text-sm rounded-xl bg-[#F5FAF9] p-2.5">
              <span className="flex-1 min-w-0">“{r.text}”{(r.name || r.shop || r.city) && <span className="text-[#5B6F6B]"> — {[r.name, r.shop, r.city].filter(Boolean).join(", ")}</span>}</span>
              <button type="button" disabled={busy} aria-label="Delete review" data-testid={`review-delete-${i}`}
                onClick={() => save(reviews.filter((_, k) => k !== i), "Review removed")} className="p-1.5 rounded-full text-[#B42318] hover:bg-[#FEECEC]"><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        <input className={box} placeholder="Name" value={f.name} maxLength={60} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="review-name" />
        <input className={box} placeholder="Shop name" value={f.shop} maxLength={80} onChange={(e) => setF({ ...f, shop: e.target.value })} />
        <input className={box} placeholder="Town / city" value={f.city} maxLength={40} onChange={(e) => setF({ ...f, city: e.target.value })} />
        <textarea className={`${box} sm:col-span-3`} rows={2} maxLength={300} placeholder="What they said, e.g. “We stopped losing slips.”" value={f.text}
          onChange={(e) => setF({ ...f, text: e.target.value })} data-testid="review-text" />
      </div>
      <button type="button" onClick={add} disabled={busy || !f.text.trim()} data-testid="review-add"
        className="mt-2 pill-btn inline-flex items-center gap-1.5 px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40"><Plus size={14} /> Add review</button>
    </div>
  );
}

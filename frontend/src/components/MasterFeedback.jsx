import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Phone, Quote, Inbox, Heart, Lightbulb, AlertTriangle, Check, Trash2, Pencil, Plus, Globe, RotateCcw } from "lucide-react";
import { api, formatApiError } from "../lib/api";

// Stockbook Master → Feedback: the name and phone on the Stockbook page / PDF / Help page,
// the reviews shown there, and what shops send (reviews, ideas, problems).

const card = "bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5";
const box = "w-full px-3 py-2 rounded-xl border border-[#D6D3EE] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#3B2F8F]/30";
const btn = "pill-btn inline-flex items-center gap-1.5 px-4 py-2 bg-[#3B2F8F] text-white text-sm disabled:opacity-40";
const ghost = "pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D6D3EE] text-sm text-[#1E1A4D] hover:bg-[#F1EFFB] disabled:opacity-40";
const errText = (e) => formatApiError(e.response?.data?.detail);
const KIND = {
  review: { label: "What they like", icon: Heart, tone: "bg-[#FDECEF] text-[#B4234A]" },
  idea: { label: "Idea", icon: Lightbulb, tone: "bg-[#FEF3C7] text-[#92400E]" },
  problem: { label: "Problem", icon: AlertTriangle, tone: "bg-[#FEE4E2] text-[#B42318]" },
};
const when = (iso) => { try { return new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch { return ""; } };

function ContactEditor({ value, onSaved }) {
  const [text, setText] = useState(value);
  const [busy, setBusy] = useState(false);
  useEffect(() => setText(value), [value]);
  const save = async () => {
    setBusy(true);
    try {
      const { data } = await api.put("/app-features/contact", { contact: text });
      onSaved(data.contact);
      toast.success(data.contact ? "Saved. Every shop sees it on Help, the page and the PDF." : "Contact removed");
    } catch (e) { toast.error(errText(e)); }
    setBusy(false);
  };
  return (
    <div className={card} data-testid="master-contact">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Phone size={16} /> Your name and phone</div>
      <p className="mt-1 text-sm text-[#5C5A7A]">Printed at the bottom of the Stockbook page and PDF, and on every shop's Help page (with a WhatsApp button). Shops can't change it.</p>
      <div className="mt-3 flex gap-2">
        <input className={box} value={text} maxLength={110} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") save(); }}
          placeholder="e.g. Yatin · 98xxxxxxxx" data-testid="master-contact-input" />
        <button type="button" className={btn} onClick={save} disabled={busy || text.trim() === value} data-testid="master-contact-save">{busy ? "Saving…" : "Save"}</button>
      </div>
    </div>
  );
}

function ReviewsEditor({ reviews, onSaved }) {
  const blank = { name: "", shop: "", city: "", text: "" };
  const [f, setF] = useState(blank);
  const [editing, setEditing] = useState(-1); // which review the form is changing (-1 = a new one)
  const [busy, setBusy] = useState(false);
  const save = async (list, msg) => {
    setBusy(true);
    try {
      const { data } = await api.put("/app-features/reviews", { reviews: list });
      onSaved(data.reviews); toast.success(msg); return true;
    } catch (e) { toast.error(errText(e)); return false; } finally { setBusy(false); }
  };
  const submit = async () => {
    if (!f.text.trim()) { toast.error("Type what the shop owner said"); return; }
    const list = editing >= 0 ? reviews.map((r, i) => (i === editing ? f : r)) : [...reviews, f];
    if (await save(list, editing >= 0 ? "Review changed" : "Review added to the page")) { setF(blank); setEditing(-1); }
  };
  const move = (i, d) => { const l = [...reviews]; [l[i], l[i + d]] = [l[i + d], l[i]]; save(l, "Order changed"); };
  return (
    <div className={card} data-testid="master-reviews">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Quote size={16} /> Reviews on the page</div>
      <p className="mt-1 text-sm text-[#5C5A7A]">Shown on the Stockbook page and PDF (up to 12). Only real words, with the shop's permission.</p>
      {reviews.length > 0 && (
        <ul className="mt-3 space-y-2">
          {reviews.map((r, i) => (
            <li key={i} className={`flex gap-2 items-start text-sm rounded-xl p-2.5 ${editing === i ? "bg-[#ECE9FB]" : "bg-[#F6F5FC]"}`} data-testid={`master-review-${i}`}>
              <span className="flex-1 min-w-0">“{r.text}”{(r.name || r.shop || r.city) && <span className="text-[#5C5A7A]"> — {[r.name, r.shop, r.city].filter(Boolean).join(", ")}</span>}</span>
              {i > 0 && <button type="button" disabled={busy} onClick={() => move(i, -1)} aria-label="Move up" className="px-1.5 text-[#5C5A7A]">↑</button>}
              <button type="button" disabled={busy} aria-label="Change review" data-testid={`master-review-edit-${i}`}
                onClick={() => { setEditing(i); setF({ ...blank, ...r }); }} className="p-1.5 rounded-full text-[#3B2F8F] hover:bg-[#ECE9FB]"><Pencil size={14} /></button>
              <button type="button" disabled={busy} aria-label="Delete review" data-testid={`master-review-delete-${i}`}
                onClick={() => { if (window.confirm("Remove this review from the page?")) save(reviews.filter((_, k) => k !== i), "Review removed"); }}
                className="p-1.5 rounded-full text-[#B42318] hover:bg-[#FEECEC]"><Trash2 size={14} /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        <input className={box} placeholder="Name" value={f.name} maxLength={60} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="master-review-name" />
        <input className={box} placeholder="Shop name" value={f.shop} maxLength={80} onChange={(e) => setF({ ...f, shop: e.target.value })} />
        <input className={box} placeholder="Town / city" value={f.city} maxLength={40} onChange={(e) => setF({ ...f, city: e.target.value })} />
        <textarea className={`${box} sm:col-span-3`} rows={2} maxLength={300} placeholder="What they said, e.g. “We stopped losing slips.”" value={f.text}
          onChange={(e) => setF({ ...f, text: e.target.value })} data-testid="master-review-text" />
      </div>
      <div className="mt-2 flex gap-2">
        <button type="button" onClick={submit} disabled={busy || !f.text.trim()} className={btn} data-testid="master-review-save">
          {editing >= 0 ? <><Check size={14} /> Save change</> : <><Plus size={14} /> Add review</>}
        </button>
        {editing >= 0 && <button type="button" className={ghost} onClick={() => { setEditing(-1); setF(blank); }}>Cancel</button>}
      </div>
    </div>
  );
}

function Inbox_({ items, onChange, onReviews }) {
  const [filter, setFilter] = useState("open");
  const [busy, setBusy] = useState(0);
  const act = async (id, fn, msg) => {
    setBusy(id);
    try { const { data } = await fn(); onChange(id, data); if (data.reviews) onReviews(data.reviews); if (msg) toast.success(msg); }
    catch (e) { toast.error(errText(e)); }
    setBusy(0);
  };
  const shown = items.filter((i) => (filter === "open" ? i.status === "new" : filter === "all" ? true : i.kind === filter));
  const tabs = [["open", "New"], ["all", "All"], ["review", "Reviews"], ["idea", "Ideas"], ["problem", "Problems"]];
  return (
    <div className={card} data-testid="master-inbox">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Inbox size={16} /> From shops</div>
      <p className="mt-1 text-sm text-[#5C5A7A]">What shop owners and staff send from Settings → Features or the Help page.</p>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {tabs.map(([id, label]) => (
          <button key={id} type="button" onClick={() => setFilter(id)} data-testid={`master-inbox-${id}`}
            className={`pill-btn px-3 py-1 text-sm ${filter === id ? "bg-[#3B2F8F] text-white" : "bg-[#F1EFFB] text-[#3B2F8F]"}`}>
            {label}{id === "open" && items.some((i) => i.status === "new") ? ` (${items.filter((i) => i.status === "new").length})` : ""}
          </button>
        ))}
      </div>
      {shown.length === 0 ? (
        <p className="mt-4 text-sm text-[#5C5A7A]" data-testid="master-inbox-empty">{filter === "open" ? "Nothing new. You're all caught up." : "Nothing here yet."}</p>
      ) : (
        <ul className="mt-3 space-y-2.5">
          {shown.map((f) => {
            const k = KIND[f.kind] || KIND.idea;
            return (
              <li key={f.id} className={`rounded-xl border p-3 ${f.status === "new" ? "border-[#C9C2F2] bg-[#FBFAFF]" : "border-[#ECEAF7] bg-white opacity-80"}`} data-testid={`master-feedback-${f.id}`}>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-semibold ${k.tone}`}><k.icon size={12} /> {k.label}</span>
                  <span className="font-semibold text-[#1E1A4D]">{f.shop_name || `Shop ${f.shop_id}`}</span>
                  <span className="text-[#5C5A7A]">{f.user_name}{f.city ? `, ${f.city}` : ""} · {when(f.created_at)}</span>
                  {f.status === "shown" && <span className="text-[#0F766E] font-semibold">On the page</span>}
                  {f.status === "done" && <span className="text-[#5C5A7A]">Done</span>}
                </div>
                <p className="mt-1.5 text-[15px] text-[#1E1A4D] whitespace-pre-wrap break-words">{f.text}</p>
                {f.kind === "review" && <p className="mt-1 text-xs text-[#5C5A7A]">{f.public ? `May be shown on the page as “${f.name || f.user_name}”` : "Not to be shown on the page"}</p>}
                <div className="mt-2 flex flex-wrap gap-2">
                  {f.kind === "review" && f.public && f.status !== "shown" && (
                    <button type="button" className={ghost} disabled={busy === f.id} data-testid={`master-feedback-show-${f.id}`}
                      onClick={() => act(f.id, () => api.post(`/master/feedback/${f.id}/show`), "Added to the page and PDF")}><Globe size={14} /> Show on page</button>
                  )}
                  {f.status === "new" ? (
                    <button type="button" className={ghost} disabled={busy === f.id} data-testid={`master-feedback-done-${f.id}`}
                      onClick={() => act(f.id, () => api.put(`/master/feedback/${f.id}`, { status: "done" }))}><Check size={14} /> Done</button>
                  ) : f.status === "done" && (
                    <button type="button" className={ghost} disabled={busy === f.id}
                      onClick={() => act(f.id, () => api.put(`/master/feedback/${f.id}`, { status: "new" }))}><RotateCcw size={14} /> Mark new</button>
                  )}
                  <button type="button" className={`${ghost} text-[#B42318]`} disabled={busy === f.id} data-testid={`master-feedback-delete-${f.id}`}
                    onClick={() => { if (window.confirm("Delete this message?")) act(f.id, () => api.delete(`/master/feedback/${f.id}`), "Deleted"); }}><Trash2 size={14} /> Delete</button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}

/** onNew(count): the number of new messages, for the tab's badge. */
export default function MasterFeedback({ onNew }) {
  const [page, setPage] = useState(null); // { contact, reviews }
  const [items, setItems] = useState(null);
  const load = useCallback(() => {
    api.get("/app-features").then((r) => setPage({ contact: r.data.contact || "", reviews: r.data.reviews || [] })).catch(() => setPage({ contact: "", reviews: [] }));
    api.get("/master/feedback").then((r) => { setItems(r.data.items); onNew?.(r.data.new); }).catch(() => setItems([]));
  }, [onNew]);
  useEffect(() => { load(); }, [load]);

  const changed = (id, data) => {
    if (typeof data.new === "number") onNew?.(data.new);
    api.get("/master/feedback").then((r) => setItems(r.data.items)).catch(() => {});
  };
  if (!page || !items) return <p className="text-sm text-[#5C5A7A]">Loading…</p>;
  return (
    <div className="space-y-4">
      <Inbox_ items={items} onChange={changed} onReviews={(reviews) => setPage((p) => ({ ...p, reviews }))} />
      <ContactEditor value={page.contact} onSaved={(contact) => setPage((p) => ({ ...p, contact }))} />
      <ReviewsEditor reviews={page.reviews} onSaved={(reviews) => setPage((p) => ({ ...p, reviews }))} />
    </div>
  );
}

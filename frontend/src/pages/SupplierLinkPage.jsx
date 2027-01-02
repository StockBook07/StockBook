import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { Check, RefreshCw, Search, X } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { FormBadge } from "../components/MedName";

/** What a supplier sees from their link (no login): today's medicines the shop needs; tick what you can bring. */
export default function SupplierLinkPage() {
  const { token } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [saving, setSaving] = useState("");

  const load = useCallback(async () => {
    try { setData((await api.get(`/link/${token}`)).data); setError(""); }
    catch (err) { setError(formatApiError(err.response?.data?.detail) || "This link doesn't work."); }
  }, [token]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { document.title = data ? `${data.shop || "Shop"} · medicines needed` : "Stockbook"; }, [data]);

  const toggle = async (it) => {
    setSaving(it.id);
    const on = !it.mine;
    setData((d) => ({ ...d, items: d.items.map((x) => (x.id === it.id ? { ...x, mine: on } : x)) }));
    try { await api.put(`/link/${token}/offer`, { log_id: it.id, on }); }
    catch (err) {
      setError(formatApiError(err.response?.data?.detail));
      load();
    } finally { setSaving(""); }
  };

  const shown = useMemo(() => {
    if (!data) return [];
    const w = q.trim().toLowerCase();
    return w ? data.items.filter((x) => `${x.name} ${x.form || ""} ${x.company}`.toLowerCase().includes(w)) : data.items;
  }, [data, q]);
  const ticked = data ? data.items.filter((x) => x.mine).length : 0;
  const yours = shown.filter((x) => x.your_list);
  const others = shown.filter((x) => !x.your_list);

  if (error && !data) {
    return (
      <div className="min-h-screen bg-[#F5FAF9] flex items-center justify-center p-6 text-center" data-testid="link-error">
        <div className="max-w-sm">
          <img src="/icons/icon-192.png" alt="" className="w-14 h-14 mx-auto rounded-2xl" />
          <h1 className="mt-4 font-serif text-2xl text-[#1A2E2C]">Link not working</h1>
          <p className="mt-2 text-[#5B6F6B]">{error}</p>
        </div>
      </div>
    );
  }

  const row = (it) => (
    <li key={it.id}>
      <button type="button" onClick={() => toggle(it)} disabled={saving === it.id} data-testid={`link-item-${it.id}`}
        className={`w-full flex items-center gap-3 text-left rounded-2xl border p-3.5 transition-colors ${it.mine ? "border-[#1F8F4E] bg-[#EAF7EE]" : "border-[#D9E6E3] bg-white"}`}>
        <span className={`h-7 w-7 rounded-full grid place-items-center shrink-0 border-2 ${it.mine ? "bg-[#1F8F4E] border-[#1F8F4E] text-white" : "border-[#C9DAD6]"}`}>
          {it.mine && <Check size={16} />}
        </span>
        <span className="flex-1 min-w-0">
          <span className="block text-[1.0625rem] font-semibold text-[#1A2E2C] [overflow-wrap:anywhere]">{it.name}<FormBadge form={it.form} /></span>
          <span className="block text-sm text-[#5B6F6B]">{[it.company, it.required && `Need: ${it.required}`].filter(Boolean).join(" · ")}</span>
        </span>
        <span className={`text-xs font-medium ${it.mine ? "text-[#1F6B3B]" : "text-[#5B6F6B]"}`}>{it.mine ? "Can bring" : "Tap if you have it"}</span>
      </button>
    </li>
  );

  return (
    <div className="min-h-screen bg-[#F5FAF9]" data-testid="supplier-link-page">
      <header className="bg-gradient-to-br from-[#0F766E] to-[#115E59] text-white px-5 pt-7 pb-6">
        <div className="max-w-2xl mx-auto">
          <p className="text-xs uppercase tracking-[0.2em] text-white/80">For {data?.supplier || "…"}</p>
          <h1 className="mt-1 font-serif text-3xl leading-tight">{data?.shop || "Medicines we need"}</h1>
          <p className="mt-2 text-white/90 text-[0.9375rem]">These medicines are needed today. Tap each one you can bring — the shop sees your ticks straight away.</p>
        </div>
      </header>
      <main className="max-w-2xl mx-auto px-4 py-5 pb-24">
        {!data ? <p className="text-[#5B6F6B]">Loading…</p> : data.items.length === 0 ? (
          <div className="text-center rounded-3xl border border-dashed border-[#C9DCD8] bg-white p-8" data-testid="link-empty">
            <p className="font-serif text-xl text-[#1A2E2C]">Nothing needed right now</p>
            <p className="mt-1 text-sm text-[#5B6F6B]">Open this link again later — it always shows the latest list.</p>
          </div>
        ) : (
          <>
            {data.items.length > 8 && (
              <label className="flex items-center gap-2 px-4 py-2.5 rounded-full border border-[#D9E6E3] bg-white mb-4">
                <Search size={16} className="text-[#5B6F6B]" />
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a medicine…" className="flex-1 bg-transparent outline-none text-sm" data-testid="link-search" />
                {q && <button type="button" onClick={() => setQ("")} aria-label="Clear"><X size={16} /></button>}
              </label>
            )}
            {error && <p className="mb-3 text-sm text-[#B42318]">{error}</p>}
            {yours.length > 0 && <>
              <h2 className="text-xs uppercase tracking-[0.2em] text-[#5B6F6B] mb-2">Your list</h2>
              <ul className="space-y-2 mb-6">{yours.map(row)}</ul>
            </>}
            {others.length > 0 && <>
              <h2 className="text-xs uppercase tracking-[0.2em] text-[#5B6F6B] mb-2">{yours.length ? "Also needed" : "Needed today"}</h2>
              <ul className="space-y-2">{others.map(row)}</ul>
            </>}
          </>
        )}
      </main>
      {data && data.items.length > 0 && (
        <div className="fixed bottom-0 inset-x-0 bg-white/95 backdrop-blur border-t border-[#D9E6E3] px-4 py-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
          <div className="max-w-2xl mx-auto flex items-center gap-3">
            <span className="flex-1 text-sm text-[#1A2E2C]" data-testid="link-count"><b>{ticked}</b> of {data.items.length} ticked</span>
            <button type="button" onClick={load} className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 border border-[#D9E6E3] text-sm"><RefreshCw size={14} /> Refresh</button>
          </div>
        </div>
      )}
      <p className="text-center text-xs text-[#5B6F6B] pb-24">Made with Stockbook</p>
    </div>
  );
}

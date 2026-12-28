import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Camera, Check, Trash2, Crown, Plus, Copy, Send, RefreshCw, Pause, Play } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { copyText } from "../lib/money";
import SettingsSection from "./SettingsSection";
import PasswordInput from "./PasswordInput";
import { whatsappUrl, openExternal } from "../lib/device";

const PER_PHOTO = 0.3; // about ₹0.30 a photo on Google's price (Dec 2026)
const input = "px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-sm";

function useNotebook() {
  const [v, setV] = useState(null);
  const load = useCallback(() => api.get("/notebook/settings").then((r) => setV(r.data)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  return [v, setV, load];
}

/** Settings > Notebook photo to list: a paid-plan feature. The shop types the plan code it got from Stockbook. */
export default function NotebookCard() {
  const [v, setV, load] = useNotebook();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);

  const save = async (body, done) => {
    setBusy(true);
    try { const { data } = await api.put("/notebook/settings", body); setV(data); setCode(""); toast.success(done); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  if (!v) return null;
  const p = v.plan;
  const ownShop = v.owner?.has_key;

  return (
    <>
      <SettingsSection id="notebook-card" title="Notebook photo to list" icon={Camera}
        keywords="notebook photo camera read handwriting list picture scan plan code paid"
        desc={ownShop ? "On for your shop" : p && v.ready ? <>{p.plan_name} plan · {p.used} of {p.photos} photos used this month</> : "Paid plan: take a photo of the notebook page and get the list typed for you"}>
        <p className="mt-3 text-sm text-[#3E4F4C]">
          Your team taps <b>Notebook photo</b> (next to Paste list), takes a photo of the notebook page, and the items come up
          ready to check and add. Handwriting in English or Hindi is read.
        </p>

        {ownShop ? (
          <div className="mt-3 rounded-xl border border-[#BFE3D9] bg-[#EEF8F5] px-3 py-2.5 text-sm text-[#0F5F58]">
            <div className="flex items-center gap-2"><Check size={16} /> On for your shop, with no limit.</div>
          </div>
        ) : v.has_code ? (
          <div className="mt-3 rounded-xl border border-[#BFE3D9] bg-[#EEF8F5] px-3 py-2.5 text-sm text-[#0F5F58]" data-testid="notebook-plan">
            <div className="flex items-center gap-2"><Check size={16} /> Plan code ending in <b>{v.code_end}</b>{p ? <> · <b>{p.plan_name}</b> plan</> : null}</div>
            {p && (
              <div className="mt-1 text-xs text-[#3E4F4C]">
                {!p.active ? "Your plan is paused. Please contact Stockbook."
                  : p.photos > 0 ? <>This month: {p.used} of {p.photos} photos used.</> : "Notebook photo isn't part of this plan."}
              </div>
            )}
            <div className="mt-2 flex flex-wrap gap-2">
              <button type="button" onClick={load} className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 border border-[#D9E6E3] bg-white text-xs"><RefreshCw size={13} /> Refresh</button>
              <button type="button" disabled={busy} onClick={() => save({ remove_code: true }, "Plan code removed")} className="pill-btn px-3 py-1.5 border border-[#D9E6E3] bg-white text-xs text-[#B04A3A]">Remove code</button>
            </div>
          </div>
        ) : (
          <p className="mt-3 text-sm text-[#3E4F4C]">
            This is part of Stockbook's paid plans. After you choose a plan, Stockbook gives you a <b>plan code</b>: type it below.
          </p>
        )}

        {!ownShop && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} placeholder={v.has_code ? "New plan code" : "Plan code, e.g. SB-AB12C-DE34F"}
              data-testid="notebook-code" autoCapitalize="characters" autoComplete="off" spellCheck={false} className={`${input} flex-1 min-w-[220px] tracking-wide`} />
            <button type="button" disabled={busy || code.trim().length < 10} onClick={() => save({ plan_code: code }, "Plan code saved")} data-testid="notebook-code-save"
              className="pill-btn px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-40">Save</button>
          </div>
        )}
      </SettingsSection>
      {v.is_hq && v.owner && <OwnerCard v={v} setV={setV} />}
    </>
  );
}

/** Only on the Stockbook owner's server: the reading key, the plans and the shops that pay for them. */
function OwnerCard({ v, setV }) {
  const o = v.owner;
  const [key, setKey] = useState("");
  const [model, setModel] = useState(o.model || "");
  const [plans, setPlans] = useState(o.plans);
  const [shop, setShop] = useState({ name: "", phone: "", plan: o.plans[0]?.id || "" });
  const [busy, setBusy] = useState(false);
  useEffect(() => { setPlans(o.plans); }, [o.plans]);

  const call = async (fn, done) => {
    setBusy(true);
    try { const { data } = await fn(); setV(data); if (done) toast.success(done); return data; }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); return null; }
    finally { setBusy(false); }
  };
  const share = (s, code) => {
    const msg = `Your Stockbook plan code: ${code}\nOpen Stockbook → Settings → Notebook photo to list, and type this code.`;
    const phone = (s.phone || "").replace(/\D/g, "");
    openExternal(whatsappUrl(phone.length === 10 ? `91${phone}` : phone, msg));
  };
  const addShop = async () => {
    const data = await call(() => api.post("/hq/shops", shop), "Shop added");
    if (data?.code) { try { await copyText(data.code); toast.message(`Plan code ${data.code} copied`); } catch { toast.message(`Plan code: ${data.code}`); } setShop({ name: "", phone: "", plan: shop.plan }); }
  };
  const shopPhotos = o.shops.reduce((a, s) => a + s.used, 0);

  return (
    <SettingsSection id="owner-card" title="Stockbook owner: plans & shops" icon={Crown}
      keywords="owner plans shops subscription paid plan code gemini google key photos"
      desc={o.has_key ? <>{o.shops.length} shop{o.shops.length === 1 ? "" : "s"} on plans · {o.month_photos + shopPhotos} photos read this month</> : "Turn on photo reading, then give paying shops a plan code"}>
      <p className="mt-3 text-xs text-[#5B6F6B]">Only you see this card (it shows on your own Stockbook only). Shops never see Google or Gemini: their photos come through your server.</p>

      <h4 className="mt-4 text-sm font-semibold text-[#1A2E2C]">1. Photo reading (Google Gemini)</h4>
      {o.has_key ? (
        <div className="mt-2 rounded-xl border border-[#BFE3D9] bg-[#EEF8F5] px-3 py-2 text-sm text-[#0F5F58]">
          <Check size={15} className="inline -mt-0.5" /> On · key ending in <b>{o.key_end}</b>
          <div className="text-xs text-[#3E4F4C] mt-0.5">This month: your shop {o.month_photos}, other shops {shopPhotos} photos · about ₹{Math.round((o.month_photos + shopPhotos) * PER_PHOTO)} on your Google bill.</div>
        </div>
      ) : (
        <ol className="mt-2 list-decimal pl-5 space-y-1 text-sm text-[#3E4F4C]">
          <li>Open <b>aistudio.google.com</b> on a computer and sign in with your Google account.</li>
          <li>Press <b>Get API key</b> → <b>Create API key</b>, and copy it.</li>
          <li>Turn on <b>billing</b> there (add your card). Google charges about ₹0.30 a photo, once a month.</li>
          <li>Paste the key below and press Save.</li>
        </ol>
      )}
      {o.last_error && <p className="mt-2 text-xs text-[#B04A3A]">Last problem: {o.last_error}</p>}
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <div className="flex-1 min-w-[220px]">
          <PasswordInput value={key} onChange={setKey} placeholder={o.has_key ? "Paste a new key to change it" : "Paste the Gemini key (AIza…)"} testid="notebook-key"
            autoComplete="off" className={`w-full ${input} py-2.5`} />
        </div>
        <button type="button" disabled={busy || key.trim().length < 20} onClick={async () => { if (await call(() => api.put("/notebook/settings", { key }), "Key saved")) setKey(""); }}
          data-testid="notebook-key-save" className="pill-btn px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-40">Save</button>
        {o.has_key && (
          <button type="button" disabled={busy} onClick={() => call(() => api.put("/notebook/settings", { remove_key: true }), "Photo reading turned off")}
            data-testid="notebook-key-remove" className="pill-btn inline-flex items-center gap-1.5 px-4 py-2.5 border border-[#D9E6E3] text-sm text-[#B04A3A]"><Trash2 size={14} /> Turn off</button>
        )}
      </div>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-[#5B6F6B]">Advanced: Gemini model</summary>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input value={model} onChange={(e) => setModel(e.target.value)} placeholder={o.default_model} className={`${input} flex-1 min-w-[200px]`} />
          <button type="button" disabled={busy || model.trim() === (o.model || "")} onClick={() => call(() => api.put("/notebook/settings", { model }), "Model saved")}
            className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm disabled:opacity-40">Save model</button>
        </div>
        <p className="mt-1 text-xs text-[#5B6F6B]">Leave empty for the usual one ({o.default_model}). A “pro” model reads messy writing better but costs more.</p>
      </details>

      <h4 className="mt-5 text-sm font-semibold text-[#1A2E2C]">2. Plans (photos a month)</h4>
      <div className="mt-2 space-y-2" data-testid="owner-plans">
        {plans.map((p, i) => (
          <div key={i} className="flex items-center gap-2">
            <input value={p.name} onChange={(e) => setPlans(plans.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)))} className={`${input} flex-1 min-w-0`} placeholder="Plan name" />
            <input type="number" min="0" value={p.photos} onChange={(e) => setPlans(plans.map((x, j) => (j === i ? { ...x, photos: Number(e.target.value) } : x)))} className={`${input} w-28`} />
            <span className="text-xs text-[#5B6F6B]">photos</span>
            <button type="button" onClick={() => setPlans(plans.filter((_, j) => j !== i))} aria-label="Remove plan" className="p-2 rounded-full text-[#B04A3A] hover:bg-[#FBECE9]"><Trash2 size={14} /></button>
          </div>
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" onClick={() => setPlans([...plans, { id: "", name: "", photos: 0 }])} className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 border border-[#D9E6E3] text-xs"><Plus size={13} /> Add plan</button>
        <button type="button" disabled={busy} onClick={() => call(() => api.put("/hq/plans", plans), "Plans saved")} className="pill-btn px-4 py-1.5 bg-[#0F766E] text-white text-xs">Save plans</button>
      </div>

      <h4 className="mt-5 text-sm font-semibold text-[#1A2E2C]">3. Shops on a plan</h4>
      <div className="mt-2 grid gap-2 sm:grid-cols-[1fr_9rem_9rem_auto]">
        <input value={shop.name} onChange={(e) => setShop({ ...shop, name: e.target.value })} placeholder="Shop name" data-testid="owner-shop-name" className={input} />
        <input value={shop.phone} onChange={(e) => setShop({ ...shop, phone: e.target.value })} placeholder="WhatsApp number" className={input} inputMode="tel" />
        <select value={shop.plan} onChange={(e) => setShop({ ...shop, plan: e.target.value })} className={input}>
          {o.plans.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.photos})</option>)}
        </select>
        <button type="button" disabled={busy || !shop.name.trim()} onClick={addShop} data-testid="owner-shop-add" className="pill-btn inline-flex items-center justify-center gap-1 px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40"><Plus size={14} /> Add</button>
      </div>
      <ul className="mt-3 divide-y divide-[#EAF3F1] text-sm" data-testid="owner-shops">
        {o.shops.length === 0 && <li className="py-2 text-[#5B6F6B]">No shops yet. Add a shop when it pays for a plan; send it the plan code.</li>}
        {o.shops.map((s) => (
          <li key={s.code} className="py-2.5">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <b className="text-[#1A2E2C]">{s.name}</b>
              {!s.active && <span className="text-[0.6875rem] px-2 py-0.5 rounded-full bg-[#FBECE9] text-[#B04A3A]">Paused</span>}
              <span className="text-xs text-[#5B6F6B]">{s.used} of {s.photos} photos this month</span>
              <span className="flex-1" />
              <select value={s.plan} onChange={(e) => call(() => api.patch(`/hq/shops/${s.code}`, { plan: e.target.value }), "Plan changed")} className="px-2 py-1 rounded-lg border border-[#D9E6E3] bg-white text-xs">
                {o.plans.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
              <code className="px-2 py-1 rounded-lg bg-[#F5FAF9] border border-[#D9E6E3] tracking-wide">{s.code}</code>
              <button type="button" onClick={async () => { try { await copyText(s.code); toast.success("Code copied"); } catch { toast.error("Copy failed"); } }} className="pill-btn inline-flex items-center gap-1 px-2.5 py-1 border border-[#D9E6E3]"><Copy size={12} /> Copy</button>
              <button type="button" onClick={() => share(s, s.code)} className="pill-btn inline-flex items-center gap-1 px-2.5 py-1 border border-[#D9E6E3]"><Send size={12} /> WhatsApp</button>
              <button type="button" onClick={() => call(() => api.patch(`/hq/shops/${s.code}`, { active: !s.active }), s.active ? "Paused" : "Turned on again")}
                className="pill-btn inline-flex items-center gap-1 px-2.5 py-1 border border-[#D9E6E3]">{s.active ? <><Pause size={12} /> Pause</> : <><Play size={12} /> Turn on</>}</button>
              <button type="button" onClick={() => { if (window.confirm(`Remove ${s.name}? Their plan code stops working.`)) call(() => api.delete(`/hq/shops/${s.code}`), "Shop removed"); }}
                className="pill-btn inline-flex items-center gap-1 px-2.5 py-1 border border-[#D9E6E3] text-[#B04A3A]"><Trash2 size={12} /> Remove</button>
            </div>
          </li>
        ))}
      </ul>
    </SettingsSection>
  );
}

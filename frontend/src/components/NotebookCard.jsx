import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Camera, Check, Trash2 } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import SettingsSection from "./SettingsSection";
import PasswordInput from "./PasswordInput";

const PER_PHOTO = 0.3; // about ₹0.30 a photo on Google's price (Dec 2026)

/** Settings > Notebook photo to list: the shop's own Google Gemini key. */
export default function NotebookCard() {
  const [st, setSt] = useState(null);
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get("/notebook/settings").then((r) => { setSt(r.data); setModel(r.data.model || ""); }).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);

  const save = async (body, done) => {
    setBusy(true);
    try {
      const { data } = await api.put("/notebook/settings", body);
      setSt(data); setModel(data.model || ""); setKey("");
      toast.success(done);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  if (!st) return null;
  const cost = Math.round(st.month_photos * PER_PHOTO);
  return (
    <SettingsSection id="notebook-card" title="Notebook photo to list" icon={Camera}
      keywords="notebook photo camera read handwriting list gemini google ai key picture scan"
      desc={st.has_key ? <>On · {st.month_photos} photo{st.month_photos === 1 ? "" : "s"} read this month</> : "Take a photo of the notebook page and get the list typed for you"}>
      <p className="mt-3 text-sm text-[#3E4F4C]">
        Your team taps <b>Notebook photo</b> (next to Paste list), takes a photo of the notebook page, and the items come up
        ready to check and add. Google Gemini reads the handwriting, in English or Hindi.
      </p>

      {st.has_key ? (
        <div className="mt-3 rounded-xl border border-[#BFE3D9] bg-[#EEF8F5] px-3 py-2.5 text-sm text-[#0F5F58]" data-testid="notebook-on">
          <div className="flex items-center gap-2"><Check size={16} /> Turned on · key ending in <b>{st.key_end || "…"}</b></div>
          <div className="mt-1 text-xs text-[#3E4F4C]">
            This month: {st.month_photos} photo{st.month_photos === 1 ? "" : "s"} read{st.month_photos ? <> · about ₹{cost} on your Google bill</> : null}.
            No limit: send as many photos as you like.
          </div>
        </div>
      ) : (
        <ol className="mt-3 list-decimal pl-5 space-y-1 text-sm text-[#3E4F4C]">
          <li>Open <b>aistudio.google.com</b> on a computer and sign in with your Google account.</li>
          <li>Press <b>Get API key</b> → <b>Create API key</b>, then copy it.</li>
          <li>In AI Studio, turn on <b>billing</b> (add your card). Google charges about ₹0.30 a photo, once a month.</li>
          <li>Paste the key below and press Save.</li>
        </ol>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <div className="flex-1 min-w-[220px]">
          <PasswordInput value={key} onChange={setKey} placeholder={st.has_key ? "Paste a new key to change it" : "Paste the Gemini key (AIza…)"}
            testid="notebook-key" autoComplete="off" className="w-full px-3 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm" />
        </div>
        <button type="button" disabled={busy || key.trim().length < 20} onClick={() => save({ key }, "Gemini key saved")} data-testid="notebook-key-save"
          className="pill-btn px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-40">Save</button>
        {st.has_key && (
          <button type="button" disabled={busy} onClick={() => save({ remove_key: true }, "Notebook photo turned off")} data-testid="notebook-key-remove"
            className="pill-btn inline-flex items-center gap-1.5 px-4 py-2.5 border border-[#D9E6E3] text-sm text-[#B04A3A]">
            <Trash2 size={14} /> Turn off
          </button>
        )}
      </div>
      <p className="mt-2 text-xs text-[#5B6F6B]">The key stays on your shop's server and is never shown on any phone. Photos are sent to Google only to read them.</p>

      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-[#5B6F6B]">Advanced: Gemini model</summary>
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <input value={model} onChange={(e) => setModel(e.target.value)} placeholder={st.default_model} data-testid="notebook-model"
            className="flex-1 min-w-[200px] px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-sm" />
          <button type="button" disabled={busy || model.trim() === (st.model || "")} onClick={() => save({ model }, "Model saved")}
            className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm disabled:opacity-40">Save model</button>
        </div>
        <p className="mt-1 text-xs text-[#5B6F6B]">Leave empty to use the usual one ({st.default_model}).</p>
      </details>
    </SettingsSection>
  );
}

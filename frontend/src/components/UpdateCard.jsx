import React, { useEffect, useState, useCallback } from "react";
import { toast } from "sonner";
import { Sparkles, KeyRound, Copy, RefreshCw } from "lucide-react";
import SettingsSection from "./SettingsSection";
import { api, formatApiError } from "../lib/api";
import { openExternal } from "../lib/device";
import { reloadToNewest } from "../lib/reload";
import { useMasterTwoStep, MASTER_TOKEN } from "../lib/master";

/** Controlled release (Stockbook Master): the server only puts in the one version approved here. */
function ReleasePin({ pin, onSaved }) {
  const twoStep = useMasterTwoStep(api);
  const [commit, setCommit] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (value) => {
    setBusy(true);
    try {
      const { data } = await api.put("/master/release-pin", { commit: value, password, code });
      onSaved(data.release_pin);
      setCommit(""); setPassword(""); setCode("");
      toast.success(data.release_pin ? "Approved: only this version will be put in" : "Controlled release off: the newest version is used");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const input = "w-full px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm";
  return (
    <div className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4 text-sm" data-testid="release-pin">
      <div className="font-semibold text-[#1A2E2C]">Controlled release</div>
      <p className="text-xs text-[#5B6F6B] mt-1">
        {pin ? <>On. Only the approved version <b>{pin.slice(0, 7)}</b> is put in. Anything newer on GitHub waits for your approval.</>
          : "Off. The newest version on GitHub is put in. Turn it on by approving one exact version (the full commit id)."}
      </p>
      <div className="mt-2 grid gap-2 sm:grid-cols-3">
        <input value={commit} onChange={(e) => setCommit(e.target.value.trim())} placeholder="Full commit id (40 letters)" className={`${input} sm:col-span-3 font-mono`} data-testid="release-pin-commit" />
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Master password" className={input} autoComplete="current-password" />
        {twoStep && <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="2-step code" inputMode="numeric" className={input} />}
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" disabled={busy || commit.length !== 40 || !password} onClick={() => save(commit)}
          className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">Approve this version</button>
        {pin && <button type="button" disabled={busy || !password} onClick={() => save("")}
          className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm disabled:opacity-50">Turn off</button>}
      </div>
    </div>
  );
}

/** Update Stockbook (the server): the server owner only — Stockbook Master, or the owner's shop
 *  before Master is set up. */
export default function UpdateCard() {
  const [version, setVersion] = useState(null);
  const [checking, setChecking] = useState(false);
  const [updating, setUpdating] = useState("");
  const loadVersion = useCallback(async (check = false) => {
    if (check) setChecking(true);
    try { const { data } = await api.get("/system/version", { params: { check } }); setVersion(data); return data; }
    catch { return null; }
    finally { if (check) setChecking(false); }
  }, []);
  useEffect(() => { loadVersion(true); }, [loadVersion]);
  const toggleAutoUpdate = async () => {
    const on = !version?.auto_update;
    try { const { data } = await api.put("/system/auto-update", { on }); setVersion((v) => ({ ...v, auto_update: data.auto_update })); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const [makingKey, setMakingKey] = useState(false);
  const makeAccessKey = async () => {
    setMakingKey(true);
    try { const { data } = await api.post("/system/access-key"); setVersion((v) => ({ ...v, access: data })); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setMakingKey(false); }
  };
  const updateNow = async () => {
    if (!window.confirm("Update Stockbook now?\n\nA safety backup is made first. Everyone can keep working: the other phones and computers switch to the new version by themselves.")) return;
    const before = version?.commit;
    try { await api.post("/system/update"); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail), { duration: 10000 }); return; }
    setUpdating("Starting…");
    const started = Date.now();
    const poll = async () => {
      let data = null;
      try { data = (await api.get("/system/version")).data; } catch { /* restarting */ }
      if (data?.update?.error) { setUpdating(""); toast.error(`Update failed: ${data.update.error}`, { duration: 15000 }); return; }
      if (data && data.commit && data.commit !== before && !data.update?.running) {
        setUpdating(""); toast.success("Stockbook is updated. Reloading…");
        setTimeout(() => reloadToNewest(), 1500);
        return;
      }
      if (data?.update?.step) setUpdating(data.update.step + "…");
      else if (!data) setUpdating("Restarting…");
      if (Date.now() - started > 10 * 60 * 1000) { setUpdating(""); toast.error("The update is taking long. Open this page again in a few minutes."); return; }
      setTimeout(poll, 3000);
    };
    setTimeout(poll, 2000);
  };

  if (!version) return null;
  return (
    <SettingsSection id="update-card" keywords="update version new app upgrade latest automatic auto by itself" title="Update Stockbook" icon={Sparkles}
      desc={<>Version: <b data-testid="version-commit">{version.commit || "unknown"}</b>
        {version.date && <> · {version.date}</>}
        {version.subject && <span className="block text-xs mt-0.5">Last change: {version.subject}</span>}
        {version.update_available && !updating && <span className="block text-[#B04A3A] font-medium mt-0.5">A new version is available — open to update.</span>}</>}>
      {version.can_update ? (
        <>
          <div className="mt-3 text-sm" data-testid="update-status">
            {updating ? <span className="text-[#0F766E] font-medium">Updating: {updating}</span>
              : version.update_available ? <span className="text-[#B04A3A] font-medium">A new version is available.</span>
              : version.latest ? <span className="text-[#115E59]">✓ This is the newest version.</span>
              : <span className="text-[#5B6F6B]">Couldn't check for a new version right now.</span>}
          </div>
          {version.access?.needs_key && !updating && (
            <div className="mt-3 rounded-xl border border-[#E8C9A0] bg-[#FBF3E8] p-3 sm:p-4 text-sm text-[#1A2E2C]" data-testid="access-key-box">
              <div className="font-semibold">GitHub needs to allow this server</div>
              <p className="mt-1 text-[#5B6F6B]">Your Stockbook code on GitHub is private, so the server needs its own key to get new versions. Do this once:</p>
              {!version.access.public_key ? (
                <button type="button" onClick={makeAccessKey} disabled={makingKey} data-testid="access-key-make"
                  className="pill-btn mt-3 inline-flex items-center gap-2 px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                  <KeyRound size={15} /> {makingKey ? "Making…" : "1. Make the server's key"}
                </button>
              ) : (
                <ol className="mt-2 space-y-2 list-decimal pl-5">
                  <li>
                    <button type="button" data-testid="access-key-copy"
                      onClick={() => navigator.clipboard?.writeText(version.access.public_key).then(() => toast.success("Key copied"), () => toast.error("Select the key below and copy it"))}
                      className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] bg-white text-sm"><Copy size={14} /> Copy the key</button>
                    <textarea readOnly value={version.access.public_key} rows={2} onFocus={(e) => e.target.select()} data-testid="access-key-text"
                      className="mt-2 w-full text-xs font-mono p-2 rounded-lg border border-[#D9E6E3] bg-white break-all" />
                  </li>
                  <li>
                    Open <button type="button" onClick={() => openExternal(version.access.add_url)} data-testid="access-key-github"
                      className="text-[#0F766E] font-semibold underline">GitHub → Add deploy key</button> (log in to GitHub if it asks).
                  </li>
                  <li>Title: <b>Stockbook server</b>. Paste the key in the <b>Key</b> box. Leave <b>Allow write access</b> off. Press <b>Add key</b>.</li>
                  <li>Come back here and press <b>Check again</b>.</li>
                </ol>
              )}
              <p className="mt-2 text-xs text-[#5B6F6B]">This key only lets the server read the code. Your data and passwords never go to GitHub.</p>
            </div>
          )}
          <div className="mt-4 flex flex-wrap gap-3">
            <button data-testid="update-now" onClick={updateNow} disabled={!!updating}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
              <Sparkles size={15} /> {updating ? "Updating…" : "Update now"}
            </button>
            <button data-testid="update-check" onClick={() => loadVersion(true)} disabled={checking || !!updating}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm disabled:opacity-50">
              <RefreshCw size={15} className={checking ? "animate-spin" : ""} /> Check again
            </button>
          </div>
          <p className="text-xs text-[#5B6F6B] mt-2">Works from a phone too. A safety backup is made first; your data is kept. Nobody has to stop working — every device switches to the new version by itself.</p>
          {version.release_pin !== undefined && localStorage.getItem(MASTER_TOKEN) !== null && (
            <ReleasePin pin={version.release_pin} onSaved={(p) => setVersion((v) => ({ ...v, release_pin: p }))} />
          )}
          {version.auto_update !== undefined && (
            <label className="mt-4 flex items-start gap-3 cursor-pointer">
              <input type="checkbox" checked={!!version.auto_update} onChange={toggleAutoUpdate} data-testid="auto-update" className="mt-1 h-4 w-4 accent-[#0F766E]" />
              <span className="text-sm text-[#1A2E2C]">
                Update by itself
                <span className="block text-xs text-[#5B6F6B]">As soon as a new version is out, Stockbook updates itself (safety backup first). Open phones and computers switch over at a quiet moment — no button to press.</span>
              </span>
            </label>
          )}
        </>
      ) : (
        <p className="text-xs text-[#5B6F6B] mt-2">{version.reason}</p>
      )}
    </SettingsSection>
  );
}

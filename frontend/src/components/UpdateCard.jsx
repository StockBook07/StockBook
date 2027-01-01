import React, { useEffect, useRef, useState, useCallback } from "react";
import { toast } from "sonner";
import { Sparkles, KeyRound, Fingerprint, Copy, RefreshCw } from "lucide-react";
import SettingsSection from "./SettingsSection";
import { api, formatApiError } from "../lib/api";
import { openExternal } from "../lib/device";
import { reloadToNewest } from "../lib/reload";
import { useMasterTwoStep } from "../lib/master";
import { quickApprove, quickUnlockOn } from "../lib/quickUnlock";

/** Controlled release (Stockbook Master): the server only puts in the one version approved here.
 *  newest: the newest version on GitHub {commit, date, title}; waits: it still needs the owner's yes.
 *  Approving needs only the Master password, or the fingerprint in the phone app; turning this off also needs the 2-step code. */
function ReleasePin({ pin, newest, waits, isNewer, busyUpdating, onSaved, onStarted, onMoved }) {
  const twoStep = useMasterTwoStep(api);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false); // "Turn off…" (or "Turn on…") was pressed
  const canApprove = !!newest?.commit && (waits || !pin);
  const [touch, setTouch] = useState(quickUnlockOn); // this phone can approve with its fingerprint or face
  const save = async (commit, update, byTouch) => {
    setBusy(true);
    try {
      const how = byTouch ? { phone: await quickApprove(api, commit) } : { password, code };
      const { data } = await api.put("/master/release-pin", { commit, ...how, update });
      setPassword(""); setCode(""); setOpen(false);
      toast.success(!data.release_pin ? "Controlled release off: the newest version is used"
        : data.started ? "Approved. The update has started." : "Controlled release is on");
      onSaved(data.release_pin, data.started);
      if (data.started) onStarted();
    } catch (err) {
      if (err.kind) { if (err.message) toast.error(err.message, { duration: 8000 }); }
      else toast.error(formatApiError(err.response?.data?.detail), { duration: 8000 });
      if (err.response?.status === 409) onMoved();
    } finally { setBusy(false); setTouch(quickUnlockOn()); }
  };
  const approve = (e) => { e.preventDefault(); if (approving && password && !busy) save(newest.commit, isNewer); };
  const input = "w-full px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm";
  const turningOff = open && !!pin;
  const approving = !turningOff && canApprove && (waits || open);
  const showForm = !busyUpdating && (turningOff || approving);
  return (
    <form onSubmit={approve} className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4 text-sm" data-testid="release-pin">
      <div className="font-semibold text-[#1A2E2C]">{waits ? "New version waiting" : "Controlled release"}</div>
      {waits && newest?.commit ? (
        <div className="mt-1" data-testid="release-waiting">
          <div className="text-[#1A2E2C] break-words">{newest.title || "Its name couldn't be read"}</div>
          <div className="text-xs text-[#5B6F6B] mt-0.5">{newest.date && <>{newest.date} · </>}<b>{newest.commit.slice(0, 7)}</b></div>
        </div>
      ) : (
        <p className="text-xs text-[#5B6F6B] mt-1">
          {pin ? <>On. Only the version you approved (<b>{pin.slice(0, 7)}</b>) is put in. Anything newer waits here for your approval.</>
            : "Off. The newest version is put in without asking you."}
        </p>
      )}
      {showForm && approving && touch && (
        <div className="mt-3">
          <button type="button" disabled={busy} onClick={() => save(newest.commit, isNewer, true)} data-testid="release-touch"
            className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">
            <Fingerprint size={16} /> {isNewer ? "Approve with fingerprint" : "Turn on with fingerprint"}</button>
          <div className="mt-3 text-xs text-[#5B6F6B]">Or use your password:</div>
        </div>
      )}
      {showForm && (
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Master password" aria-label="Master password" className={input} autoComplete="current-password" />
          {turningOff && twoStep && <input value={code} onChange={(e) => setCode(e.target.value.trim())} placeholder="2-step code" aria-label="2-step code" inputMode="numeric" autoComplete="one-time-code" className={input} />}
        </div>
      )}
      {!busyUpdating && (
        <div className="mt-3 flex flex-wrap gap-2">
          {approving && <button type="submit" disabled={busy || !password} data-testid="release-approve"
            className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">{isNewer ? "Approve and update" : "Turn on"}</button>}
          {turningOff && <button type="button" disabled={busy || !password || (twoStep && !code)} onClick={() => save("", false)} data-testid="release-off"
            className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm disabled:opacity-50">Turn off</button>}
          {!open && (pin || canApprove) && <button type="button" onClick={() => setOpen(true)} data-testid="release-open"
            className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm">{pin ? "Turn off…" : "Turn on…"}</button>}
          {open && <button type="button" onClick={() => { setOpen(false); setPassword(""); setCode(""); }}
            className="pill-btn px-4 py-2 text-sm">Cancel</button>}
        </div>
      )}
    </form>
  );
}

/** Update Stockbook (the server): only in Stockbook Master. */
export default function UpdateCard() {
  const [version, setVersion] = useState(null);
  const [checking, setChecking] = useState(true);
  const [checkFailed, setCheckFailed] = useState(false);
  const lastCheck = useRef(0); // an older check that answers late is ignored
  const [updating, setUpdating] = useState("");
  // Ask GitHub for a newer version: can take long or fail, so the card never waits for it
  const checkGitHub = useCallback(async () => {
    const mine = ++lastCheck.current;
    setChecking(true);
    setCheckFailed(false);
    let data = null;
    try { data = (await api.get("/system/version", { params: { check: true } })).data; } catch { /* shown below */ }
    if (mine !== lastCheck.current) return;
    if (data) setVersion(data);
    setCheckFailed(!data || (data.can_update && !data.latest));
    setChecking(false);
  }, []);
  useEffect(() => {
    let live = true;
    (async () => {
      try { const { data } = await api.get("/system/version"); if (live) setVersion(data); } catch { /* the check below may still answer */ }
      if (live) checkGitHub();
    })();
    return () => { live = false; };
  }, [checkGitHub]);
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
    try { await api.post("/system/update"); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail), { duration: 10000 }); return; }
    followUpdate();
  };
  // Show the steps of a started update until the new version runs
  const followUpdate = () => {
    const before = version?.commit;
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

  const canUpdate = !!version?.can_update;
  const note = updating ? null
    : checking ? { text: version ? "Checking for a new version…" : "Loading…", color: "text-[#5B6F6B]" }
    : checkFailed ? { text: version ? "Couldn't check for a new version right now." : "Couldn't reach the server right now.", color: "text-[#B04A3A]" }
    : version.waits_for_approval ? { text: "A newer version is waiting for your approval.", color: "text-[#8A5A12]" }
    : version.update_available ? { text: "A new version is available.", color: "text-[#B04A3A]" }
    : canUpdate ? { text: "✓ This is the newest version.", color: "text-[#115E59]" }
    : null;
  return (
    <SettingsSection id="update-card" keywords="update version new app upgrade latest automatic auto by itself" title="Update Stockbook" icon={Sparkles}
      right={checkFailed && !checking && !updating && (
        <button type="button" onClick={checkGitHub} data-testid="update-retry"
          className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] bg-white text-xs"><RefreshCw size={13} /> Try again</button>
      )}
      desc={<>
        {version && <>Version: <b data-testid="version-commit">{version.commit || "unknown"}</b></>}
        {version?.date && <> · {version.date}</>}
        {version?.subject && <span className="block text-xs mt-0.5">Last change: {version.subject}</span>}
        {note && <span className={`block font-medium mt-0.5 ${note.color}`}>{note.text}</span>}</>}>
      {!version ? null : canUpdate ? (
        <>
          <div className="mt-3 text-sm" data-testid="update-status">
            {updating ? <span className="text-[#0F766E] font-medium">Updating: {updating}</span>
              : note && <span className={`font-medium ${note.color}`}>{note.text}</span>}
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
            {(updating || !version.waits_for_approval) && ( /* a waiting version goes in with "Approve and update" below */
              <button data-testid="update-now" onClick={updateNow} disabled={!!updating}
                className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                <Sparkles size={15} /> {updating ? "Updating…" : "Update now"}
              </button>
            )}
            <button data-testid="update-check" onClick={checkGitHub} disabled={checking || !!updating}
              className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm disabled:opacity-50">
              <RefreshCw size={15} className={checking ? "animate-spin" : ""} /> Check again
            </button>
          </div>
          <p className="text-xs text-[#5B6F6B] mt-2">Works from a phone too. A safety backup is made first; your data is kept. Nobody has to stop working — every device switches to the new version by itself.</p>
          {version.release_pin !== undefined && (
            <ReleasePin pin={version.release_pin} newest={version.newest} waits={!!version.waits_for_approval} busyUpdating={!!updating}
              isNewer={!!(version.waits_for_approval || version.update_available)}
              onSaved={(p, started) => {
                setVersion((v) => ({ ...v, release_pin: p, ...(started && { waits_for_approval: false, update_available: true }) }));
                if (started) { lastCheck.current++; setChecking(false); } // an older look must not bring "waiting" back
                else checkGitHub();
              }}
              onStarted={followUpdate} onMoved={checkGitHub} />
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

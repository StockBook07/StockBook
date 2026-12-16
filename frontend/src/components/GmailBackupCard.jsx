import React, { useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { CheckCircle2, CloudUpload, Mail } from "lucide-react";
import PasswordInput from "./PasswordInput";
import SettingsSection from "./SettingsSection";

const when = (iso) => (iso ? new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
const mb = (n) => (n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

// Settings card: every 12 hours (12:00 AM and 12:00 PM) the whole Stockbook goes into the owner's Gmail (label "Stockbook Backup")
export default function GmailBackupCard() {
  const [st, setSt] = useState(null);
  const [user, setUser] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState("");

  const fill = (data) => { setSt(data); setUser(data.own_account ? data.user : ""); setPassword(""); };
  useEffect(() => {
    const load = () => api.get("/gbackup").then((r) => fill(r.data)).catch(() => {});
    load();
    window.addEventListener("stockbook-gmail-account", load); // saved in Team accounts
    return () => window.removeEventListener("stockbook-gmail-account", load);
  }, []);
  if (!st) return null;

  const save = async (on) => {
    setBusy("save");
    try {
      const { data } = await api.put("/gbackup/settings", { on, user: user.trim(), password: password ? password : null });
      fill(data);
      return data;
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); return null; }
    finally { setBusy(""); }
  };
  const backupNow = async () => {
    if (user.trim() || password) { if (!(await save(true))) return; }
    setBusy("now");
    try {
      const { data } = await api.post("/gbackup/now");
      fill(data);
      toast.success(`Backup saved in Gmail → ${data.label} (${mb(data.size)})`);
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      api.get("/gbackup").then((r) => fill(r.data)).catch(() => {});
    } finally { setBusy(""); }
  };

  // Checks the saved Gmail address + app password with Gmail itself (nothing is sent; no backup is made)
  const testLogin = async () => {
    // only what was typed is saved first; the On / Off switch stays as it is
    if (password || user.trim() !== (st.user || "")) { if (!(await save(st.on))) return; }
    setBusy("test");
    try {
      await api.post("/gmail-account/test");
      toast.success("Gmail accepted the app password — backups will work");
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally {
      setBusy("");
      api.get("/gbackup").then((r) => fill(r.data)).catch(() => {});
    }
  };

  const input = "w-full px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
  const ready = st.user && st.password_saved;

  return (
    <SettingsSection id="gmail-backup-card" keywords="gmail email backup google mail" title="Gmail backup" icon={CloudUpload}
      desc={st.error ? <span className="text-[#B04A3A]">Last try failed — open to fix it</span>
        : st.last_ok ? `Every 12 hours into your Gmail · last backup ${when(st.last_ok)}` : st.on ? "Every 12 hours into your Gmail · no backup yet" : "Off — every 12 hours into your Gmail"}
      right={
        <label className="inline-flex items-center gap-2 text-xs sm:text-sm cursor-pointer select-none" data-testid="gbackup-toggle" title="Every 12 hours (12 AM & 12 PM)">
          <input type="checkbox" checked={st.on} disabled={!!busy} onChange={(e) => save(e.target.checked)}
            className="w-[18px] h-[18px] accent-[#0F766E]" />
          <span className="hidden sm:inline">12 AM &amp; 12 PM</span><span className="sm:hidden">On</span>
        </label>}>
      <p className="text-sm text-[#5B6F6B]">
        All data and medicine photos go into your Gmail, in the label <b>{st.label}</b>, as one file{st.locked ? " locked with your backup password" : ""}.
        Every 12 hours — at 12:00 AM and 12:00 PM — the new backup replaces the old one; the old one goes to Gmail's Trash for 30 days, just in case.
      </p>

      <div className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4 text-sm" data-testid="gbackup-status">
        {st.last_ok ? (
          <div className="text-[#1A2E2C]">
            ✓ Last backup <b>{when(st.last_ok)}</b>{st.size ? ` · ${mb(st.size)}` : ""}{!st.photos && " · without photos (too big for Gmail)"}
          </div>
        ) : (
          <div className="text-[#5B6F6B]">No Gmail backup yet.</div>
        )}
        {st.on && ready && <div className="text-xs text-[#5B6F6B] mt-1">Next: {new Date().getHours() < 12 ? "today at 12:00 PM" : "tonight at 12:00 AM"}{!st.last_ok && " (the first one goes as soon as you turn it on)"}.</div>}
        <div className="text-xs mt-1" data-testid="gbackup-locked">
          {st.locked ? <span className="text-[#2E7D4F]">🔒 Locked with your backup password</span>
            : <span className="text-[#B04A3A]">Not locked: set a backup password (card below) so nobody can open it without you</span>}
        </div>
        {st.error && <div className="text-xs text-[#B04A3A] mt-1" data-testid="gbackup-error">Last try failed — {st.error}</div>}
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Gmail address</span>
          <input type="email" value={user} onChange={(e) => setUser(e.target.value)} autoComplete="off" data-testid="gbackup-user"
            placeholder={st.user && !st.own_account ? `${st.user} (same as alerts)` : "you@gmail.com"} className={`${input} mt-1`} />
        </label>
        <label className="text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Its app password (16 letters)</span>
          <PasswordInput value={password} onChange={setPassword} testid="gbackup-password" className={input} wrapClassName="mt-1"
            placeholder={st.password_saved ? "Saved — leave empty to keep it" : "abcd efgh ijkl mnop"} />
        </label>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <button onClick={() => save(true)} disabled={!!busy} data-testid="gbackup-save"
          className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">{busy === "save" ? "Saving…" : "Save"}</button>
        <button onClick={backupNow} disabled={!!busy || (!ready && !(user && password))} data-testid="gbackup-now"
          className="pill-btn inline-flex items-center gap-1.5 px-5 py-2 border border-[#D9E6E3] text-sm disabled:opacity-40">
          <Mail size={14} /> {busy === "now" ? "Backing up…" : "Back up now"}
        </button>
        <button onClick={testLogin} disabled={!!busy || (!ready && !(user && password))} data-testid="gbackup-test"
          title="Check the app password with Gmail, without making a backup"
          className="pill-btn inline-flex items-center gap-1.5 px-5 py-2 border border-[#D9E6E3] text-sm disabled:opacity-40">
          <CheckCircle2 size={14} /> {busy === "test" ? "Testing…" : "Test"}
        </button>
      </div>

      <div className="text-xs text-[#5B6F6B] mt-4 space-y-1.5">
        <p>
          <b>App password:</b> open <b>myaccount.google.com</b> → Security → turn on <b>2-Step Verification</b> → search <b>App passwords</b> →
          make one named "Stockbook" → copy the 16 letters here. You can also set it once in <b>Team accounts → Gmail app password</b>; it is then used here and for the alert emails.
        </p>
        <p>
          <b>If Stockbook ever breaks:</b> open Gmail → <b>{st.label}</b> → download the .zip → in Stockbook (new or repaired) open
          Settings → Backups → <b>Restore from a backup file</b> and choose it. Everything comes back.
        </p>
      </div>
    </SettingsSection>
  );
}

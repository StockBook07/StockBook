import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ShieldCheck, Download, KeyRound, History, AlertTriangle } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import PasswordInput from "./PasswordInput";
import { useMasterTwoStep } from "../lib/master";

// Stockbook Master → Server: the full server backup (every shop + the shop list, plans, Master login and
// feedback), locked with a backup password, checked after it is made, kept 14 days / 8 weeks / 12 months.
// Also Master's own record of what was done.

const card = "bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5 mt-3";
const btn = "pill-btn inline-flex items-center gap-1.5 px-4 py-2 bg-[#3B2F8F] text-white text-sm disabled:opacity-40";
const ghost = "pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D6D3EE] text-sm text-[#1E1A4D] hover:bg-[#F1EFFB] disabled:opacity-40";
const errText = (e) => formatApiError(e.response?.data?.detail);
const when = (iso) => { try { return iso ? new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "never"; } catch { return iso; } };
const mb = (n) => (n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(n < 10485760 ? 1 : 0)} MB`);
const fileDate = (name) => {
  const m = /(\d{4})-(\d{2})-(\d{2})_(\d{2})(\d{2})/.exec(name);
  return m ? when(`${m[1]}-${m[2]}-${m[3]}T${m[4]}:${m[5]}:00`) : name;
};

function PasswordForm({ min, isSet, onSaved }) {
  const [open, setOpen] = useState(!isSet);
  const [masterPw, setMasterPw] = useState("");
  const [pw, setPw] = useState("");
  const [again, setAgain] = useState("");
  const [code, setCode] = useState("");
  const twoStep = useMasterTwoStep(api);
  const [busy, setBusy] = useState(false);
  useEffect(() => setOpen(!isSet), [isSet]);
  const save = async () => {
    if (pw.length < min) { toast.error(`Use at least ${min} letters or numbers`); return; }
    if (pw !== again) { toast.error("The two backup passwords are not the same"); return; }
    setBusy(true);
    try {
      const { data } = await api.put("/master/backups/password", { master_password: masterPw, backup_password: pw, code: code.trim() });
      onSaved(data); setMasterPw(""); setPw(""); setAgain(""); setCode(""); setOpen(false);
      toast.success("Backup password saved. Write it down and keep it safe — without it a backup can't be opened.");
    } catch (e) { toast.error(errText(e)); }
    setBusy(false);
  };
  if (!open) {
    return <button type="button" className={ghost} onClick={() => setOpen(true)} data-testid="backup-password-change"><KeyRound size={14} /> Change backup password</button>;
  }
  return (
    <div className="mt-3 rounded-xl bg-[#F6F5FC] p-3 space-y-2" data-testid="backup-password-form">
      <p className="text-sm text-[#1E1A4D]">
        The backup password locks every full backup. <b>Write it on paper and keep it at home.</b> Nobody — not even
        Stockbook — can open a backup without it. It is not kept on the server.
      </p>
      <PasswordInput value={masterPw} onChange={setMasterPw} placeholder="Your Master password" testid="backup-master-password" autoComplete="current-password" className="w-full px-3 py-2 rounded-xl border border-[#D6D3EE] bg-white text-sm" />
      <PasswordInput value={pw} onChange={setPw} placeholder={`New backup password (at least ${min})`} testid="backup-new-password" className="w-full px-3 py-2 rounded-xl border border-[#D6D3EE] bg-white text-sm" />
      <PasswordInput value={again} onChange={setAgain} placeholder="Backup password again" testid="backup-new-password-again" className="w-full px-3 py-2 rounded-xl border border-[#D6D3EE] bg-white text-sm" />
      {twoStep && (
        <input value={code} onChange={(e) => setCode(e.target.value)} placeholder="6-digit code from your authenticator app" inputMode="numeric" autoComplete="one-time-code"
          data-testid="backup-2step-code" className="w-full px-3 py-2 rounded-xl border border-[#D6D3EE] bg-white text-sm" />
      )}
      <div className="flex gap-2">
        <button type="button" className={btn} onClick={save} disabled={busy || !masterPw || !pw || (twoStep && !code.trim())} data-testid="backup-password-save">{busy ? "Saving…" : "Save backup password"}</button>
        {isSet && <button type="button" className={ghost} onClick={() => setOpen(false)}>Cancel</button>}
      </div>
      {isSet && <p className="text-xs text-[#7A789A]">Older backups still need the old password.</p>}
    </div>
  );
}

export default function MasterBackups() {
  const [v, setV] = useState(null);
  const [busy, setBusy] = useState(false);
  const [log, setLog] = useState(null);
  const load = useCallback(() => {
    api.get("/master/backups").then((r) => setV(r.data)).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);
  const now = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/master/backups/now");
      setV(data);
      toast.success(data.status?.offsite_error ? "Backup made and checked (not copied off the server — see below)" : "Backup made and checked");
    } catch (e) { toast.error(errText(e)); load(); }
    setBusy(false);
  };
  const download = async (name) => {
    try {
      const { data } = await api.get(`/master/backups/file/${name}`, { responseType: "blob" });
      const url = URL.createObjectURL(data);
      const a = document.createElement("a");
      a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 5000);
    } catch (e) { toast.error("Download failed"); }
  };
  const showLog = () => api.get("/master/activity").then((r) => setLog(r.data.items)).catch(() => toast.error("Could not load"));
  if (!v) return null;
  const st = v.status || {};
  const old = v.age_hours == null || v.age_hours > 30;
  return (
    <>
      <div className={card} data-testid="master-backups">
        <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><ShieldCheck size={17} className="text-[#0F766E]" /> Full server backup</div>
        <p className="mt-1 text-sm text-[#5C5A7A]">
          Every shop, the list of shops and their plans, your Master login and the feedback — in one locked file, made
          every night and checked after it is made.
        </p>
        {!v.key.set ? (
          <div className="mt-3 flex items-start gap-2 text-sm text-[#92400E] bg-[#FEF3C7] rounded-xl p-3" data-testid="backup-not-set">
            <AlertTriangle size={16} className="mt-0.5 shrink-0" /> Not set up yet. Set a backup password to start full backups.
          </div>
        ) : (
          <div className="mt-3 text-sm space-y-1" data-testid="backup-status">
            <div className={old ? "text-[#B42318] font-semibold" : "text-[#0F766E]"}>
              {st.last_ok_at ? `Last good backup: ${when(st.last_ok_at)}${st.shops ? ` · ${st.shops} shop${st.shops === 1 ? "" : "s"}` : ""}` : "No backup made yet"}
            </div>
            {st.ok === false && st.error && <div className="text-[#B42318]">Last try failed: {st.error}</div>}
            {st.offsite === "copy-dir" && <div className="text-[#5C5A7A]">A copy is also in the off-server backup place.</div>}
            {st.offsite_error && <div className="text-[#B42318]">Not copied off the server: {st.offsite_error}</div>}
            {!v.offsite_set && <div className="text-[#5C5A7A]">No off-server backup place is set up yet: download the newest backup to a safe computer regularly.</div>}
            <div className="text-xs text-[#7A789A]">Password set {when(v.key.set_at)} · check code {v.key.fingerprint}</div>
          </div>
        )}
        <div className="mt-3 flex flex-wrap gap-2">
          {v.key.set && <button type="button" className={btn} onClick={now} disabled={busy} data-testid="backup-now">{busy ? "Backing up…" : "Back up now"}</button>}
          <PasswordForm min={v.min_password} isSet={v.key.set} onSaved={setV} />
        </div>
        {v.files.length > 0 && (
          <div className="mt-4">
            <div className="text-sm font-semibold text-[#1E1A4D]">Download to your computer</div>
            <p className="text-xs text-[#7A789A] mb-2">Keep one off the server every week. If the server is lost, its own backups are lost with it.</p>
            <ul className="divide-y divide-[#EEECF8] text-sm" data-testid="backup-files">
              {v.files.slice(0, 8).map((f) => (
                <li key={f.name} className="flex items-center justify-between py-1.5">
                  <span className="truncate">{fileDate(f.name)} · {mb(f.size)}</span>
                  <button type="button" className={ghost} onClick={() => download(f.name)} data-testid="backup-download"><Download size={14} /> Download</button>
                </li>
              ))}
            </ul>
          </div>
        )}
        {v.shops.length > 0 && (
          <details className="mt-3 text-sm">
            <summary className="cursor-pointer text-[#3B2F8F]">Each shop's own daily copy</summary>
            <ul className="mt-1 text-[#5C5A7A]">
              {v.shops.map((s) => <li key={s.id}>{s.name}: {s.last_daily ? fileDate(s.last_daily) : "none yet"}</li>)}
            </ul>
          </details>
        )}
      </div>
      <div className={card} data-testid="master-activity">
        <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><History size={16} /> What was done in Master</div>
        <p className="mt-1 text-sm text-[#5C5A7A]">A record of plans changed, shops deleted, feedback shown, backups and more (kept a year).</p>
        {log === null ? (
          <button type="button" className={`${ghost} mt-2`} onClick={showLog} data-testid="master-activity-show">Show</button>
        ) : (
          <ul className="mt-2 divide-y divide-[#EEECF8] text-sm max-h-72 overflow-auto">
            {log.length === 0 && <li className="py-1.5 text-[#7A789A]">Nothing yet.</li>}
            {log.map((i, n) => (
              <li key={n} className="py-1.5"><span className="text-[#7A789A]">{when(i.at)}</span> · {i.action}{i.detail ? ` — ${i.detail}` : ""}</li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

import React, { useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Lock } from "lucide-react";
import PasswordInput from "./PasswordInput";
import SettingsSection from "./SettingsSection";

const when = (iso) => (iso ? new Date(iso).toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" }) : "");

// Settings card: the shop's backup password. The Gmail backup and "Download full backup" are locked with it.
export default function BackupPasswordCard() {
  const [st, setSt] = useState(null);
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [mine, setMine] = useState("");
  const [busy, setBusy] = useState(false);
  const load = () => api.get("/backup/lock").then((r) => setSt(r.data)).catch(() => {});
  useEffect(() => { load(); }, []);
  if (!st) return null;

  const clear = () => { setPw(""); setPw2(""); setMine(""); };
  const save = async () => {
    if (pw !== pw2) { toast.error("The two backup passwords are not the same"); return; }
    setBusy(true);
    try {
      await api.put("/backup/lock", { admin_password: mine, password: pw });
      toast.success("Backup password saved. Write it on paper and keep it safe.");
      clear(); load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    if (!window.confirm("Stop locking backups? New backups will not be locked with a password.")) return;
    setBusy(true);
    try {
      await api.post("/backup/lock/remove", { admin_password: mine });
      toast.success("Backups are not locked any more");
      clear(); load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  const input = "w-full px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
  return (
    <SettingsSection id="backup-password-card" keywords="backup password lock encrypt gmail download" title="Backup password" icon={Lock}
      desc={st.broken ? <span className="text-[#B04A3A]">Set it again · backups are not locked now</span>
        : st.set ? `On · Gmail and downloaded backups are locked (since ${when(st.set_at)})`
        : <span className="text-[#B04A3A]">Off · backups are not locked</span>}>
      <p className="text-sm text-[#5B6F6B]">
        With a backup password, the Gmail backup and "Download full backup" are locked. Nobody can open them without this
        password, even if they get the file or your Gmail. Restoring asks for it.
      </p>
      {st.broken && (
        <div className="mt-3 rounded-2xl border border-[#E8B4AA] bg-[#FDF0EC] p-3 text-sm text-[#8A2E1F]" data-testid="backup-password-broken">
          <b>Please set the backup password again.</b> This server can't use the backup password saved earlier (for example after
          moving to a new server), so the Gmail backup and Download are stopped until you do: they are never sent unlocked. Older backups still open with the old password.
        </div>
      )}
      <div className="mt-3 rounded-2xl border border-[#F0D9A8] bg-[#FFF8E8] p-3 text-sm text-[#6B4E16]" data-testid="backup-password-warning">
        <b>Write it on paper and keep it safe.</b> If it is forgotten, locked backups can't be opened by anyone, not even Stockbook.
        After a change, older backups still open with the old password.
      </div>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">{st.set ? "New backup password" : "Backup password"} (at least {st.min_length})</span>
          <PasswordInput value={pw} onChange={setPw} testid="backup-lock-new" className={input} wrapClassName="mt-1" />
        </label>
        <label className="text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Type it again</span>
          <PasswordInput value={pw2} onChange={setPw2} testid="backup-lock-again" className={input} wrapClassName="mt-1" />
        </label>
        <label className="text-sm sm:col-span-2">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Your own login password</span>
          <PasswordInput value={mine} onChange={setMine} testid="backup-lock-mine" className={input} wrapClassName="mt-1" />
        </label>
      </div>
      <div className="mt-3 flex flex-wrap gap-2">
        <button onClick={save} disabled={busy || !pw || !mine} data-testid="backup-lock-save"
          className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">{st.set ? "Change backup password" : "Turn on"}</button>
        {st.set && (
          <button onClick={remove} disabled={busy || !mine} data-testid="backup-lock-remove"
            className="pill-btn px-5 py-2 border border-[#D9E6E3] text-sm text-[#B04A3A] disabled:opacity-40">Turn off</button>
        )}
      </div>
    </SettingsSection>
  );
}

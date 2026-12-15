import React, { useState } from "react";
import { toast } from "sonner";
import { KeyRound, Copy, Ban, History, X } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import PasswordInput from "./PasswordInput";

// Helping someone who forgot their password. Nobody can see a password (only a scrambled hash is kept), so the
// owner makes a temporary password (shown once) or sets a new one, after typing their own password again.

export const MIN_PASSWORD = 6;
const box = "w-full px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
const btn = "inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs text-[#1A2E2C] border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1] disabled:opacity-50";
const mainBtn = "pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50";

const when = (iso) => {
  const t = Date.parse(iso || "");
  return t ? new Date(t).toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "";
};

async function copyText(text) {
  try {
    if (window.StockbookAndroid) window.StockbookAndroid.copyText(text); // the phone app
    else await navigator.clipboard.writeText(text);
    toast.success("Copied");
  }
  catch { toast.error("Couldn't copy. Please write it down."); }
}

function Panel({ title, onClose, children, testid }) {
  return (
    <div className="mt-3 rounded-2xl border border-[#D9E6E3] bg-white p-3 sm:p-4" data-testid={testid}>
      <div className="flex items-center justify-between gap-2 mb-2">
        <div className="text-sm font-semibold text-[#1A2E2C]">{title}</div>
        <button type="button" onClick={onClose} className="p-1 rounded-full text-[#5B6F6B] hover:bg-[#F2F7F6]" title="Close"><X size={15} /></button>
      </div>
      {children}
    </div>
  );
}

/** Reset someone else's password: temporary (made by Stockbook) or a new one chosen by the owner. */
export function ResetPassword({ u, onDone, onClose }) {
  const [mode, setMode] = useState("temporary");
  const [mine, setMine] = useState("");
  const [pw, setPw] = useState("");
  const [mustChange, setMustChange] = useState(true);
  const [busy, setBusy] = useState(false);
  const [made, setMade] = useState(null); // the temporary password, shown once

  const save = async (e) => {
    e.preventDefault();
    if (mode === "set" && pw.length < MIN_PASSWORD) { toast.error(`Password must be at least ${MIN_PASSWORD} characters`); return; }
    setBusy(true);
    try {
      const { data } = await api.post(`/users/${u.id}/reset-password`, {
        admin_password: mine, mode, new_password: mode === "set" ? pw : null, must_change: mode === "set" ? mustChange : true,
      });
      setMine(""); setPw("");
      if (data.temporary_password) setMade(data.temporary_password);
      else { toast.success(`New password saved. ${u.name} is logged out everywhere.`); onDone(); }
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  if (made) {
    return (
      <Panel title={`Temporary password for ${u.name}`} onClose={() => { setMade(null); onDone(); }} testid={`temp-password-${u.id}`}>
        <p className="text-xs text-[#5B6F6B]">Give it to {u.name} now (tell them, or send it yourself). <b>It is shown only this once</b> and works for 48 hours. {u.name} chooses their own password when they log in with it.</p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="font-mono text-lg tracking-wider px-3 py-1.5 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] text-[#1A2E2C] select-all" data-testid={`temp-password-value-${u.id}`}>{made}</span>
          <button type="button" onClick={() => copyText(made)} className={btn} data-testid={`temp-password-copy-${u.id}`}><Copy size={13} /> Copy</button>
        </div>
        <p className="mt-2 text-xs text-[#5B6F6B]">{u.name} is logged out on every phone and computer. Entries waiting on their phone stay theirs and are sent after they log in again.</p>
        <button type="button" onClick={() => { setMade(null); onDone(); }} className={`${mainBtn} mt-3`}>Done</button>
      </Panel>
    );
  }
  return (
    <Panel title={`Reset password · ${u.name}`} onClose={onClose} testid={`reset-panel-${u.id}`}>
      <form onSubmit={save} className="space-y-3">
        <div className="flex flex-wrap gap-2 text-sm">
          <label className="inline-flex items-center gap-1.5"><input type="radio" checked={mode === "temporary"} onChange={() => setMode("temporary")} data-testid={`reset-mode-temp-${u.id}`} /> Make a temporary password</label>
          <label className="inline-flex items-center gap-1.5"><input type="radio" checked={mode === "set"} onChange={() => setMode("set")} data-testid={`reset-mode-set-${u.id}`} /> Set a new password</label>
        </div>
        {mode === "set" && (
          <div className="space-y-2">
            <PasswordInput testid={`reset-new-${u.id}`} value={pw} onChange={setPw} placeholder={`New password for ${u.name}`} className={box} autoComplete="new-password" />
            <label className="flex items-center gap-2 text-xs text-[#1A2E2C]">
              <input type="checkbox" checked={mustChange} onChange={(e) => setMustChange(e.target.checked)} data-testid={`reset-must-${u.id}`} />
              Ask {u.name} to choose their own password at the next login
            </label>
          </div>
        )}
        <div>
          <div className="text-xs text-[#5B6F6B] mb-1">Your own password (to confirm it is you)</div>
          <PasswordInput testid={`reset-mine-${u.id}`} value={mine} onChange={setMine} placeholder="Your password" className={box} autoComplete="current-password" required />
        </div>
        <button type="submit" disabled={busy || !mine} className={mainBtn} data-testid={`reset-save-${u.id}`}>{busy ? "Saving…" : mode === "temporary" ? "Make temporary password" : "Save new password"}</button>
      </form>
    </Panel>
  );
}

/** Change your own password (also used on the "choose your own password" screen). */
export function ChangeMyPassword({ onDone, onClose, title = "Change my password", currentLabel = "Current password" }) {
  const [f, setF] = useState({ current: "", next: "", again: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const save = async (e) => {
    e.preventDefault();
    if (f.next.length < MIN_PASSWORD) { toast.error(`Password must be at least ${MIN_PASSWORD} characters`); return; }
    if (f.next !== f.again) { toast.error("The two new passwords are not the same"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/auth/password", { current_password: f.current, new_password: f.next });
      if (data.token) localStorage.setItem("access_token", data.token); // this device stays logged in
      toast.success("Password changed. You are logged out on other phones and computers.");
      setF({ current: "", next: "", again: "" });
      onDone && onDone();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  const body = (
    <form onSubmit={save} className="space-y-2" data-testid="change-my-password">
      <PasswordInput testid="my-current-password" value={f.current} onChange={set("current")} placeholder={currentLabel} className={box} autoComplete="current-password" required />
      <PasswordInput testid="my-new-password" value={f.next} onChange={set("next")} placeholder={`New password (${MIN_PASSWORD} or more)`} className={box} autoComplete="new-password" required />
      <PasswordInput testid="my-new-password-again" value={f.again} onChange={set("again")} placeholder="New password again" className={box} autoComplete="new-password" required />
      <button type="submit" disabled={busy} className={mainBtn} data-testid="my-password-save">{busy ? "Saving…" : "Save password"}</button>
    </form>
  );
  return onClose ? <Panel title={title} onClose={onClose}>{body}</Panel> : body;
}

/** Block a login (owner types their password) or unblock it. */
export function BlockLogin({ u, onDone, onClose }) {
  const [mine, setMine] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.post(`/users/${u.id}/block`, { admin_password: mine });
      toast.success(`${u.name} is blocked and logged out everywhere`);
      onDone();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  return (
    <Panel title={`Block ${u.name}`} onClose={onClose} testid={`block-panel-${u.id}`}>
      <p className="text-xs text-[#5B6F6B] mb-2">{u.name} can't log in on any phone or computer until you unblock. Their entries and history stay.</p>
      <form onSubmit={save} className="space-y-2">
        <PasswordInput testid={`block-mine-${u.id}`} value={mine} onChange={setMine} placeholder="Your own password" className={box} autoComplete="current-password" required />
        <button type="submit" disabled={busy || !mine} className="pill-btn px-4 py-2 bg-[#B04A3A] text-white text-sm disabled:opacity-50" data-testid={`block-save-${u.id}`}><Ban size={13} className="inline mr-1" />Block</button>
      </form>
    </Panel>
  );
}

export async function unblockLogin(u, onDone) {
  try {
    await api.post(`/users/${u.id}/unblock`);
    toast.success(`${u.name} can log in again`);
    onDone();
  } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
}

/** Login history (right and wrong passwords) and password changes of one person. */
export function LoginHistory({ u, onClose }) {
  const [data, setData] = useState(null);
  React.useEffect(() => {
    api.get(`/users/${u.id}/history`).then((r) => setData(r.data)).catch((err) => toast.error(formatApiError(err.response?.data?.detail)));
  }, [u.id]);
  return (
    <Panel title={`History · ${u.name}`} onClose={onClose} testid={`history-panel-${u.id}`}>
      {!data ? <p className="text-xs text-[#5B6F6B]">Loading…</p> : (
        <div className="grid sm:grid-cols-2 gap-3 text-xs">
          <div>
            <div className="font-semibold text-[#1A2E2C] mb-1 flex items-center gap-1"><History size={13} /> Logins</div>
            {data.logins.length === 0 ? <p className="text-[#5B6F6B]">No logins yet.</p> : (
              <ul className="space-y-1">
                {data.logins.map((x, i) => (
                  <li key={i} className={x.ok ? "text-[#1A2E2C]" : "text-[#B04A3A]"}>
                    {x.ok ? "✓" : "✗"} {when(x.at)} · {x.ok ? "Logged in" : x.note || "Not allowed"}{x.label ? ` · ${x.label}` : ""}
                  </li>
                ))}
              </ul>
            )}
          </div>
          <div>
            <div className="font-semibold text-[#1A2E2C] mb-1 flex items-center gap-1"><KeyRound size={13} /> Password changes</div>
            {data.password_changes.length === 0 ? <p className="text-[#5B6F6B]">None yet.</p> : (
              <ul className="space-y-1">
                {data.password_changes.map((x, i) => (
                  <li key={i} className="text-[#1A2E2C]">{when(x.at)} · {x.action}{x.by_name ? ` (by ${x.by_name})` : ""}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </Panel>
  );
}

export function StatusChips({ u }) {
  const chips = [];
  if (u.blocked) chips.push(["Blocked", "bg-[#F7E9E4] text-[#B04A3A]"]);
  if (u.must_change) chips.push([u.temp_expired ? "Temporary password expired" : u.temp_until ? `Temporary password · until ${when(u.temp_until)}` : "Will choose own password", "bg-[#FFF4DC] text-[#8A5A00]"]);
  if (!chips.length) chips.push([u.last_login ? `Last login ${when(u.last_login)}` : "", "text-[#5B6F6B]"]);
  return (
    <span className="flex flex-wrap gap-1">
      {chips.filter(([t]) => t).map(([t, c]) => <span key={t} className={`text-[11px] px-2 py-0.5 rounded-full ${c}`}>{t}</span>)}
    </span>
  );
}


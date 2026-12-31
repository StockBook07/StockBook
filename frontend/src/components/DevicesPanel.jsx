import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Smartphone, Monitor, Tablet, LogOut, Ban, KeyRound, ShieldCheck, RefreshCw, User } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import PasswordInput from "./PasswordInput";
import { ResetPassword, ChangeMyPassword, MIN_PASSWORD } from "./StaffPasswordTools";

// Who is logged in on which phone or computer. base "" = this shop (its admin),
// or the address of another shop (the server owner looking at it).

function ago(iso) {
  const t = Date.parse(iso || "");
  if (!t) return "";
  const s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 600) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} hours ago`;
  const d = Math.round(s / 86400);
  return d === 1 ? "yesterday" : `${d} days ago`;
}

const day = (iso) => {
  const t = Date.parse(iso || "");
  return t ? new Date(t).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "";
};

function DeviceIcon({ label }) {
  const l = label || "";
  const Icon = /tablet|iPad/i.test(l) ? Tablet : /phone|iPhone/i.test(l) ? Smartphone : Monitor;
  return <Icon size={18} className="shrink-0 text-[#0F766E]" />;
}

const smallBtn = "inline-flex items-center gap-1 px-2.5 py-1 rounded-full border border-[#D9E6E3] bg-white text-xs text-[#1A2E2C] hover:bg-[#F2F7F6] disabled:opacity-50";

// The server owner sets a new password for someone in a shop (a shop owner chooses their own at the next login if ticked)
function ServerNewPassword({ u, base, onDone, onCancel }) {
  const [password, setPassword] = useState("");
  const owner = u.role === "admin"; // staff keep the password they are given
  const [mustChange, setMustChange] = useState(true);
  const [busy, setBusy] = useState(false);
  const save = async (e) => {
    e.preventDefault();
    if (password.length < MIN_PASSWORD) { toast.error(`Password must be at least ${MIN_PASSWORD} characters`); return; }
    setBusy(true);
    try {
      await api.post(`${base}/users/${u.id}/password`, { password, must_change: owner && mustChange });
      toast.success(`New password saved. ${u.name} is logged out everywhere and logs in with the new password.`);
      onDone();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); setBusy(false); }
  };
  return (
    <form onSubmit={save} className="mt-2 flex flex-wrap items-center gap-2" data-testid={`device-password-form-${u.id}`}>
      <PasswordInput testid={`device-password-${u.id}`} value={password} onChange={setPassword} placeholder="New password"
        className="w-48 px-3 py-1.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
      {owner && <label className="inline-flex items-center gap-1.5 text-xs text-[#1A2E2C]">
        <input type="checkbox" checked={mustChange} onChange={(e) => setMustChange(e.target.checked)} /> Must choose own at next login
      </label>}
      <button type="submit" disabled={busy} className={`${smallBtn} !bg-[#0F766E] !text-white !border-[#0F766E]`} data-testid={`device-password-save-${u.id}`}>Save</button>
      <button type="button" onClick={onCancel} className={smallBtn}>Cancel</button>
    </form>
  );
}

function NewPassword({ u, base, me, onDone, onCancel }) {
  if (base) return <ServerNewPassword u={u} base={base} onDone={onDone} onCancel={onCancel} />;
  if (me && u.id === me) return <ChangeMyPassword onDone={onDone} onClose={onCancel} />;
  return <ResetPassword u={u} onDone={onDone} onClose={onCancel} />;
}

export default function DevicesPanel({ base = "", me = null }) {
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState("");
  const [pwFor, setPwFor] = useState(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(`${base}/devices`);
      setData(data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  }, [base]);
  useEffect(() => { load(); }, [load]);

  const act = async (key, fn, done) => {
    setBusy(key);
    try { const res = await fn(); if (done) done(res?.data); await load(); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };

  const logoutDevice = (u, d) => act(`out-${d.id}`, () => api.post(`${base}/devices/${d.id}/logout`),
    () => toast.success(`${u.name} is logged out on ${d.label}`));
  const blockDevice = (u, d) => {
    if (!window.confirm(`Block ${d.label}?\n\n${u.name} is logged out on it, and nobody can log in to this shop on it until you unblock it.`)) return;
    act(`block-${d.id}`, () => api.post(`${base}/devices/${d.id}/block`), (res) => {
      if (res?.blocked) toast.success(`${d.label} is blocked`);
      else toast.success("Logged out. This device has an old version of the app, so it can't be blocked: give a new password to be sure.");
    });
  };
  const logoutAll = (u) => {
    const self = me && u.id === me;
    if (!window.confirm(self ? "Log yourself out on every other phone and computer?" : `Log ${u.name} out on every phone and computer?`)) return;
    act(`all-${u.id}`, () => api.post(`${base}/users/${u.id}/logout-all`), (res) => {
      if (res?.token) localStorage.setItem("access_token", res.token);
      toast.success(self ? "Logged out on every other device" : `${u.name} is logged out everywhere`);
    });
  };
  const unblock = (b) => act(`unblock-${b.device_id}`, () => api.post(`${base}/devices/unblock`, { device_id: b.device_id }),
    () => toast.success(`${b.label} can log in again`));

  if (!data) return <p className="mt-3 text-sm text-[#5B6F6B]">Loading…</p>;
  const roleName = { admin: "Admin", employee: "Employee", desk: "Desk" };
  return (
    <div className="mt-3 space-y-3" data-testid="devices-panel">
      <div className="flex items-start justify-between gap-2">
        <p className="text-xs text-[#5B6F6B]">
          Every phone and computer each person is logged in on. <b>Log out</b> one device, or <b>Block</b> it so it can't log in to this shop again.
          A device is known by the browser or app on it: if its data is cleared or the app is installed again, it shows as a new device, so also give a new password if you need to be sure.
        </p>
        <button type="button" onClick={load} className={smallBtn} title="Refresh" data-testid="devices-refresh"><RefreshCw size={12} /></button>
      </div>
      {data.users.map((u) => (
        <div key={u.id} className="rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-3" data-testid={`devices-user-${u.id}`}>
          <div className="flex flex-wrap items-center gap-2">
            <User size={15} className="text-[#5B6F6B]" />
            <span className="font-semibold text-sm text-[#1A2E2C]">{u.name}</span>
            <span className="text-xs text-[#5B6F6B]">{roleName[u.role] || u.role} · {u.username}</span>
            <span className="ml-auto flex flex-wrap gap-1.5">
              {u.devices.length > 0 && (
                <button type="button" disabled={!!busy} onClick={() => logoutAll(u)} className={smallBtn} data-testid={`devices-logout-all-${u.id}`}>
                  <LogOut size={12} /> Log out everywhere
                </button>
              )}
              <button type="button" disabled={!!busy} onClick={() => setPwFor(pwFor === u.id ? null : u.id)} className={smallBtn} data-testid={`devices-password-${u.id}`}>
                <KeyRound size={12} /> New password
              </button>
            </span>
          </div>
          {pwFor === u.id && <NewPassword u={u} base={base} me={me} onCancel={() => setPwFor(null)} onDone={() => { setPwFor(null); load(); }} />}
          {u.devices.length === 0 ? (
            <p className="mt-2 text-xs text-[#5B6F6B]">Not logged in anywhere.</p>
          ) : (
            <ul className="mt-2 space-y-2">
              {u.devices.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center gap-2 rounded-xl bg-white border border-[#E6EFED] px-3 py-2" data-testid={`device-${d.id}`}>
                  <DeviceIcon label={d.label} />
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-[#1A2E2C]">
                      {d.label}
                      {d.this && <span className="ml-2 text-[11px] px-2 py-0.5 rounded-full bg-[#E3F2EF] text-[#0F766E]">This device</span>}
                    </div>
                    <div className="text-xs text-[#5B6F6B]">
                      Last used {ago(d.last_seen)} · logged in {day(d.created_at)}{d.ip ? ` · ${d.ip}` : ""}
                    </div>
                  </div>
                  {!d.this && (
                    <span className="flex gap-1.5">
                      <button type="button" disabled={!!busy} onClick={() => logoutDevice(u, d)} className={smallBtn} data-testid={`device-logout-${d.id}`}>
                        <LogOut size={12} /> Log out
                      </button>
                      <button type="button" disabled={!!busy} onClick={() => blockDevice(u, d)} className={`${smallBtn} !text-[#B04A3A]`} data-testid={`device-block-${d.id}`}>
                        <Ban size={12} /> Block
                      </button>
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
      {data.blocked.length > 0 && (
        <div className="rounded-2xl border border-[#F0D9D3] bg-[#FBF3F0] p-3" data-testid="devices-blocked">
          <div className="text-sm font-semibold text-[#B04A3A] flex items-center gap-2"><Ban size={14} /> Blocked devices</div>
          <ul className="mt-2 space-y-2">
            {data.blocked.map((b) => (
              <li key={b.device_id} className="flex flex-wrap items-center gap-2 rounded-xl bg-white border border-[#F0D9D3] px-3 py-2">
                <DeviceIcon label={b.label} />
                <div className="min-w-0 flex-1">
                  <div className="text-sm text-[#1A2E2C]">{b.label}</div>
                  <div className="text-xs text-[#5B6F6B]">{b.user_name ? `Was ${b.user_name}'s · ` : ""}blocked {day(b.blocked_at)}</div>
                </div>
                <button type="button" disabled={!!busy} onClick={() => unblock(b)} className={smallBtn} data-testid={`device-unblock-${b.device_id}`}>
                  <ShieldCheck size={12} /> Unblock
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

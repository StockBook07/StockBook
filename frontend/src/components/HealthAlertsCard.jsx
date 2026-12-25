import React, { useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { ShieldCheck, ShieldAlert, Mail, RefreshCw, Check, AlertTriangle } from "lucide-react";
import PasswordInput from "./PasswordInput";
import SettingsSection from "./SettingsSection";

const when = (iso) => (iso ? new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");

// Settings card: what Stockbook checks by itself, what it found, and where alert emails go
export default function HealthAlertsCard() {
  const [st, setSt] = useState(null);
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState("");

  const fill = (data) => {
    setSt(data);
    setForm({ alert_email: data.alert_email || "", smtp_host: data.smtp_host || "smtp.gmail.com", smtp_port: data.smtp_port || 587,
      smtp_user: data.smtp_user || "", smtp_password: "" });
  };
  useEffect(() => {
    const load = () => api.get("/monitor").then((r) => fill(r.data)).catch(() => {});
    load();
    window.addEventListener("stockbook-gmail-account", load); // saved in Team accounts
    return () => window.removeEventListener("stockbook-gmail-account", load);
  }, []);
  if (!st || !form) return null;

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const save = async (e) => {
    e?.preventDefault();
    setBusy("save");
    try {
      const body = { ...form, smtp_port: Number(form.smtp_port) || 587, site_host: window.location.hostname,
        smtp_password: form.smtp_password ? form.smtp_password : null };
      const { data } = await api.put("/monitor/settings", body);
      fill(data);
      toast.success("Alert email saved — now tap Send test email");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };
  const test = async () => {
    setBusy("test");
    try {
      await api.post("/monitor/test-email");
      toast.success(`Test email sent to ${st.alert_email} — check your inbox (and Spam)`);
      const { data } = await api.get("/monitor"); setSt(data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };
  const setAuto = async (on) => {
    setBusy("auto");
    try {
      const { data } = await api.put("/monitor/auto", { on });
      setSt(data);
      toast.success(on ? "Automatic health check is on" : "Automatic health check is off");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };
  const checkLogins = async () => {
    setBusy("logins");
    try {
      const { data } = await api.post("/monitor/check-logins");
      setSt(data);
      const bad = (data.checks || []).filter((c) => !c.ok);
      if (bad.length) toast.error(bad.map((c) => `${c.service}: ${c.error}`).join(" · "));
      else toast.success("The Gmail backup and the alert emails can sign in");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };
  const checkNow = async () => {
    setBusy("check");
    try {
      const { data } = await api.post("/monitor/check");
      setSt(data);
      const n = data.last?.issues?.length || 0;
      if (n) toast.warning(`${n} problem${n === 1 ? "" : "s"} found`); else toast.success("All checks passed");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };

  const issues = st.last?.issues || [];
  const hoursSince = (iso) => (iso ? (Date.now() - new Date(iso).getTime()) / 3600000 : null);
  const checkStale = st.auto && st.last?.checked_at && hoursSince(st.last.checked_at) > (st.check_stale_hours || 2);
  const loginStale = st.login_checked_at && hoursSince(st.login_checked_at) > (st.login_stale_hours || 48);
  const checks = st.last?.checks || [];
  const input = "w-full px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";

  return (
    <SettingsSection id="health-card" keywords="health alert security threat email login attack check" title="Health & alerts" icon={issues.length ? ShieldAlert : ShieldCheck}
      desc={issues.length ? <span className="text-[#B04A3A] font-medium">{issues.length} problem{issues.length === 1 ? "" : "s"} found — open to see what to do</span>
        : <>{st.auto ? "Automatic check every 6 hours" : "Automatic check is off"}{st.last?.checked_at ? ` · all fine, checked ${when(st.last.checked_at)}` : ""}</>}>
      <p className="text-sm text-[#5B6F6B]">
        Stockbook checks the website, the phone app, the server, the data and the backups, and emails you before trouble,
        so you can download a backup in time.
      </p>

      {/* Automatic check on / off */}
      <div className="mt-4 rounded-2xl border border-[#D9E6E3] p-4 flex flex-wrap items-start justify-between gap-3" data-testid="health-auto">
        <div className="min-w-0 flex-1">
          <div className="text-sm font-semibold text-[#1A2E2C]">Automatic health check</div>
          <div className="text-xs text-[#5B6F6B] mt-0.5">
            {st.auto ? <>Full check every 6 hours — 12 AM, 6 AM, 12 PM and 6 PM{st.next_full ? <> · next <b>{when(st.next_full)}</b></> : null}.
              Threats (password guessing, a new admin login, lost data, server errors) are checked every 15 minutes and emailed right away.</>
              : "Off — nothing is checked or emailed by itself. Turn it on, or tap Check now."}
          </div>
        </div>
        <button type="button" role="switch" aria-checked={st.auto} onClick={() => setAuto(!st.auto)} disabled={!!busy}
          data-testid="health-auto-switch" title={st.auto ? "Turn off" : "Turn on"}
          className={`relative shrink-0 w-12 h-7 rounded-full transition-colors disabled:opacity-60 ${st.auto ? "bg-[#0F766E]" : "bg-[#B9CCC8]"}`}>
          <span className={`absolute top-0.5 left-0.5 w-6 h-6 rounded-full bg-white shadow transition-transform ${st.auto ? "translate-x-5" : ""}`} />
          <span className="sr-only">{st.auto ? "On" : "Off"}</span>
        </button>
      </div>

      {checkStale && (
        <div className="mt-4 rounded-2xl border border-[#E8B9AE] bg-[#FBEDE9] p-3 text-sm text-[#B04A3A] font-medium" data-testid="health-not-running">
          The automatic health check has not run since {when(st.last.checked_at)} — no alerts can be sent. Ask for help to restart Stockbook.
        </div>
      )}

      {/* What was found */}
      <div className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-sm text-[#1A2E2C] font-medium" data-testid="health-summary">
            {!st.last?.checked_at ? "Not checked yet" : issues.length ? `${issues.length} problem${issues.length === 1 ? "" : "s"} found` : "Everything looks fine"}
            {st.last?.checked_at && <span className="text-xs text-[#5B6F6B] font-normal"> · checked {when(st.last.checked_at)}</span>}
          </div>
          <button onClick={checkNow} disabled={!!busy} data-testid="health-check-now"
            className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 border border-[#D9E6E3] bg-white text-xs disabled:opacity-50">
            <RefreshCw size={13} className={busy === "check" ? "animate-spin" : ""} /> Check now
          </button>
        </div>
        {issues.length > 0 && (
          <div className="mt-3 space-y-2">
            {issues.map((i) => (
              <div key={i.key} className={`rounded-xl border p-3 text-sm ${i.level === "critical" ? "border-[#E8B9AE] bg-[#FBEDE9]" : "border-[#EAD9B0] bg-[#FBF5E6]"}`} data-testid={`health-issue-${i.key}`}>
                <div className="font-semibold text-[#1A2E2C] flex items-center gap-1.5">
                  <AlertTriangle size={14} className={i.level === "critical" ? "text-[#B04A3A]" : "text-[#A07A1E]"} /> {i.title}
                </div>
                <div className="text-[#41524F] mt-0.5">{i.detail}</div>
                <div className="text-[#1A2E2C] mt-1"><b>What to do:</b> {i.action}</div>
              </div>
            ))}
          </div>
        )}
        {checks.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {checks.map((c) => (
              <span key={c.name} className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-full text-[0.6875rem] border ${c.ok ? "bg-white border-[#D9E6E3] text-[#115E59]" : "bg-[#FBEDE9] border-[#E8B9AE] text-[#B04A3A]"}`}>
                {c.ok ? <Check size={11} /> : <AlertTriangle size={11} />} {c.name}
              </span>
            ))}
          </div>
        )}
        <div className="text-xs text-[#5B6F6B] mt-3">
          Checks: the website (page and app answering), phone app updates, free disk space, server memory, daily backups and the
          Gmail backup (and whether you downloaded one to your own computer this week), database damage, the https certificate,
          password-guessing attacks, server errors, new admin logins or admin password changes, and large amounts of data disappearing.
        </div>
      </div>

      {/* Where emails go */}
      <form onSubmit={save} className="mt-4 grid gap-3 sm:grid-cols-2" data-testid="alert-email-form">
        <label className="sm:col-span-2 text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Send alerts to (your email)</span>
          <input type="email" value={form.alert_email} onChange={set("alert_email")} placeholder="you@gmail.com" data-testid="alert-email" className={`${input} mt-1`} />
        </label>
        <label className="text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Gmail account that sends them</span>
          <input type="email" value={form.smtp_user} onChange={set("smtp_user")} placeholder="shop.account@gmail.com" autoComplete="off" data-testid="smtp-user" className={`${input} mt-1`} />
        </label>
        <label className="text-sm">
          <span className="text-xs uppercase tracking-wider text-[#5B6F6B]">Its app password (16 letters)</span>
          <PasswordInput value={form.smtp_password} onChange={(v) => setForm((f) => ({ ...f, smtp_password: v }))} testid="smtp-password" className={input} wrapClassName="mt-1"
            placeholder={st.password_saved ? "Saved — leave empty to keep it" : "abcd efgh ijkl mnop"} />
        </label>
        <details className="sm:col-span-2 text-xs text-[#5B6F6B]">
          <summary className="cursor-pointer">Not Gmail? Mail server settings</summary>
          <div className="mt-2 grid grid-cols-[1fr_6rem] gap-2">
            <input value={form.smtp_host} onChange={set("smtp_host")} placeholder="smtp.gmail.com" className={input} data-testid="smtp-host" />
            <input value={form.smtp_port} onChange={set("smtp_port")} inputMode="numeric" placeholder="587" className={input} data-testid="smtp-port" />
          </div>
        </details>
        <div className="sm:col-span-2 flex flex-wrap items-center gap-2">
          <button type="submit" disabled={!!busy} data-testid="alert-save" className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">
            {busy === "save" ? "Saving…" : "Save"}
          </button>
          <button type="button" onClick={test} disabled={!!busy || !st.email_ready} data-testid="alert-test"
            className="pill-btn inline-flex items-center gap-1.5 px-5 py-2 border border-[#D9E6E3] text-sm disabled:opacity-40">
            <Mail size={14} /> {busy === "test" ? "Sending…" : "Send test email"}
          </button>
          {st.email_ready && !st.email_error && st.email_at && <span className="text-xs text-[#115E59]">✓ last email sent {when(st.email_at)}</span>}
        </div>
        <div className="sm:col-span-2 text-xs flex flex-wrap items-center gap-2" data-testid="alert-login-status">
          {st.email_ready && st.login_ok === false && (
            <span className="text-[#B04A3A] font-semibold">Alert emails can't be sent — the login check failed: {st.login_error}</span>)}
          {st.email_ready && st.login_ok === true && !loginStale && <span className="text-[#115E59]">✓ login checked {when(st.login_checked_at)}</span>}
          {st.email_ready && loginStale && <span className="text-[#B04A3A]">Login not checked since {when(st.login_checked_at)}</span>}
          {st.email_ready && st.login_ok === null && <span className="text-[#5B6F6B]">Login not checked yet</span>}
          {st.email_ready && st.shared_gmail_login && <span className="text-[#5B6F6B]">· uses the shop's Gmail app password (Team accounts)</span>}
          {st.email_ready && (
            <button type="button" onClick={checkLogins} disabled={!!busy} data-testid="alert-check-logins"
              className="pill-btn px-3 py-1 border border-[#D9E6E3] bg-white text-xs disabled:opacity-40">{busy === "logins" ? "Checking…" : "Check login"}</button>)}
        </div>
        {st.email_held && <div className="sm:col-span-2 text-xs text-[#A07A1E]" data-testid="alert-held">{st.email_held}</div>}
        {st.email_error && <div className="sm:col-span-2 text-xs text-[#B04A3A]" data-testid="alert-error">Email failed — {st.email_error}</div>}
        {!st.email_ready && <div className="sm:col-span-2 text-xs text-[#B04A3A]">No alert email set yet — problems only show here until you add one.</div>}
      </form>
      <p className="text-xs text-[#5B6F6B] mt-3">
        App password for Gmail: open <b>myaccount.google.com</b> → Security → turn on <b>2-Step Verification</b> → search <b>App passwords</b> → make one named
        "Stockbook" → copy the 16 letters here (or set it once in Team accounts → Gmail app password). Your normal Gmail password will not work.
      </p>
    </SettingsSection>
  );
}

import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import QRCode from "qrcode";
import { MASTER_TOKEN } from "../lib/master";
import { Fingerprint, ShieldCheck, ShieldAlert, Smartphone, LogOut, Copy, KeyRound, History } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { canQuickUnlock, forgetQuickUnlock, quickUnlockOn, turnOnQuickUnlock } from "../lib/quickUnlock";
import PasswordInput from "./PasswordInput";

// Master → Account → Security: 2-step login (free authenticator app), recovery codes,
// the phones and computers Master is logged in on, and recent logins.

const box = "w-full px-3.5 py-2.5 rounded-xl border border-[#D6D3EE] bg-white text-[15px] focus:outline-none focus:ring-2 focus:ring-[#3B2F8F]/30";
const mainBtn = "pill-btn inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-[#3B2F8F] text-white text-sm font-medium disabled:opacity-50";
const lightBtn = "pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D6D3EE] text-xs text-[#1E1A4D] bg-white";
const card = "bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5";
const errText = (e) => formatApiError(e.response?.data?.detail);
const when = (iso) => { try { return new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }); } catch { return iso || ""; } };

function copy(text) {
  if (window.StockbookAndroid?.copyText) { window.StockbookAndroid.copyText(text); toast.success("Copied"); return; }
  navigator.clipboard?.writeText(text).then(() => toast.success("Copied"), () => toast.error("Couldn't copy"));
}

function RecoveryCodes({ codes, onDone }) {
  return (
    <div className="mt-3 rounded-xl border border-[#F5C451] bg-[#FFF9E8] p-3" data-testid="master-recovery-codes">
      <div className="font-semibold text-[#1E1A4D]">Your recovery codes</div>
      <p className="text-sm text-[#5C5A7A] mt-1">
        Write these on paper and keep them safe (not on this phone). If the phone is lost, one code logs you in instead of
        the 6-digit code. Each works once. <b>They are shown only now.</b>
      </p>
      <div className="mt-2 grid grid-cols-2 gap-1.5 font-mono text-[15px] text-[#1E1A4D]">
        {codes.map((c) => <span key={c} className="px-2 py-1 rounded-lg bg-white border border-[#E4E1F5]">{c}</span>)}
      </div>
      <div className="mt-3 flex gap-2">
        <button type="button" className={lightBtn} onClick={() => copy(codes.join("\n"))}><Copy size={13} /> Copy</button>
        <button type="button" className={mainBtn} onClick={onDone} data-testid="master-codes-done">I have written them down</button>
      </div>
    </div>
  );
}

function TurnOn({ onChanged }) {
  const [step, setStep] = useState("start"); // start / scan / codes
  const [pw, setPw] = useState("");
  const [setup, setSetup] = useState(null);
  const [qr, setQr] = useState("");
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState([]);
  const [busy, setBusy] = useState(false);
  const begin = async (e) => {
    e.preventDefault(); setBusy(true);
    try {
      const { data } = await api.post("/master/2step/start", { password: pw });
      setPw(""); setSetup(data); setStep("scan");
      setQr(await QRCode.toDataURL(data.uri, { margin: 1, width: 220 }));
    } catch (err) { toast.error(errText(err)); }
    setBusy(false);
  };
  const confirm = async (e) => {
    e.preventDefault(); setBusy(true);
    try {
      const { data } = await api.post("/master/2step/confirm", { code: code.trim() });
      setCodes(data.recovery_codes); setStep("codes"); setSetup(null); setQr("");
      toast.success("2-step login is on");
    } catch (err) { toast.error(errText(err)); }
    setBusy(false);
  };
  if (step === "codes") return <RecoveryCodes codes={codes} onDone={onChanged} />;
  if (step === "scan" && setup) {
    return (
      <form onSubmit={confirm} className="mt-3 space-y-3" data-testid="master-2step-scan">
        <ol className="list-decimal pl-5 text-sm text-[#5C5A7A] space-y-1">
          <li>Install a free authenticator app on your phone (e.g. Google Authenticator or Microsoft Authenticator).</li>
          <li>In the app tap <b>+</b> → <b>Scan a QR code</b> and scan this. On the same phone, tap <b>Open in the app</b> instead.</li>
          <li>Type the 6-digit code the app shows.</li>
        </ol>
        {qr && <img src={qr} alt="QR code for the authenticator app" className="w-52 h-52 rounded-xl border border-[#E4E1F5]" />}
        <div className="flex flex-wrap gap-2">
          <a href={setup.uri} className={lightBtn}>Open in the app</a>
          <button type="button" className={lightBtn} onClick={() => copy(setup.secret)}><Copy size={13} /> Copy the key instead</button>
        </div>
        <input className={box} inputMode="numeric" autoComplete="one-time-code" placeholder="6-digit code from the app"
          value={code} onChange={(e) => setCode(e.target.value)} data-testid="master-2step-code" required />
        <button type="submit" disabled={busy} className={mainBtn} data-testid="master-2step-confirm">{busy ? "Checking…" : "Turn on 2-step login"}</button>
      </form>
    );
  }
  return (
    <form onSubmit={begin} className="mt-3 space-y-2">
      <PasswordInput className={box} placeholder="Your Master password" value={pw} onChange={setPw} autoComplete="current-password" testid="master-2step-password" required />
      <button type="submit" disabled={busy || !pw} className={mainBtn} data-testid="master-2step-start"><ShieldCheck size={15} /> Set up 2-step login</button>
    </form>
  );
}

function WhenOn({ st, onChanged }) {
  const [open, setOpen] = useState(""); // "codes" / "off"
  const [f, setF] = useState({ password: "", code: "" });
  const [codes, setCodes] = useState([]);
  const [busy, setBusy] = useState(false);
  const go = async (e) => {
    e.preventDefault(); setBusy(true);
    try {
      if (open === "codes") {
        const { data } = await api.post("/master/2step/recovery-codes", f);
        setCodes(data.recovery_codes);
      } else {
        await api.post("/master/2step/off", f);
        toast.success("2-step login is off");
        onChanged();
      }
      setF({ password: "", code: "" }); setOpen("");
    } catch (err) { toast.error(errText(err)); }
    setBusy(false);
  };
  if (codes.length) return <RecoveryCodes codes={codes} onDone={() => { setCodes([]); onChanged(); }} />;
  return (
    <div className="mt-2">
      <div className="text-sm text-[#5C5A7A]">On since {when(st.since)} · {st.recovery_codes_left} recovery codes left</div>
      {st.recovery_codes_left <= 3 && <div className="mt-1 text-sm text-[#B04A3A]">Few recovery codes left: make new ones.</div>}
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" className={lightBtn} onClick={() => setOpen(open === "codes" ? "" : "codes")} data-testid="master-new-codes">New recovery codes</button>
        <button type="button" className={lightBtn} onClick={() => setOpen(open === "off" ? "" : "off")} data-testid="master-2step-off">Turn off</button>
      </div>
      {open && (
        <form onSubmit={go} className="mt-3 space-y-2">
          <PasswordInput className={box} placeholder="Your Master password" value={f.password} onChange={(v) => setF({ ...f, password: v })} autoComplete="current-password" required />
          <input className={box} placeholder="6-digit code (or a recovery code)" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} required />
          <button type="submit" disabled={busy} className={mainBtn}>{open === "codes" ? "Make new codes (old ones stop working)" : "Turn off 2-step login"}</button>
        </form>
      )}
    </div>
  );
}

/** Phones that open Master with their fingerprint or face. A computer only sees (and can remove) them. */
function QuickUnlockCard({ phones, twoStep, onChanged }) {
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ password: "", code: "" });
  const [busy, setBusy] = useState(false);
  const canTurnOn = canQuickUnlock() && !quickUnlockOn();
  if (!phones.length && !canTurnOn) return null;
  const turnOn = async (e) => {
    e.preventDefault(); setBusy(true);
    try { await turnOnQuickUnlock(api, f); toast.success("Fingerprint unlock is on"); setOpen(false); onChanged(); }
    catch (err) { if (!err.kind) toast.error(errText(err)); else if (err.message) toast.error(err.message); }
    setF({ password: "", code: "" }); setBusy(false);
  };
  const remove = async (p) => {
    if (!window.confirm(`Turn off fingerprint unlock on ${p.label}? It then needs the password (and code) again.`)) return;
    try {
      await api.post(`/master/phone/${p.id}/remove`);
      if (p.this) forgetQuickUnlock();
      toast.success("Turned off"); onChanged();
    } catch (err) { toast.error(errText(err)); }
  };
  return (
    <div className={card} data-testid="master-quick-unlock">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Fingerprint size={17} /> Fingerprint unlock</div>
      <p className="text-sm text-[#5C5A7A] mt-1">
        These phones open Master, and approve updates, with a fingerprint or face saved on the phone. Logging out there,
        or adding a new fingerprint to the phone, asks for the full login again.
      </p>
      {!!phones.length && (
        <ul className="mt-2 divide-y divide-[#EFEDF9]">
          {phones.map((p) => (
            <li key={p.id} className="py-2 flex items-center gap-3 text-sm">
              <div className="flex-1 min-w-0">
                <div className="text-[#1E1A4D] truncate">{p.label}{p.this && <span className="text-[#2E7D4F]"> · this one</span>}</div>
                <div className="text-xs text-[#8A88A6]">Since {when(p.since)} · last used {when(p.last_used)}</div>
              </div>
              <button type="button" className={lightBtn} onClick={() => remove(p)}>Turn off</button>
            </li>
          ))}
        </ul>
      )}
      {canTurnOn && !open && <button type="button" className={`${mainBtn} mt-3`} onClick={() => setOpen(true)} data-testid="master-quick-on">Turn on for this phone</button>}
      {canTurnOn && open && (
        <form onSubmit={turnOn} className="mt-3 space-y-2">
          <PasswordInput className={box} placeholder="Your Master password" value={f.password} onChange={(v) => setF({ ...f, password: v })} autoComplete="current-password" required />
          {twoStep && <input className={box} placeholder="6-digit code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} autoComplete="one-time-code" required />}
          <button type="submit" disabled={busy} className={mainBtn}>{busy ? "Waiting…" : "Turn on"}</button>
        </form>
      )}
    </div>
  );
}

export default function MasterSecurity() {
  const [st, setSt] = useState(null);
  const load = useCallback(() => api.get("/master/security").then((r) => setSt(r.data)).catch((e) => toast.error(errText(e))), []);
  useEffect(() => { load(); }, [load]);
  const endOne = async (d) => {
    try { await api.post(`/master/devices/${d.id}/logout`); toast.success("Logged out there"); load(); } catch (e) { toast.error(errText(e)); }
  };
  const endOthers = async () => {
    if (!window.confirm("Log Stockbook Master out on every other phone and computer?")) return;
    try { await api.post("/master/devices/logout-others"); toast.success("Logged out everywhere else"); load(); } catch (e) { toast.error(errText(e)); }
  };
  const endEverywhere = async () => {
    if (!window.confirm("Emergency: log Stockbook Master out on EVERY phone and computer, this one too? You then log in again with your password (and code).")) return;
    try {
      await api.post("/master/logout-everywhere");
    } catch (e) { /* logged out anyway below */ }
    localStorage.removeItem(MASTER_TOKEN);
    forgetQuickUnlock();
    window.location.reload();
  };
  if (!st) return null;
  const on = st.two_step.on;
  return (
    <div className="space-y-4" data-testid="master-security">
      <div className={card}>
        <div className="font-semibold text-[#1E1A4D] flex items-center gap-2">
          {on ? <ShieldCheck size={17} className="text-[#2E7D4F]" /> : <ShieldAlert size={17} className="text-[#B7791F]" />}
          2-step login {on ? <span className="text-[#2E7D4F]">· On</span> : <span className="text-[#B7791F]">· Off</span>}
        </div>
        <p className="text-sm text-[#5C5A7A] mt-1">
          {on ? "Logging in needs your password and the 6-digit code from your phone's authenticator app."
            : "Recommended: with it, someone who learns your password still can't open Master without your phone. Free, no SMS."}
        </p>
        {on ? <WhenOn st={st.two_step} onChanged={load} /> : <TurnOn onChanged={load} />}
      </div>

      <QuickUnlockCard phones={st.phones || []} twoStep={on} onChanged={load} />

      {!!(st.checks || []).length && (
        <div className={card} data-testid="master-security-checks">
          <div className="font-semibold text-[#1E1A4D]">Security checklist</div>
          <ul className="mt-2 space-y-1 text-sm">
            {st.checks.map((x, i) => (
              <li key={i} className="flex gap-2">
                <span className={x.ok === true ? "text-[#2E7D4F]" : x.ok === false ? "text-[#B04A3A]" : "text-[#8A88A6]"}>
                  {x.ok === true ? "✓" : x.ok === false ? "!" : "–"}</span>
                <span className={x.ok === false ? "text-[#B04A3A]" : x.ok === true ? "text-[#1E1A4D]" : "text-[#5C5A7A]"}>{x.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className={card}>
        <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Smartphone size={16} /> Logged-in devices</div>
        <p className="text-sm text-[#5C5A7A] mt-1">For safety, Master logs you out after {st.rules.hours} hours, or after {st.rules.idle_minutes} minutes without use.</p>
        <ul className="mt-2 divide-y divide-[#EFEDF9]">
          {st.devices.map((d) => (
            <li key={d.id} className="py-2 flex items-center gap-3 text-sm" data-testid="master-device">
              <div className="flex-1 min-w-0">
                <div className="text-[#1E1A4D] truncate">{d.label}{d.this && <span className="text-[#2E7D4F]"> · this one</span>}</div>
                <div className="text-xs text-[#8A88A6]">Since {when(d.since)} · last used {when(d.last_seen)}</div>
              </div>
              {!d.this && <button type="button" className={lightBtn} onClick={() => endOne(d)}><LogOut size={13} /> Log out</button>}
            </li>
          ))}
        </ul>
        <div className="mt-2 flex flex-wrap gap-2">
          {st.devices.length > 1 && <button type="button" className={lightBtn} onClick={endOthers} data-testid="master-logout-others"><LogOut size={13} /> Log out all others</button>}
          <button type="button" className={`${lightBtn} text-[#B04A3A]`} onClick={endEverywhere} data-testid="master-logout-everywhere"><LogOut size={13} /> Emergency: log out everywhere (also here)</button>
        </div>
      </div>

      <div className={card}>
        <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><History size={16} /> Recent logins</div>
        {st.failed_24h > 0 && <div className="mt-1 text-sm text-[#B04A3A]" data-testid="master-failed-logins">{st.failed_24h} failed tries in the last 24 hours. If that wasn't you, change your password and turn on 2-step login.</div>}
        <ul className="mt-2 space-y-1 text-sm">
          {st.logins.slice(0, 15).map((x, i) => (
            <li key={i} className="flex gap-2">
              <span className={x.ok ? "text-[#2E7D4F]" : "text-[#B04A3A]"}>{x.ok ? "✓" : "✗"}</span>
              <span className="text-[#1E1A4D]">{when(x.at)}</span>
              <span className="text-[#8A88A6] truncate">{x.label}{x.note ? ` · ${x.note}` : ""}</span>
            </li>
          ))}
          {!st.logins.length && <li className="text-[#8A88A6]">None yet</li>}
        </ul>
        {!!(st.steps || []).length && (
          <>
            <div className="mt-3 font-semibold text-[#1E1A4D] text-sm">Recent security steps</div>
            <ul className="mt-1 space-y-1 text-sm" data-testid="master-security-steps">
              {st.steps.map((x, i) => (
                <li key={i} className="flex gap-2">
                  <span className="text-[#1E1A4D] shrink-0">{when(x.at)}</span>
                  <span className="text-[#5C5A7A] truncate">{x.action}{x.detail ? ` · ${x.detail}` : ""}</span>
                </li>
              ))}
            </ul>
          </>
        )}
        <div className="mt-3 text-xs text-[#8A88A6] flex items-start gap-1.5"><KeyRound size={13} className="mt-0.5 shrink-0" />
          Lost your phone and the recovery codes? The 2-step login can be turned off only on the server itself (see the recovery guide).</div>
      </div>
    </div>
  );
}

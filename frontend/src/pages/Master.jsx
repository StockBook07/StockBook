import React, { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Crown, Store, Sparkles, Server, UserCog, LogOut, KeyRound, Smartphone, Mail, Download, Monitor, MessageSquare, Fingerprint } from "lucide-react";
import { api, API, formatApiError } from "../lib/api";
import { MASTER_TOKEN, MASTER_LOGIN_ENDED, onReturn } from "../lib/master";
import { canQuickUnlock, forgetQuickUnlock, quickLogin, quickUnlockOn, turnOnQuickUnlock } from "../lib/quickUnlock";
import PasswordInput from "../components/PasswordInput";
import InstallAppButton from "../components/InstallAppButton";
import MasterInstallButton, { canOfferDesktop } from "../components/MasterInstallButton";
import UpdateCard from "../components/UpdateCard";
import StorageCard, { PhoneAppOnServer } from "../components/StorageCard";
import HealthAlertsCard from "../components/HealthAlertsCard";
import FeedbackPanel from "../components/FeedbackPanel";
import NotebookCard from "../components/NotebookCard";
import { ShopsPanel } from "./OwnerShops";
import MasterSecurity from "../components/MasterSecurity";

// Stockbook Master: the server owner's own app (its own login and home-screen icon).
// Everything about the server and all shops is here; no shop login (not even the owner's shop) can open it.

const box = "w-full px-3.5 py-3 rounded-xl border border-[#D6D3EE] bg-white text-[15px] focus:outline-none focus:ring-2 focus:ring-[#3B2F8F]/30";
const mainBtn = "pill-btn w-full inline-flex items-center justify-center gap-2 px-5 py-3 bg-[#3B2F8F] text-white font-medium disabled:opacity-50";
const errText = (e) => formatApiError(e.response?.data?.detail);

function Brand({ small }) {
  return (
    <div className="flex items-center gap-2.5">
      <img src="/master/icons/icon-192.png" alt="" className={small ? "w-9 h-9 rounded-xl" : "w-14 h-14 rounded-2xl"} />
      <div>
        <div className={`font-serif font-bold leading-tight ${small ? "text-xl text-white" : "text-3xl text-[#1E1A4D]"}`}>Stockbook Master</div>
        {!small && <div className="text-sm text-[#5C5A7A]">Your server and all shops, in one place</div>}
      </div>
    </div>
  );
}

/** Once, on a new server: the owner's own shop login proves who they are, then the Master login is made. */
function MasterSetup({ onIn }) {
  const [f, setF] = useState({ shopUser: "", shopPassword: "", username: "", name: "", password: "", again: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === "string" ? v : v.target.value }));
  // Plain requests: they carry the shop login, which `api` never sends from here
  const post = async (path, body, token) => {
    const res = await fetch(`${API}${path}`, {
      method: "POST", body: JSON.stringify(body || {}),
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(formatApiError(data.detail));
    return data;
  };
  const submit = async (e) => {
    e.preventDefault();
    if (f.password !== f.again) { toast.error("The two new passwords are not the same"); return; }
    setBusy(true);
    let shop = null;
    try {
      shop = await post("/auth/login", { username: f.shopUser.trim(), password: f.shopPassword });
      const data = await post("/master/setup", { username: f.username.trim(), name: f.name.trim(), password: f.password }, shop.token);
      toast.success("Stockbook Master is ready");
      onIn(data);
    } catch (err) { toast.error(err.message); setBusy(false); }
    if (shop) post("/auth/logout", {}, shop.token).catch(() => {}); // the shop login was only needed for this
  };
  return (
    <form onSubmit={submit} className="space-y-3" data-testid="master-setup-form">
      <h1 className="font-semibold text-lg text-[#1E1A4D]">Set up Stockbook Master</h1>
      <p className="text-sm text-[#5C5A7A]">First, the admin login of your own shop (the first shop on this server):</p>
      <input className={box} placeholder="Your shop login" value={f.shopUser} onChange={set("shopUser")} autoCapitalize="none" autoCorrect="off"
        spellCheck={false} autoComplete="off" data-testid="master-setup-shop-user" required />
      <PasswordInput className={box} placeholder="Your shop password" value={f.shopPassword} onChange={set("shopPassword")} testid="master-setup-shop-password" required />
      <p className="text-sm text-[#5C5A7A] pt-1">Then choose your new Master login. Use a different password and keep it to yourself.</p>
      <input className={box} placeholder="Master login name (no spaces)" value={f.username} onChange={set("username")} autoCapitalize="none" autoCorrect="off"
        spellCheck={false} autoComplete="off" data-testid="master-setup-username" required />
      <input className={box} placeholder="Your name (optional)" value={f.name} onChange={set("name")} data-testid="master-setup-name" />
      <PasswordInput className={box} placeholder="New Master password (8 or more)" value={f.password} onChange={set("password")} testid="master-setup-password" required />
      <PasswordInput className={box} placeholder="Same password again" value={f.again} onChange={set("again")} testid="master-setup-again" required />
      <button type="submit" disabled={busy} className={mainBtn} data-testid="master-setup-submit">{busy ? "Setting up…" : "Set up"}</button>
    </form>
  );
}

function MasterLogin({ onIn, askNow }) {
  const [touch, setTouch] = useState(quickUnlockOn); // this phone opens with its fingerprint or face
  const [touching, setTouching] = useState(false);
  const asked = useRef(false);
  const unlock = useCallback(async () => {
    asked.current = true;
    setTouching(true);
    try { onIn(await quickLogin(api)); return; } catch (e) {
      const text = e.kind ? e.message : errText(e);
      if (text) toast.error(text);
    }
    setTouch(quickUnlockOn());
    setTouching(false);
  }, [onIn]);
  // Asks by itself once, when the app is opened (or comes back to the front); not right after "Log out"
  useEffect(() => {
    if (!askNow || !quickUnlockOn()) return undefined;
    const go = () => { if (!asked.current && !document.hidden) unlock(); };
    go();
    return onReturn(go);
  }, [askNow, unlock]);
  const [mode, setMode] = useState("login"); // login / forgot / code / twostep
  const [ticket, setTicket] = useState("");
  const [twoCode, setTwoCode] = useState("");
  const [exists, setExists] = useState(null);
  const [f, setF] = useState({ username: "", password: "", code: "", newPassword: "" });
  const [sentTo, setSentTo] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: typeof v === "string" ? v : v.target.value }));
  useEffect(() => { api.get("/master/setup").then((r) => setExists(r.data.exists)).catch(() => setExists(true)); }, []);

  const run = async (fn) => {
    setBusy(true);
    try { await fn(); } catch (e) { toast.error(errText(e)); }
    setBusy(false);
  };
  const login = (e) => {
    e.preventDefault();
    run(async () => after((await api.post("/master/login", { username: f.username.trim(), password: f.password })).data));
  };
  // With 2-step login on, the password gives only a ticket: the 6-digit code (or a recovery code) logs in
  const after = (data) => {
    if (data.two_step) { setTicket(data.ticket); setTwoCode(""); setMode("twostep"); return; }
    onIn(data);
  };
  const sendTwoStep = (e) => {
    e.preventDefault();
    run(async () => onIn((await api.post("/master/login/code", { ticket, code: twoCode.trim() })).data));
  };
  const sendCode = () => run(async () => {
    const { data } = await api.post("/master/forgot/start");
    setSentTo(data.to);
    setMode("code");
  });
  const setNew = (e) => {
    e.preventDefault();
    run(async () => {
      const { data } = await api.post("/master/forgot/verify", { code: f.code.trim(), password: f.newPassword });
      toast.success("New password saved");
      after(data);
    });
  };

  return (
    <div className="min-h-screen bg-[#F6F5FC] flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <Brand />
        <div className="mt-6 bg-white rounded-3xl border border-[#E4E1F5] p-5 sm:p-6 shadow-sm">
          {exists === false ? (
            <MasterSetup onIn={onIn} />
          ) : mode === "login" ? (
            <form onSubmit={login} className="space-y-3">
              <h1 className="font-semibold text-lg text-[#1E1A4D]" data-testid="master-login-title">Log in</h1>
              {touch && (
                <>
                  <button type="button" onClick={unlock} disabled={touching} className={mainBtn} data-testid="master-touch">
                    <Fingerprint size={18} /> {touching ? "Waiting…" : "Unlock with fingerprint"}</button>
                  <p className="text-center text-xs text-[#8A88A6]">or use your password</p>
                </>
              )}
              <input className={box} placeholder="Master login name" value={f.username} onChange={set("username")} autoFocus={!touch}
                autoCapitalize="none" autoCorrect="off" spellCheck={false} autoComplete="username" data-testid="master-username" required />
              <PasswordInput className={box} placeholder="Master password" value={f.password} onChange={set("password")}
                autoComplete="current-password" testid="master-password" required />
              <button type="submit" disabled={busy} className={mainBtn} data-testid="master-login">{busy ? "Logging in…" : "Log in"}</button>
              <button type="button" onClick={() => setMode("forgot")} className="w-full text-sm text-[#3B2F8F] font-medium py-1" data-testid="master-forgot">Forgot password?</button>
            </form>
          ) : mode === "twostep" ? (
            <form onSubmit={sendTwoStep} className="space-y-3" data-testid="master-twostep-form">
              <h1 className="font-semibold text-lg text-[#1E1A4D]">6-digit code</h1>
              <p className="text-sm text-[#5C5A7A]">Open the authenticator app on your phone and type the code for Stockbook Master. Lost the phone? Type one of your recovery codes.</p>
              <input className={box} placeholder="Code" inputMode="text" autoComplete="one-time-code" autoFocus value={twoCode}
                onChange={(e) => setTwoCode(e.target.value)} data-testid="master-twostep-code" required />
              <button type="submit" disabled={busy} className={mainBtn} data-testid="master-twostep-submit">{busy ? "Checking…" : "Log in"}</button>
              <button type="button" onClick={() => setMode("login")} className="w-full text-sm text-[#5C5A7A] py-1">Back</button>
            </form>
          ) : mode === "forgot" ? (
            <div className="space-y-3">
              <h1 className="font-semibold text-lg text-[#1E1A4D]">Forgot password</h1>
              <p className="text-sm text-[#5C5A7A]">A 6-digit code is sent to your health-alert email.</p>
              <button type="button" onClick={sendCode} disabled={busy} className={mainBtn} data-testid="master-send-code"><Mail size={16} /> {busy ? "Sending…" : "Send the code"}</button>
              <button type="button" onClick={() => setMode("login")} className="w-full text-sm text-[#5C5A7A] py-1">Back to log in</button>
            </div>
          ) : (
            <form onSubmit={setNew} className="space-y-3">
              <h1 className="font-semibold text-lg text-[#1E1A4D]">New password</h1>
              <p className="text-sm text-[#5C5A7A]">Code sent to <b>{sentTo}</b>. It works for 15 minutes.</p>
              <input className={box} placeholder="6-digit code" inputMode="numeric" value={f.code} onChange={set("code")} data-testid="master-code" required />
              <PasswordInput className={box} placeholder="New Master password (8 or more)" value={f.newPassword} onChange={set("newPassword")} testid="master-new-password" required />
              <button type="submit" disabled={busy} className={mainBtn} data-testid="master-set-password">{busy ? "Saving…" : "Save and log in"}</button>
              <button type="button" onClick={sendCode} disabled={busy} className="w-full text-sm text-[#3B2F8F] py-1">Send a new code</button>
            </form>
          )}
        </div>
        <p className="mt-4 text-center text-xs text-[#8A88A6]">Only for the owner of this Stockbook server. Shops log in at the normal Stockbook page.</p>
      </div>
    </div>
  );
}

/** The Master phone app (APK): its own purple icon; it updates itself like Stockbook. */
function MasterPhoneApp() {
  const [app, setApp] = useState(undefined);
  useEffect(() => { api.get("/system/storage").then((r) => setApp(r.data.master_app || {})).catch(() => setApp({})); }, []);
  const inApp = /StockbookApp/.test(window.navigator.userAgent);
  return (
    <div className="bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5" data-testid="master-phone-app">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Smartphone size={16} /> Master phone app</div>
      {inApp ? (
        <p className="mt-1 text-sm text-[#5C5A7A]">You are in the Master phone app. It updates itself: when a new version is out, it asks "Update now".</p>
      ) : app?.versionName ? (
        <>
          <p className="mt-1 text-sm text-[#5C5A7A]">An Android app with its own purple icon, apart from Stockbook. It updates itself, like Stockbook. Version {app.versionName}.</p>
          <a href="/api/app/StockbookMaster.apk" download data-testid="master-apk-download"
            className="pill-btn mt-3 inline-flex items-center gap-2 px-4 py-2 bg-[#3B2F8F] text-white text-sm">
            <Download size={15} /> Download the Master app
          </a>
          <p className="mt-2 text-xs text-[#5C5A7A]">Open this page on your Android phone, tap the button, then open the downloaded file and tap Install (allow "install unknown apps" for Chrome once).</p>
        </>
      ) : app !== undefined ? (
        <p className="mt-1 text-sm text-[#5C5A7A]">The Master phone app isn't on the server yet. It comes with the next phone app build, then shows here. Meanwhile: open <b>{window.location.host}/master</b> in Chrome and use Install app above.</p>
      ) : null}
    </div>
  );
}

/** The Master desktop app: Master installed on the computer, with its own window and crown icon. */
function MasterDesktopApp() {
  const standalone = window.matchMedia?.("(display-mode: standalone)").matches;
  return (
    <div className="bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5" data-testid="master-desktop-app">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Monitor size={16} /> Master desktop app</div>
      {standalone ? (
        <p className="mt-1 text-sm text-[#5C5A7A]">You are in the Master app. It always has the newest version: nothing to update by hand.</p>
      ) : canOfferDesktop() ? (
        <>
          <p className="mt-1 text-sm text-[#5C5A7A]">Put Master on this computer as its own program: purple crown icon, its own window, no browser bar. It always has the newest version.</p>
          <div className="mt-3"><MasterInstallButton /></div>
        </>
      ) : (
        <p className="mt-1 text-sm text-[#5C5A7A]">Open <b>{window.location.host}/master</b> on your computer (Chrome, Edge or Brave) and press <b>Install desktop app</b> at the top.</p>
      )}
    </div>
  );
}

function AccountPanel({ me, onOut, onToken }) {
  const [f, setF] = useState({ old: "", next: "", again: "" });
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const change = async (e) => {
    e.preventDefault();
    if (f.next !== f.again) { toast.error("The two new passwords are not the same"); return; }
    setBusy(true);
    try {
      const { data } = await api.put("/master/password", { old_password: f.old, new_password: f.next });
      onToken(data.token);
      setF({ old: "", next: "", again: "" });
      toast.success("Password changed. Master is logged out on other phones and computers.");
    } catch (err) { toast.error(errText(err)); }
    setBusy(false);
  };
  return (
    <div className="space-y-4">
      <div className="bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5">
        <div className="text-sm text-[#5C5A7A]">Logged in as</div>
        <div className="text-lg font-semibold text-[#1E1A4D]" data-testid="master-me">{me.name} <span className="text-sm font-normal text-[#5C5A7A]">({me.username})</span></div>
        <div className="mt-3 flex flex-wrap gap-2 items-center">
          {!canOfferDesktop() && <InstallAppButton />}
          <button type="button" onClick={onOut} data-testid="master-logout"
            className="pill-btn inline-flex items-center gap-2 px-4 py-2 border border-[#D6D3EE] text-sm"><LogOut size={15} /> Log out</button>
        </div>
      </div>
      <MasterSecurity />
      <MasterDesktopApp />
      <MasterPhoneApp />
      <form onSubmit={change} className="bg-white rounded-2xl border border-[#E4E1F5] p-4 sm:p-5 space-y-3">
        <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><KeyRound size={16} /> Change Master password</div>
        <PasswordInput className={box} placeholder="Old password" value={f.old} onChange={set("old")} autoComplete="current-password" testid="master-old-password" required />
        <PasswordInput className={box} placeholder="New password (8 or more)" value={f.next} onChange={set("next")} testid="master-next-password" required />
        <PasswordInput className={box} placeholder="New password again" value={f.again} onChange={set("again")} testid="master-again-password" required />
        <button type="submit" disabled={busy} className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#3B2F8F] text-white text-sm disabled:opacity-50" data-testid="master-change-password">
          {busy ? "Saving…" : "Change password"}
        </button>
      </form>
    </div>
  );
}

const TABS = [
  { id: "shops", label: "Shops", icon: Store },
  { id: "updates", label: "Updates", icon: Sparkles },
  { id: "feedback", label: "Feedback", icon: MessageSquare },
  { id: "server", label: "Server", icon: Server },
  { id: "account", label: "Account", icon: UserCog },
];

function Unread({ n, corner }) {
  if (!n) return null;
  return (
    <span data-testid="feedback-unread" aria-label={`${n} new`}
      className={`min-w-[1.125rem] h-[1.125rem] px-1 rounded-full bg-[#DC2626] text-white text-[0.6875rem] font-semibold leading-[1.125rem] text-center ${corner ? "absolute -top-1.5 -right-2.5" : ""}`}>{n > 99 ? "99+" : n}</span>
  );
}

/** Right after a full login in the phone app: "Use your fingerprint next time?" */
function QuickUnlockOffer({ ticket, onDone }) {
  const [busy, setBusy] = useState(false);
  const yes = async () => {
    setBusy(true);
    try { await turnOnQuickUnlock(api, { ticket }); toast.success("Done. Next time, just use your fingerprint."); onDone(); }
    catch (e) { const text = e.kind ? e.message : errText(e); if (text) toast.error(text); setBusy(false); }
  };
  return (
    <div className="mb-5 bg-white rounded-2xl border border-[#D6D3EE] p-4" data-testid="master-touch-offer">
      <div className="font-semibold text-[#1E1A4D] flex items-center gap-2"><Fingerprint size={18} /> Use your fingerprint next time?</div>
      <p className="mt-1 text-sm text-[#5C5A7A]">Master then opens, and approves updates, with the fingerprint or face saved on this phone. Anyone whose fingerprint or face is saved on this phone can do the same.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <button type="button" onClick={yes} disabled={busy} data-testid="master-touch-yes" className="pill-btn px-4 py-2 bg-[#3B2F8F] text-white text-sm disabled:opacity-50">{busy ? "Waiting…" : "Turn on"}</button>
        <button type="button" onClick={onDone} disabled={busy} className="pill-btn px-4 py-2 text-sm text-[#5C5A7A]">Not now</button>
      </div>
    </div>
  );
}

function MasterHome({ me, onOut, onToken, ticket, onOffered }) {
  const [tab, setTab] = useState(() => sessionStorage.getItem("master-tab") || "shops");
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (tab === "feedback") return undefined; // the tab itself loads the list and sets the count
    const count = () => api.get("/master/feedback/unread").then((r) => setUnread(r.data.unread)).catch(() => {});
    count();
    return onReturn(count);
  }, [tab]);
  const pick = (t) => { setTab(t); sessionStorage.setItem("master-tab", t); window.scrollTo(0, 0); };
  return (
    <div className="min-h-screen bg-[#F6F5FC] pb-24 md:pb-10">
      <header className="bg-[#2A2170] text-white">
        <div className="max-w-4xl mx-auto px-4 py-3 flex items-center justify-between gap-3">
          <Brand small />
          <div className="flex items-center gap-3">
            <span className="hidden sm:inline-flex items-center gap-1.5 text-sm text-[#D9D5FF]"><Crown size={15} className="text-[#F5C451]" /> {me.name}</span>
            <MasterInstallButton dark />
          </div>
        </div>
        <nav className="hidden md:flex max-w-4xl mx-auto px-3 gap-1">
          {TABS.map((t) => (
            <button key={t.id} type="button" onClick={() => pick(t.id)} data-testid={`master-tab-${t.id}`}
              className={`inline-flex items-center gap-2 px-4 py-2.5 text-sm rounded-t-xl ${tab === t.id ? "bg-[#F6F5FC] text-[#2A2170] font-semibold" : "text-[#D9D5FF] hover:bg-white/10"}`}>
              <t.icon size={16} /> {t.label}{t.id === "feedback" && <Unread n={unread} />}
            </button>
          ))}
        </nav>
      </header>
      <main className="max-w-4xl mx-auto px-3 sm:px-4 py-5">
        {ticket && <QuickUnlockOffer ticket={ticket} onDone={onOffered} />}
        {tab === "shops" && (
          <>
            <h2 className="font-serif font-bold text-2xl text-[#1E1A4D] mb-1">All shops</h2>
            <p className="text-sm text-[#5C5A7A] mb-4">Every shop on your server. Each shop sees only its own data.</p>
            <ShopsPanel />
          </>
        )}
        {tab === "updates" && (
          <>
            <h2 className="font-serif font-bold text-2xl text-[#1E1A4D] mb-1">Updates</h2>
            <p className="text-sm text-[#5C5A7A]">New versions of Stockbook, for every shop at once.</p>
            <UpdateCard />
            <div className="mt-3 bg-white rounded-2xl border border-[#D9E6E3] px-4 py-4 sm:px-5">
              <div className="font-serif font-bold text-xl text-[#1A2E2C] flex items-center gap-2"><Smartphone size={18} className="text-[#0F766E]" /> Android phone app</div>
              <p className="text-sm text-[#5B6F6B] mt-1">The copy of the phone app that shops download from your server.</p>
              <PhoneAppOnServer />
            </div>
          </>
        )}
        {tab === "feedback" && (
          <>
            <h2 className="font-serif font-bold text-2xl text-[#1E1A4D] mb-1">Feedback</h2>
            <p className="text-sm text-[#5C5A7A] mb-4">What shops wrote to you. Only you can see this.</p>
            <FeedbackPanel onSeen={setUnread} />
          </>
        )}
        {tab === "server" && (
          <>
            <h2 className="font-serif font-bold text-2xl text-[#1E1A4D] mb-1">Server</h2>
            <p className="text-sm text-[#5C5A7A]">Space, health alerts, the email that sends codes, and photo reading.</p>
            <StorageCard canDeletePhotos={false} />
            <HealthAlertsCard />
            <NotebookCard />
          </>
        )}
        {tab === "account" && <AccountPanel me={me} onOut={onOut} onToken={onToken} />}
      </main>
      <nav className="md:hidden fixed bottom-0 inset-x-0 bg-white border-t border-[#E4E1F5] grid grid-cols-5 pb-[env(safe-area-inset-bottom)]">
        {TABS.map((t) => (
          <button key={t.id} type="button" onClick={() => pick(t.id)} data-testid={`master-mtab-${t.id}`}
            className={`flex flex-col items-center gap-0.5 py-2 text-xs ${tab === t.id ? "text-[#3B2F8F] font-semibold" : "text-[#7A789A]"}`}>
            <span className="relative"><t.icon size={20} />{t.id === "feedback" && <Unread n={unread} corner />}</span> {t.label}
          </button>
        ))}
      </nav>
    </div>
  );
}

export default function Master() {
  const [me, setMe] = useState(undefined); // undefined: checking, null: logged out
  const check = useCallback(() => {
    if (!localStorage.getItem(MASTER_TOKEN)) { setMe(null); return; }
    api.get("/master/me").then((r) => setMe(r.data)).catch((e) => {
      if (e.response?.status === 401) { localStorage.removeItem(MASTER_TOKEN); setMe(null); }
      else setMe(null);
    });
  }, []);
  useEffect(() => { check(); }, [check]);
  useEffect(() => {
    const ended = () => {
      if (!localStorage.getItem(MASTER_TOKEN)) return;
      localStorage.removeItem(MASTER_TOKEN);
      setMe(null);
      toast.info("You were logged out of Stockbook Master (for safety, after 30 minutes without use). Please log in again.");
    };
    window.addEventListener(MASTER_LOGIN_ENDED, ended);
    return () => window.removeEventListener(MASTER_LOGIN_ENDED, ended);
  }, []);
  // Typing or tapping counts as use: while the owner works on a screen, the login is kept alive
  // (a quiet check every few minutes), so a long form is never lost to the 30-minute rule.
  useEffect(() => {
    if (!me) return undefined;
    let used = false;
    const mark = () => { used = true; };
    const events = ["keydown", "pointerdown", "input"];
    events.forEach((e) => window.addEventListener(e, mark, { passive: true }));
    const timer = setInterval(() => {
      if (used && document.visibilityState === "visible") { used = false; api.get("/master/me").catch(() => {}); }
    }, 4 * 60 * 1000);
    return () => { clearInterval(timer); events.forEach((e) => window.removeEventListener(e, mark)); };
  }, [me]);
  const [ticket, setTicket] = useState(""); // after a full login in the phone app: may turn on its fingerprint
  const [loggedOut, setLoggedOut] = useState(false);
  const onIn = useCallback((data) => {
    localStorage.setItem(MASTER_TOKEN, data.token);
    setTicket(data.phone_ticket && canQuickUnlock() && !quickUnlockOn() ? data.phone_ticket : "");
    check();
  }, [check]);
  const onOut = () => {
    api.post("/master/logout").catch(() => {}).finally(() => { localStorage.removeItem(MASTER_TOKEN); forgetQuickUnlock(); setLoggedOut(true); setMe(null); });
  };
  const onToken = (t) => localStorage.setItem(MASTER_TOKEN, t);
  if (me === undefined) return null;
  return me ? <MasterHome me={me} onOut={onOut} onToken={onToken} ticket={ticket} onOffered={() => setTicket("")} /> : <MasterLogin onIn={onIn} askNow={!loggedOut} />;
}

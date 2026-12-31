import React, { useEffect, useState } from "react";
import { useAuth, KNOWN_DEVICE } from "../context/AuthContext";
import { useNavigate, Navigate, Link } from "react-router-dom";
import { api, formatApiError } from "../lib/api";
import { Eye, EyeOff, ShieldCheck, Pill, HeartPulse, LogIn, Store, ChevronRight } from "lucide-react";
import LoginBox from "../components/LoginBox";
import { allFine } from "../lib/loginBoxes";
import Logo, { LogoMark } from "../components/Logo";


const INPUT = "w-full px-4 py-3 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E]";
const LABEL = "block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2";
const MAIN_BTN = "pill-btn w-full px-6 py-3.5 font-semibold bg-gradient-to-r from-[#14998A] to-[#0F766E] text-white shadow-[0_8px_20px_-8px_rgba(15,118,110,0.6)] hover:from-[#0F766E] hover:to-[#115E59] disabled:opacity-50 transition-colors";

function Field({ label, testid, ...props }) {
  return (
    <div>
      <label className={LABEL}>{label}</label>
      <input data-testid={testid} className={INPUT} required {...props} />
    </div>
  );
}

function PasswordField({ label = "Password", testid, value, onChange, autoComplete = "current-password", placeholder = "••••••••" }) {
  const [show, setShow] = useState(false);
  return (
    <div>
      <label className={LABEL}>{label}</label>
      <div className="relative">
        <input data-testid={testid} type={show ? "text" : "password"} autoComplete={autoComplete} value={value}
          onChange={onChange} required className={`${INPUT} pr-12`} placeholder={placeholder} />
        <button type="button" data-testid={`${testid}-toggle`} onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"}
          className="absolute right-3 top-1/2 -translate-y-1/2 text-[#5B6F6B] hover:text-[#1A2E2C]">
          {show ? <EyeOff size={18} /> : <Eye size={18} />}
        </button>
      </div>
    </div>
  );
}

const known = () => { try { return localStorage.getItem(KNOWN_DEVICE) === "1"; } catch { return true; } };

const TITLES = {
  welcome: ["Welcome to Stockbook", "Do you already have an account?"],
  login: ["Welcome back", "Log in with your username, mobile number or email."],
  signup: ["Create your shop's account", ""],
  signupCode: ["Check your email", ""],
  forgot: ["Need help logging in?", "Shop owner: we'll email you your username, and a code to set a new password."],
  forgotCode: ["Set a new password", ""],
};

export default function Login() {
  const { user, login, accept } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState(() => (known() ? "login" : "welcome")); // welcome (nobody has logged in here yet) / login / signup / signupCode / forgot / forgotCode
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [shop, setShop] = useState({ shop_name: "", owner_name: "", mobile: "", email: "", username: "" });
  const [helpEmail, setHelpEmail] = useState("");
  const [check, setCheck] = useState(false); // someone tapped the button: show what is wrong under each box
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState("");
  const [error, setError] = useState("");
  const [have, setHave] = useState(""); // the email or number that already has an account
  const [submitting, setSubmitting] = useState(false);
  const [signup, setSignup] = useState({ open: false, trial_days: 30, asked: false });

  useEffect(() => {
    api.get("/auth/signup", { noRetry: true }).then(({ data }) => { setSignup({ ...data, asked: true }); if (!data.open) setMode((m) => (m === "welcome" ? "login" : m)); })
      .catch(() => setMode((m) => (m === "welcome" ? "login" : m)));
  }, []);

  if (user && user.role) {
    return <Navigate to={user.role === "admin" ? "/admin" : user.role === "desk" ? "/desk" : "/employee"} replace />;
  }

  const go = (m) => { setMode(m); setError(""); setCode(""); setCheck(false); setHave(""); };
  const home = (data) => navigate(data.role === "admin" ? "/admin" : data.role === "desk" ? "/desk" : "/employee");

  const run = async (e, job) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      await job();
    } catch (err) {
      setError(formatApiError(err.response?.data?.detail) || err.message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmit = (e) => run(e, async () => home(await login(username, password)));
  const startSignup = (e) => run(e, async () => {
    setCheck(true);
    if (!allFine([["shop", shop.shop_name], ["person", shop.owner_name], ["mobile", shop.mobile], ["email", shop.email],
      ["username", shop.username], ["password", password]])) return;
    setHave("");
    let data;
    try { ({ data } = await api.post("/auth/signup/start", { ...shop, password })); }
    catch (err) {
      if (err.response?.status === 409) setHave(/email/.test(formatApiError(err.response.data?.detail)) ? shop.email.trim() : shop.mobile);
      throw err;
    }
    setSentTo(data.to);
    go("signupCode");
  });
  const finishSignup = (e) => run(e, async () => {
    const { data } = await api.post("/auth/signup/verify", { email: shop.email, code });
    home(await accept(data));
  });
  const startForgot = (e) => run(e, async () => {
    setCheck(true);
    if (!allFine([["email", helpEmail]])) return;
    const { data } = await api.post("/auth/forgot/start", { login: helpEmail.trim() });
    setSentTo(data.to);
    setPassword("");
    go("forgotCode");
  });
  const finishForgot = (e) => run(e, async () => {
    const { data } = await api.post("/auth/forgot/verify", { login: helpEmail.trim(), code, password });
    home(await accept(data));
  });
  const [title, subtitle] = TITLES[mode];
  const setShopField = (k) => (value) => setShop((v) => ({ ...v, [k]: value }));
  const box = { check, labelClass: LABEL, inputClass: INPUT };
  const errorBox = error && (
    <div data-testid="login-error" className="text-sm text-[#B04A3A] bg-[#F7E9E4] border border-[#E9CCC2] rounded-lg px-4 py-3">
      {error}
    </div>
  );
  const codeField = (
    <Field label="6-digit code from the email" testid="code-input" inputMode="numeric" autoComplete="one-time-code"
      maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} placeholder="123456" />
  );
  const back = (m, text = "← Back to log in") => (
    <button type="button" onClick={() => go(m)} className="text-sm text-[#5B6F6B] hover:text-[#1A2E2C]" data-testid={`back-${m}`}>{text}</button>
  );

  return (
    <div className="min-h-screen grid grid-cols-1 lg:grid-cols-2 bg-[#F5FAF9]">
      {/* Left: brand panel (computers) */}
      <div className="relative hidden lg:block overflow-hidden">
        <div className="absolute inset-0 bg-gradient-to-br from-[#14998A] via-[#0F766E] to-[#0A4F49]" />
        <div className="absolute inset-0 med-pattern anim-drift" />
        <div className="absolute -right-24 -bottom-24 w-96 h-96 rounded-full bg-white/5 anim-float-slow" />
        <div className="absolute -left-16 top-1/3 w-64 h-64 rounded-full bg-[#2DBBA8]/20 blur-2xl anim-float" />
        <div className="relative z-10 h-full flex flex-col justify-between gap-10 p-12 xl:p-14 text-white">
          <Logo size={52} light />
          <div className="max-w-lg">
            <h1 className="font-serif text-4xl xl:text-5xl leading-[1.1]">Never miss a medicine your patients need.</h1>
            <p className="mt-4 text-base text-white/80 max-w-md">Note what's running low, order from the right supplier, and keep returns, expiry and the H1 register in one calm place.</p>
            <div className="mt-6 flex flex-wrap gap-2 text-sm">
              {[[Pill, "Daily shortlist"], [HeartPulse, "Patient care first"], [ShieldCheck, "Private to your shop"]].map(([Icon, t]) => (
                <span key={t} className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-white/10 border border-white/15"><Icon size={14} /> {t}</span>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Right: sign in */}
      <div className="relative min-w-0 flex flex-col items-center justify-center px-4 py-8 sm:px-6 sm:py-10 med-pattern-light">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-8 flex justify-center"><Logo size={48} /></div>
          <div className="anim-rise bg-white rounded-3xl border border-[#D9E6E3] shadow-[0_10px_40px_-12px_rgba(15,118,110,0.18)] p-5 sm:p-8">
          <div className="mb-6">
            <div className="hidden lg:flex mb-5"><LogoMark size={44} /></div>
            <h2 className="font-serif text-3xl text-[#1A2E2C]" data-testid="login-title">{title}</h2>
            {subtitle && <p className="mt-2 text-[#5B6F6B] text-sm">{subtitle}</p>}
          </div>
          {mode === "welcome" && signup.asked && (
            <div className="space-y-3" data-testid="welcome">
              {[["login", LogIn, "Yes, log in", "Shop owner or employee"],
                ["signup", Store, "No, I'm new here", `Create an account for my shop, ${signup.trial_days} days free`]].map(([m, Icon, t, sub]) => (
                  <button key={m} type="button" onClick={() => go(m)} data-testid={`welcome-${m}`}
                    className="w-full flex items-center gap-4 text-left p-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] hover:border-[#0F766E] hover:bg-[#E6F4F1] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E]/40">
                    <span className="h-11 w-11 shrink-0 rounded-full bg-[#0F766E] text-white grid place-items-center"><Icon size={20} /></span>
                    <span className="flex-1 min-w-0">
                      <span className="block font-semibold text-[#1A2E2C]">{t}</span>
                      <span className="block text-sm text-[#5B6F6B]">{sub}</span>
                    </span>
                    <ChevronRight size={18} className="shrink-0 text-[#5B6F6B]" />
                  </button>
              ))}
            </div>
          )}

          {mode === "login" && (
          <form onSubmit={handleSubmit} className="space-y-5" data-testid="login-form">
            <Field label="Username, mobile number or email" testid="login-email" type="text" autoCapitalize="none" autoCorrect="off"
              autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="e.g. ravi or 98765 43210" />
            <PasswordField testid="login-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            <div className="-mt-2 text-right">
              <button type="button" onClick={() => go("forgot")} className="text-xs text-[#0F766E] font-medium" data-testid="forgot-link">Need help logging in?</button>
            </div>
            {errorBox}
            <button data-testid="login-submit" type="submit" disabled={submitting} className={MAIN_BTN}>
              {submitting ? "Signing in…" : "Log in"}
            </button>
            {signup.open && (
              <div className="pt-4 border-t border-[#E3EEEB] text-center">
                <p className="text-sm text-[#5B6F6B]">New shop?</p>
                <button type="button" onClick={() => go("signup")} data-testid="signup-link"
                  className="pill-btn mt-2 w-full px-6 py-3 font-semibold border-2 border-[#0F766E] text-[#0F766E] hover:bg-[#E6F4F1]">
                  Create account — {signup.trial_days} days free
                </button>
              </div>
            )}
          </form>
          )}

          {mode === "signup" && (
          <form onSubmit={startSignup} noValidate className="space-y-4" data-testid="signup-form">
            <LoginBox {...box} kind="person" label="Your name" testid="signup-owner" value={shop.owner_name} onChange={setShopField("owner_name")} placeholder="e.g. Raj Sharma" />
            <LoginBox {...box} kind="mobile" label="Mobile number" testid="signup-mobile" value={shop.mobile} onChange={setShopField("mobile")} placeholder="10-digit mobile number" />
            <LoginBox {...box} kind="shop" label="Shop name" testid="signup-shop" value={shop.shop_name} onChange={setShopField("shop_name")} placeholder="e.g. Sharma Medical Store" />
            <LoginBox {...box} kind="email" label="Shop or personal email" testid="signup-email" value={shop.email} onChange={setShopField("email")} placeholder="We'll send a code here" />
            <LoginBox {...box} kind="username" label="Username" testid="signup-username" value={shop.username} onChange={setShopField("username")} placeholder="e.g. raj.sharma" />
            <LoginBox {...box} kind="password" label="Password" testid="signup-password" value={password} onChange={setPassword} placeholder="At least 6 letters or numbers" />
            {errorBox}
            {have && (
              <button type="button" data-testid="signup-have-login" onClick={() => { setUsername(have); setPassword(""); go("login"); }}
                className="pill-btn w-full px-6 py-3 font-semibold border-2 border-[#0F766E] text-[#0F766E] hover:bg-[#E6F4F1]">
                Log in as {have}
              </button>
            )}
            <button data-testid="signup-submit" type="submit" disabled={submitting} className={MAIN_BTN}>
              {submitting ? "Sending code…" : "Send code to my email"}
            </button>
            <p className="text-xs text-[#5B6F6B] text-center">Free for {signup.trial_days} days. You log in with your username, mobile number or email.</p>
            <div className="text-center">{back("login")}</div>
          </form>
          )}

          {mode === "signupCode" && (
          <form onSubmit={finishSignup} className="space-y-5" data-testid="signup-code-form">
            <p className="text-sm text-[#5B6F6B]">We sent a 6-digit code to <b className="text-[#1A2E2C]">{sentTo}</b>. It works for 15 minutes. Check Spam too.</p>
            {codeField}
            {errorBox}
            <button data-testid="signup-verify" type="submit" disabled={submitting || code.length !== 6} className={MAIN_BTN}>
              {submitting ? "Making your shop…" : "Create my shop"}
            </button>
            <div className="flex justify-between">{back("signup", "← Change details")}
              <button type="button" onClick={startSignup} disabled={submitting} className="text-sm text-[#0F766E] font-medium" data-testid="signup-resend">Send again</button></div>
          </form>
          )}

          {mode === "forgot" && (
          <form onSubmit={startForgot} noValidate className="space-y-5" data-testid="forgot-form">
            <LoginBox {...box} kind="email" label="Your email" testid="forgot-login" value={helpEmail} onChange={setHelpEmail} placeholder="name@gmail.com" />
            {errorBox}
            <button data-testid="forgot-submit" type="submit" disabled={submitting} className={MAIN_BTN}>
              {submitting ? "Sending code…" : "Email me my username and code"}
            </button>
            <p className="text-xs text-[#5B6F6B] text-center">Employee? Ask your shop owner. They can see your username and set a new password in Settings → Team accounts.</p>
            <div className="text-center">{back("login")}</div>
          </form>
          )}

          {mode === "forgotCode" && (
          <form onSubmit={finishForgot} className="space-y-5" data-testid="forgot-code-form">
            <p className="text-sm text-[#5B6F6B]">We sent a 6-digit code to <b className="text-[#1A2E2C]">{sentTo}</b>. Your username is in the same email. Check Spam too.</p>
            <p className="text-xs text-[#5B6F6B]">Only forgot the username? Go back and log in with it. The code is for a new password.</p>
            {codeField}
            <PasswordField label="New password" testid="forgot-password" autoComplete="new-password" value={password}
              onChange={(e) => setPassword(e.target.value)} placeholder="At least 6 letters or numbers" />
            {errorBox}
            <button data-testid="forgot-verify" type="submit" disabled={submitting || code.length !== 6} className={MAIN_BTN}>
              {submitting ? "Saving…" : "Save password and log in"}
            </button>
            <div className="text-center">{back("login")}</div>
          </form>
          )}
          </div>
          <p className="mt-6 text-xs text-center text-[#5B6F6B]">
            Employees: your shop owner makes your login in Settings → Team accounts.
          </p>
          <p className="mt-2 text-xs text-center">
            <Link to="/features" className="text-[#0F766E] font-medium" data-testid="login-features">See what Stockbook can do →</Link>
            <span className="mx-2 text-[#B7CBC7]">·</span><Link to="/privacy" className="text-[#5B6F6B]" data-testid="login-privacy">Your data is yours</Link>
          </p>
        </div>
      </div>
    </div>
  );
}

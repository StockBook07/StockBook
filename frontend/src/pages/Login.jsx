import React, { useState } from "react";
import { useAuth } from "../context/AuthContext";
import { useNavigate, Navigate, Link } from "react-router-dom";
import { formatApiError } from "../lib/api";
import { Eye, EyeOff, ShieldCheck, Pill, HeartPulse } from "lucide-react";
import Logo, { LogoMark } from "../components/Logo";
import ShlokaCard from "../components/ShlokaCard";
import FestivalBanner from "../components/FestivalBanner";


export default function Login() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  if (user && user.role) {
    return <Navigate to={user.role === "admin" ? "/admin" : user.role === "desk" ? "/desk" : "/employee"} replace />;
  }

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const data = await login(username, password);
      navigate(data.role === "admin" ? "/admin" : data.role === "desk" ? "/desk" : "/employee");
    } catch (err) {
      setError(formatApiError(err.response?.data?.detail) || err.message);
    } finally {
      setSubmitting(false);
    }
  };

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
          <ShlokaCard variant="hero" className="max-w-lg" />
        </div>
      </div>

      {/* Right: sign in */}
      <div className="relative min-w-0 flex flex-col items-center justify-center px-4 py-8 sm:px-6 sm:py-10 med-pattern-light">
        <div className="w-full max-w-md">
          <div className="lg:hidden mb-8 flex justify-center"><Logo size={48} /></div>
          <FestivalBanner className="mb-5" />
          <div className="anim-rise bg-white rounded-3xl border border-[#D9E6E3] shadow-[0_10px_40px_-12px_rgba(15,118,110,0.18)] p-5 sm:p-8">
          <div className="mb-7">
            <div className="hidden lg:flex mb-5"><LogoMark size={44} /></div>
            <h2 className="font-serif text-3xl text-[#1A2E2C]">Welcome back</h2>
            <p className="mt-2 text-[#5B6F6B] text-sm">Sign in to open your shop's Stockbook.</p>
          </div>
          <form onSubmit={handleSubmit} className="space-y-5" data-testid="login-form">
            <div>
              <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Username</label>
              <input
                data-testid="login-email"
                type="text"
                autoCapitalize="none"
                autoCorrect="off"
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                required
                className="w-full px-4 py-3 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E]"
                placeholder="e.g. ravi"
              />
            </div>
            <div>
              <label className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-2">Password</label>
              <div className="relative">
                <input
                  data-testid="login-password"
                  type={showPw ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  className="w-full px-4 py-3 pr-12 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E]"
                  placeholder="••••••••"
                />
                <button
                  type="button"
                  data-testid="toggle-password"
                  onClick={() => setShowPw((v) => !v)}
                  className="absolute right-3 top-1/2 -translate-y-1/2 text-[#5B6F6B] hover:text-[#1A2E2C]"
                >
                  {showPw ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>
            {error && (
              <div data-testid="login-error" className="text-sm text-[#B04A3A] bg-[#F7E9E4] border border-[#E9CCC2] rounded-lg px-4 py-3">
                {error}
              </div>
            )}
            <button
              data-testid="login-submit"
              type="submit"
              disabled={submitting}
              className="pill-btn w-full px-6 py-3.5 font-semibold bg-gradient-to-r from-[#14998A] to-[#0F766E] text-white shadow-[0_8px_20px_-8px_rgba(15,118,110,0.6)] hover:from-[#0F766E] hover:to-[#115E59] disabled:opacity-50 transition-colors"
            >
              {submitting ? "Signing in…" : "Sign in"}
            </button>
          </form>
          </div>
          <p className="mt-6 text-xs text-center text-[#5B6F6B]">
            Only the admin can create employee accounts. Ask them to invite you.
          </p>
          <p className="mt-2 text-xs text-center">
            <Link to="/features" className="text-[#0F766E] font-medium" data-testid="login-features">See what Stockbook can do →</Link>
            <span className="mx-2 text-[#B7CBC7]">·</span><Link to="/privacy" className="text-[#5B6F6B]" data-testid="login-privacy">Your data is yours</Link>
          </p>
          {typeof window !== "undefined" && window.StockbookAndroid && typeof window.StockbookAndroid.changeServer === "function" && (
            <button type="button" onClick={() => window.StockbookAndroid.changeServer()} data-testid="change-server"
              className="mt-3 block mx-auto text-xs text-[#5B6F6B] underline">Change server address</button>
          )}
          <ShlokaCard className="mt-8 lg:hidden" />
        </div>
      </div>
    </div>
  );
}

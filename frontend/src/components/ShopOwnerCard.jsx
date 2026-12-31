import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { ChevronDown, Store } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { renewToken } from "../lib/loginToken";
import { refreshDaily } from "../lib/daily";
import { allFine } from "../lib/loginBoxes";
import { useAuth } from "../context/AuthContext";
import LoginBox from "./LoginBox";

const KINDS = { name: "person", mobile: "mobile", shop_name: "shop", email: "email", username: "username" };
const btn = "pill-btn px-6 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50";

/** Team accounts: the shop owner's own details and login. The same login is changed, so all data and settings stay.
 *  A new email is saved only once the code sent to it is typed. */
export default function ShopOwnerCard({ onSaved }) {
  const { refresh } = useAuth();
  const [f, setF] = useState(null);
  const [open, setOpen] = useState(false); // closed at first, so the logins below are easy to reach
  const [now, setNow] = useState("");
  const [next, setNext] = useState("");
  const [check, setCheck] = useState(false);
  const [sentTo, setSentTo] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    // "admin" can't stay as the username: the box starts empty, ready for the owner's own
    api.get("/shop-owner").then(({ data }) => setF({ ...data, username: data.username.toLowerCase() === "admin" ? "" : data.username })).catch(() => {});
  }, []);
  useEffect(() => { load(); }, [load]);
  if (!f) return null;
  const set = (k) => (v) => setF((o) => ({ ...o, [k]: v }));

  const run = async (job) => {
    setBusy(true); setError("");
    try { await job(); }
    catch (err) { setError(formatApiError(err.response?.data?.detail) || err.message); }
    finally { setBusy(false); }
  };
  const done = async (data) => {
    if (data.token) renewToken(data.token); // a new password: this phone or computer stays logged in
    setF(data.owner); setNow(""); setNext(""); setCode(""); setSentTo(""); setCheck(false); setOpen(false);
    toast.success("Shop owner's details saved");
    refreshDaily(true);
    await refresh();
    onSaved();
  };
  const save = (e) => {
    e?.preventDefault();
    setCheck(true);
    if (!allFine(Object.entries(KINDS).map(([k, kind]) => [kind, f[k]])) || !now || (next && next.length < 6)) return;
    run(async () => {
      const { data } = await api.post("/shop-owner", { ...f, current_password: now, new_password: next });
      if (data.saved) await done(data);
      else { setCode(""); setSentTo(data.to); }
    });
  };
  const verify = (e) => {
    e.preventDefault();
    run(async () => done((await api.post("/shop-owner/verify", { email: sentTo, code })).data));
  };
  const wrongLine = error && <p role="alert" data-testid="owner-error" className="text-sm text-[#B04A3A] bg-[#F7E9E4] border border-[#E9CCC2] rounded-lg px-3 py-2">{error}</p>;

  return (
    <div className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9]" data-testid="shop-owner-card" data-keep-open={sentTo ? "" : undefined}>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open} data-testid="shop-owner-toggle"
        className="w-full flex items-center gap-2 text-left p-4 rounded-2xl text-[#1A2E2C] focus:outline-none focus-visible:ring-2 focus-visible:ring-[#0F766E]/30">
        <Store size={15} className="shrink-0" />
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold">Shop owner</span>
          {!open && <span className="block text-xs text-[#5B6F6B] truncate">{sentTo ? "Type the code from the email" : "Your name, number, email, username and password"}</span>}
        </span>
        <ChevronDown size={18} className={`shrink-0 text-[#0F766E] transition-transform duration-200 ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="px-4 pb-4">
      {sentTo ? (
        <form onSubmit={verify} className="mt-2 space-y-3 max-w-sm" data-testid="owner-code-form">
          <p className="text-sm text-[#5B6F6B]">We sent a 6-digit code to <b className="text-[#1A2E2C]">{sentTo}</b>. Type it here to save. It works for 15 minutes. Check Spam too.</p>
          <input value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, "").slice(0, 6))} inputMode="numeric" autoComplete="one-time-code" placeholder="123456"
            aria-label="6-digit code from the email" data-testid="owner-code" className="w-full px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
          {wrongLine}
          <div className="flex items-center gap-4">
            <button type="submit" disabled={busy || code.length !== 6} className={btn} data-testid="owner-verify">{busy ? "Saving…" : "Save details"}</button>
            <button type="button" onClick={() => { setSentTo(""); setError(""); }} className="text-sm text-[#5B6F6B]" data-testid="owner-back">← Change details</button>
          </div>
        </form>
      ) : (
        <form onSubmit={save} noValidate className="mt-1" data-testid="owner-form">
          <p className="text-xs text-[#5B6F6B] mb-3">Your own login. Your shop's data and settings stay as they are. You can log in with the username, number or email.</p>
          <div className="grid sm:grid-cols-2 gap-3 items-start">
            <LoginBox kind="person" label="Owner's name" testid="owner-name" value={f.name} onChange={set("name")} check={check} />
            <LoginBox kind="mobile" label="Mobile number" testid="owner-mobile" value={f.mobile} onChange={set("mobile")} check={check} placeholder="10-digit number" />
            <LoginBox kind="shop" label="Shop name" testid="owner-shop" value={f.shop_name} onChange={set("shop_name")} check={check} maxLength={80} />
            <LoginBox kind="email" label="Shop or personal email" testid="owner-email" value={f.email} onChange={set("email")} check={check} placeholder="name@gmail.com" />
            <LoginBox kind="username" label="Username" testid="owner-username" value={f.username} onChange={set("username")} check={check} hint="Letters and numbers, no spaces." />
            <LoginBox kind="password" label="New password" testid="owner-new-password" value={next} onChange={setNext} check={check} optional hint="Leave empty to keep the password you have." />
            <div>
              <LoginBox kind="password" label="Password you use now" testid="owner-password" value={now} onChange={setNow} autoComplete="current-password" optional hint={check && !now ? "" : "To make sure it's you."} />
              {check && !now && <p role="alert" className="mt-1 text-xs text-[#B04A3A]">Type the password you log in with now.</p>}
            </div>
          </div>
          {wrongLine && <div className="mt-3">{wrongLine}</div>}
          <button type="submit" disabled={busy} className={`${btn} mt-4`} data-testid="owner-save">{busy ? "Please wait…" : "Save details"}</button>
        </form>
      )}
      </div>}
    </div>
  );
}

import React, { useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Mail, CheckCircle2 } from "lucide-react";
import PasswordInput from "./PasswordInput";

/** Team accounts: the shop's Gmail address + app password (used by the Gmail backup and the alert emails). */
export default function GmailAccountCard() {
  const [st, setSt] = useState(null);
  const [user, setUser] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState("");
  const [tested, setTested] = useState(null); // null / "ok" / error text

  const fill = (d) => { setSt(d); setUser(d.user || ""); setPw(""); };
  useEffect(() => { api.get("/gmail-account").then((r) => fill(r.data)).catch(() => {}); }, []);
  if (!st) return null;

  const remove = async () => {
    if (!window.confirm("Forget the saved Gmail app password?\n\nThe Gmail backup and alert emails stop until you save a new one. Also delete it in your Google account (Security → App passwords).")) return;
    setBusy("remove"); setTested(null);
    try {
      const { data } = await api.delete("/gmail-account/password");
      fill(data); toast.success("Gmail app password removed");
      window.dispatchEvent(new Event("stockbook-gmail-account"));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };
  const save = async (e) => {
    e?.preventDefault();
    setBusy("save"); setTested(null);
    try {
      const other = !pw && st.password_saved && st.user && user.trim().toLowerCase() !== st.user.toLowerCase();
      if (other && !window.confirm(`Use the saved app password for ${user.trim()}?\n\nAn app password belongs to one Gmail account. Only press OK if it was made in ${user.trim()} — otherwise Cancel and type that account's app password.`)) { setBusy(""); return; }
      const { data } = await api.put("/gmail-account", { user: user.trim(), password: pw ? pw : null, keep_password: !!other });
      fill(data);
      toast.success("Gmail app password saved — tap Test to check it");
      window.dispatchEvent(new Event("stockbook-gmail-account"));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(""); }
  };
  const test = async () => {
    setBusy("test"); setTested(null);
    try {
      const { data } = await api.post("/gmail-account/test");
      const bad = (data.checks || []).filter((c) => !c.ok);
      if (bad.length) {
        const msg = bad.map((c) => `${c.service}: ${c.error}`).join(" · ");
        setTested(msg); toast.error(msg); return;
      }
      setTested("ok");
      api.get("/gmail-account").then((r) => setSt(r.data)).catch(() => {});
      toast.success(st.used_by_alerts ? "Gmail accepted it — backups and alert emails will work" : "Gmail accepted it — the Gmail backup will work");
    } catch (err) {
      const msg = formatApiError(err.response?.data?.detail);
      setTested(msg); toast.error(msg);
    } finally { setBusy(""); }
  };
  const input = "w-full px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
  const changed = pw || user.trim() !== (st.user || "");

  return (
    <form onSubmit={save} className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4" data-testid="gmail-account-card">
      <div className="text-sm font-semibold text-[#1A2E2C] flex items-center gap-2"><Mail size={15} /> Gmail app password</div>
      <p className="text-xs text-[#5B6F6B] mt-1">
        The shop's Gmail account, used for the Gmail backup and the alert emails. The saved password is never shown (only whether it works): to change it, make a new app password and save it here.
      </p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <input type="email" value={user} onChange={(e) => setUser(e.target.value)} placeholder="shop@gmail.com" autoComplete="off"
          autoCapitalize="none" data-testid="gmail-user" className={input} />
        <PasswordInput value={pw} onChange={setPw} testid="gmail-password" className={input}
          placeholder={st.password_saved ? "Saved — type a new one to reset" : "16-letter app password"} />
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="submit" disabled={!!busy || !changed} data-testid="gmail-save" className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">
          {busy === "save" ? "Saving…" : st.password_saved ? "Save / reset" : "Save"}
        </button>
        <button type="button" onClick={test} disabled={!!busy || !st.password_saved} data-testid="gmail-test"
          className="pill-btn px-5 py-2 border border-[#D9E6E3] bg-white text-sm disabled:opacity-40">{busy === "test" ? "Testing…" : "Test"}</button>
        {st.password_saved && (
          <button type="button" onClick={remove} disabled={!!busy} data-testid="gmail-remove"
            className="pill-btn px-4 py-2 border border-[#D9E6E3] bg-white text-sm text-[#B04A3A] disabled:opacity-40">{busy === "remove" ? "Removing…" : "Remove"}</button>
        )}
        {tested === "ok" && <span className="text-xs text-[#115E59] inline-flex items-center gap-1"><CheckCircle2 size={14} /> Works</span>}
      </div>
      {st.password_saved && !tested && st.last_test_at && (
        <div className={`text-xs mt-2 ${st.last_test_ok ? "text-[#115E59]" : "text-[#B04A3A]"}`} data-testid="gmail-last-test">
          Last test {new Date(st.last_test_at).toLocaleString()}: {st.last_test_ok ? "worked" : st.last_test_error || "failed"}
        </div>
      )}
      {tested && tested !== "ok" && <div className="text-xs text-[#B04A3A] mt-2" data-testid="gmail-test-error">{tested}</div>}
      <details className="mt-3 text-xs text-[#5B6F6B]">
        <summary className="cursor-pointer">How to make an app password</summary>
        <ol className="list-decimal pl-5 mt-2 space-y-1">
          <li>Open <b>myaccount.google.com</b> signed in to <b>{user || "the shop's Gmail"}</b> (the same account as above).</li>
          <li>Security → turn on <b>2-Step Verification</b>.</li>
          <li>Search <b>App passwords</b> at the top → name it "Stockbook" → Create.</li>
          <li>Copy the 16 letters (spaces don't matter), paste them here, Save, then Test.</li>
        </ol>
        <p className="mt-1">Your normal Gmail password will not work here. Making a new app password and saving it resets the old one.</p>
      </details>
    </form>
  );
}

import React, { useState } from "react";
import { toast } from "sonner";
import { Plus } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { allFine } from "../lib/loginBoxes";
import LoginBox from "./LoginBox";

const EMPTY = { mobile: "", username: "", password: "" };

/** Team accounts: a login for an employee (number, username, password) or for the shop's Desk phone. */
export default function NewEmployeeForm({ onSaved }) {
  const [f, setF] = useState(EMPTY);
  const [desk, setDesk] = useState(false);
  const [check, setCheck] = useState(false);
  const [busy, setBusy] = useState(false);
  const set = (k) => (v) => setF((o) => ({ ...o, [k]: v }));

  const save = async (e) => {
    e.preventDefault();
    setCheck(true);
    if (!allFine(Object.entries(f))) return;
    setBusy(true);
    try {
      await api.post("/users", { ...f, role: desk ? "desk" : "employee", must_change: true });
      setF(EMPTY); setDesk(false); setCheck(false);
      onSaved(); toast.success("Account created");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  return (
    <form onSubmit={save} noValidate className="rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4 lg:sticky lg:top-24" data-testid="new-login-card">
      <div className="text-sm font-semibold text-[#1A2E2C] mb-3 flex items-center gap-2"><Plus size={15} /> New employee</div>
      <div className="grid sm:grid-cols-2 lg:grid-cols-1 gap-3 items-start">
        <LoginBox kind="mobile" label="Mobile number" testid="new-user-mobile" value={f.mobile} onChange={set("mobile")} check={check} placeholder="10-digit number" autoComplete="off" />
        <LoginBox kind="username" label="Username" testid="new-user-username" value={f.username} onChange={set("username")} check={check} placeholder="e.g. ravi" hint="Shown on their entries." autoComplete="off" />
        <LoginBox kind="password" label="Password" testid="new-user-password" value={f.password} onChange={set("password")} check={check} hint="They choose their own at the first login." />
        <label className="flex items-start gap-2 text-xs text-[#5B6F6B]">
          <input type="checkbox" className="mt-0.5" checked={desk} onChange={(e) => setDesk(e.target.checked)} data-testid="new-user-desk" />
          This is the shop's Desk phone, for visiting suppliers
        </label>
      </div>
      <button data-testid="create-user-btn" type="submit" disabled={busy} className="pill-btn mt-3 w-full sm:w-auto lg:w-full px-6 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">Create account</button>
    </form>
  );
}

import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Pause, Play, CalendarPlus, BadgeCheck, Search, Store, Phone, Mail, Users, Pill, ListChecks, Download, Trash2, RotateCcw, X, Smartphone } from "lucide-react";
import DevicesPanel from "../components/DevicesPanel";
import AppShell from "../components/AppShell";
import { PageHeader, Card, input, lightBtn } from "../components/PageBits";
import { api, formatApiError } from "../lib/api";
import { saveDownload } from "../lib/device";
import { useMasterTwoStep } from "../lib/master";

const size = (b) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((b || 0) / 1024))} KB`);
const day = (s) => {
  if (!s) return "";
  try { return new Date(s.length <= 10 ? s + "T00:00:00" : s).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }); } catch { return s; }
};

function Status({ s }) {
  if (s.main) return <span className="px-2 py-0.5 rounded-full text-xs bg-[#E6F4F1] text-[#0F766E]">Your shop</span>;
  const tone = s.problem ? "bg-[#F7E9E4] text-[#B04A3A]" : s.status === "trial" ? "bg-[#FBF3E8] text-[#8A5A1F]" : "bg-[#E6F4F1] text-[#0F766E]";
  let text = s.status === "paused" ? "Paused" : s.status === "trial" ? "Free trial" : `Plan: ${s.plan || "Paid"}`;
  if (s.status !== "paused" && s.days_left != null) text += s.days_left < 0 ? " · ended" : ` · ${s.days_left} days left`;
  return <span className={`px-2 py-0.5 rounded-full text-xs ${tone}`} data-testid={`shop-status-${s.id}`}>{text}</span>;
}

/** Master: delete a shop (kept 30 days, can be restored) or remove a deleted shop for good. */
function DeleteShopDialog({ s, forever, onClose, onDone }) {
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const twoStep = useMasterTwoStep(api);
  const [busy, setBusy] = useState(false);
  const ok = forever || name.trim().replace(/\s+/g, " ").toLowerCase() === s.name.trim().replace(/\s+/g, " ").toLowerCase();
  const go = async (e) => {
    e.preventDefault();
    if (!ok || !password || (twoStep && !code.trim())) return;
    setBusy(true);
    try {
      await api.post(`/master/shops/${s.id}/${forever ? "delete-forever" : "delete"}`, { name, password, code: code.trim() });
      toast.success(forever ? `${s.name} removed for good` : `${s.name} deleted. You can restore it for 30 days.`);
      onDone();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); setBusy(false); }
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <form onSubmit={go} onClick={(e) => e.stopPropagation()} data-testid="delete-shop-dialog"
        className="bg-white w-full max-w-md max-h-[90vh] overflow-y-auto rounded-3xl p-6 text-[#1A2E2C] space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="font-semibold text-xl text-[#B04A3A]">{forever ? "Remove for good" : "Delete shop"}</h3>
          <button type="button" onClick={onClose} className="p-2 rounded-full hover:bg-[#F2F0EC]"><X size={18} /></button>
        </div>
        {forever ? (
          <p className="text-sm"><b>{s.name}</b> and all its data (medicines, lists, photos, logins) are removed now and <b>can't be brought back</b>. Its mobile number and email can then create a new account.</p>
        ) : (
          <>
            <p className="text-sm"><b>{s.name}</b> stops at once: nobody in that shop can log in. Its data is kept for <b>30 days</b>: you can <b>Restore</b> it in that time. After 30 days it is removed for good.</p>
            <p className="text-sm text-[#5B6F6B]">Tip: press <b>Backup</b> on the shop first to keep a copy on this computer.</p>
            <label className="block text-sm">Type the shop's name to confirm: <b>{s.name}</b>
              <input value={name} onChange={(e) => setName(e.target.value)} className={`${input} mt-1`} autoFocus data-testid="delete-shop-name" />
            </label>
          </>
        )}
        <label className="block text-sm">Your Master password
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} className={`${input} mt-1`} autoComplete="current-password" autoFocus={forever} data-testid="delete-shop-password" />
        </label>
        {twoStep && (
          <label className="block text-sm">6-digit code from your authenticator app (or a recovery code)
            <input value={code} onChange={(e) => setCode(e.target.value)} className={`${input} mt-1`} inputMode="numeric" autoComplete="one-time-code" data-testid="delete-shop-code" />
          </label>
        )}
        <div className="flex gap-2 justify-end pt-1">
          <button type="button" onClick={onClose} className={lightBtn}>Cancel</button>
          <button type="submit" disabled={busy || !ok || !password || (twoStep && !code.trim())} data-testid="delete-shop-confirm"
            className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#B04A3A] text-white text-sm disabled:opacity-40">
            <Trash2 size={14} /> {busy ? "Deleting…" : forever ? "Remove for good" : "Delete shop"}
          </button>
        </div>
      </form>
    </div>
  );
}

function ShopRow({ s, onChange, master }) {
  const [busy, setBusy] = useState(false);
  const [deleting, setDeleting] = useState(null); // "delete" / "forever"
  const [showDevices, setShowDevices] = useState(false);
  const deleted = !!s.deleted_at;
  const restore = async () => {
    setBusy(true);
    try {
      await api.post(`/master/shops/${s.id}/restore`);
      toast.success(`${s.name} is back`);
      onChange();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    setBusy(false);
  };
  const backup = async () => {
    setBusy(true);
    try {
      const res = await api.get(`/master/shops/${s.id}/backup`, { responseType: "blob", timeout: 300000 });
      const name = (res.headers["content-disposition"] || "").match(/filename=([^;]+)/)?.[1] || `stockbook-shop-${s.id}.zip`;
      await saveDownload(res.data, name, "application/zip");
    } catch (e) {
      let msg = e.response?.data?.detail;
      if (e.response?.data instanceof Blob) { try { msg = JSON.parse(await e.response.data.text()).detail; } catch { /* keep */ } }
      toast.error(formatApiError(msg));
    }
    setBusy(false);
  };
  const change = async (body, done) => {
    setBusy(true);
    try {
      await api.put(`/owner/shops/${s.id}`, body);
      toast.success(done);
      onChange();
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    setBusy(false);
  };
  const givePlan = () => {
    const plan = window.prompt("Plan name (e.g. Basic, Pro):", s.plan || "Basic");
    if (plan == null) return;
    const days = window.prompt("For how many days? (365 = one year, 0 = no end)", "365");
    if (days == null) return;
    change({ action: "plan", plan, days: parseInt(days, 10) || 0 }, `${s.name}: plan ${plan || "Paid"}`);
  };
  const addDays = () => {
    const days = window.prompt(s.status === "trial" ? "Add how many free days?" : "Add how many days to the plan?", "30");
    if (days == null) return;
    change({ action: "extend", days: parseInt(days, 10) || 30 }, `${s.name}: more days added`);
  };
  return (
    <Card className="!p-4" data-testid={`shop-${s.id}`}>
      <div className="flex flex-wrap items-start gap-2 justify-between">
        <div className="min-w-0">
          <div className="font-semibold text-[#1A2E2C] text-lg break-words">{s.name}</div>
          <div className="mt-0.5 text-sm text-[#5B6F6B] flex flex-wrap gap-x-4 gap-y-1">
            {s.owner_name && <span>{s.owner_name}</span>}
            {s.mobile && <a href={`tel:${s.mobile}`} className="inline-flex items-center gap-1 text-[#0F766E]"><Phone size={13} /> {s.mobile}</a>}
            {s.email && <a href={`mailto:${s.email}`} className="inline-flex items-center gap-1 text-[#0F766E] break-all"><Mail size={13} /> {s.email}</a>}
          </div>
        </div>
        {deleted ? (
          <span className="px-2 py-0.5 rounded-full text-xs bg-[#F7E9E4] text-[#B04A3A]" data-testid={`shop-status-${s.id}`}>
            Deleted · removed for good in {s.delete_days_left ?? 30} days
          </span>
        ) : <Status s={s} />}
      </div>
      <div className="mt-3 grid grid-cols-2 sm:grid-cols-4 gap-2 text-sm">
        <span className="inline-flex items-center gap-1.5 text-[#3E4F4C]"><Users size={14} className="text-[#5B6F6B]" /> {s.users} logins</span>
        <span className="inline-flex items-center gap-1.5 text-[#3E4F4C]"><Pill size={14} className="text-[#5B6F6B]" /> {s.medicines} medicines</span>
        <span className="inline-flex items-center gap-1.5 text-[#3E4F4C]"><ListChecks size={14} className="text-[#5B6F6B]" /> {s.items_7d} items this week</span>
        <span className="text-[#3E4F4C]">{size(s.size)} data</span>
      </div>
      <div className="mt-1 text-xs text-[#5B6F6B]">
        Joined {day(s.created_at)}{s.last_seen && <> · last used {day(s.last_seen)}</>}{s.last_item && <> · last item noted {day(s.last_item)}</>}
      </div>
      {(!s.main || master) && (
        <div className="mt-3 flex flex-wrap gap-2">
          {master && <button type="button" disabled={busy} onClick={backup} className={lightBtn} data-testid={`shop-backup-${s.id}`}><Download size={13} /> Backup</button>}
          {master && !deleted && <button type="button" onClick={() => setShowDevices(true)} className={lightBtn} data-testid={`shop-devices-${s.id}`}><Smartphone size={13} /> Logins & devices</button>}
          {deleted && <>
          <button type="button" disabled={busy} onClick={restore} className={lightBtn} data-testid={`shop-restore-${s.id}`}><RotateCcw size={13} /> Restore</button>
          <button type="button" disabled={busy} onClick={() => setDeleting("forever")} className={`${lightBtn} !text-[#B04A3A]`} data-testid={`shop-purge-${s.id}`}><Trash2 size={13} /> Remove for good</button>
          </>}
          {!s.main && !deleted && <>
          {s.status === "paused" ? (
            <button type="button" disabled={busy} onClick={() => change({ action: "resume" }, `${s.name} started again`)} className={lightBtn} data-testid={`shop-resume-${s.id}`}><Play size={13} /> Start again</button>
          ) : (
            <button type="button" disabled={busy} onClick={() => window.confirm(`Pause ${s.name}? Their logins stop working until you start the shop again. Their data is kept.`) && change({ action: "pause" }, `${s.name} paused`)}
              className={lightBtn} data-testid={`shop-pause-${s.id}`}><Pause size={13} /> Pause</button>
          )}
          <button type="button" disabled={busy} onClick={addDays} className={lightBtn} data-testid={`shop-extend-${s.id}`}><CalendarPlus size={13} /> Add days</button>
          <button type="button" disabled={busy} onClick={givePlan} className={lightBtn} data-testid={`shop-plan-${s.id}`}><BadgeCheck size={13} /> Give a plan</button>
          {master && <button type="button" disabled={busy} onClick={() => setDeleting("delete")} className={`${lightBtn} !text-[#B04A3A]`} data-testid={`shop-delete-${s.id}`}><Trash2 size={13} /> Delete</button>}
          </>}
        </div>
      )}
      {showDevices && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setShowDevices(false)}>
          <div onClick={(e) => e.stopPropagation()} data-testid="shop-devices-dialog"
            className="bg-white w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-3xl p-6 text-[#1A2E2C]">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-xl">{s.name}: logins & devices</h3>
              <button type="button" onClick={() => setShowDevices(false)} className="p-2 rounded-full hover:bg-[#F2F0EC]" data-testid="shop-devices-close"><X size={18} /></button>
            </div>
            <DevicesPanel base={`/master/shops/${s.id}`} />
          </div>
        </div>
      )}
      {deleting && <DeleteShopDialog s={s} forever={deleting === "forever"} onClose={() => setDeleting(null)} onDone={() => { setDeleting(null); onChange(); }} />}
    </Card>
  );
}

/** The list of all shops on this server (Stockbook Master, or the owner's shop before Master). */
export function ShopsPanel({ master = false }) {
  const [data, setData] = useState(null);
  const [q, setQ] = useState("");
  const load = useCallback(() => api.get("/owner/shops").then((r) => setData(r.data)).catch((e) => toast.error(formatApiError(e.response?.data?.detail))), []);
  useEffect(() => { load(); }, [load]);
  const toggleSignup = async () => {
    try {
      const { data: r } = await api.put("/owner/signup", { open: !data.signup_open });
      setData((d) => ({ ...d, signup_open: r.open }));
      toast.success(r.open ? "New shops can create an account" : "New accounts are closed");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
  };
  const words = q.trim().toLowerCase();
  const live = (data?.shops || []).filter((s) => !s.deleted_at);
  const gone = (data?.shops || []).filter((s) => s.deleted_at);
  const list = live.filter((s) => !words || `${s.name} ${s.owner_name} ${s.mobile} ${s.email}`.toLowerCase().includes(words));
  const others = live.filter((s) => !s.main);
  if (!data) return null;
  return (
    <>
      <div className="grid grid-cols-3 gap-2 mb-4" data-testid="shops-summary">
        {[["Shops", others.length], ["On free trial", others.filter((s) => s.status === "trial" && !s.problem).length],
          ["On a plan", others.filter((s) => s.status === "active" && !s.problem).length]].map(([t, n]) => (
          <Card key={t} className="!p-3 text-center"><div className="text-2xl font-semibold text-[#0F766E]">{n}</div><div className="text-xs text-[#5B6F6B]">{t}</div></Card>
        ))}
      </div>
      <label className="mb-4 flex items-start gap-3 cursor-pointer rounded-2xl border border-[#D9E6E3] bg-white p-4">
        <input type="checkbox" checked={!!data.signup_open} onChange={toggleSignup} data-testid="signup-open" className="mt-1 h-4 w-4 accent-[#0F766E]" />
        <span className="text-sm text-[#1A2E2C]">New shops can create an account
          <span className="block text-xs text-[#5B6F6B]">"New shop? Create account" on the login page, with a {data.trial_days}-day free trial. The email code is sent from your alert email ({master ? "Server → Health alerts" : "Settings → Health check"}).</span>
        </span>
      </label>
      {live.length > 3 && (
        <div className="relative mb-3">
          <Search size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a shop, name, mobile…" className={`${input} pl-9`} data-testid="shops-find" />
        </div>
      )}
      <div className="grid gap-3" data-testid="shops-list">
        {list.map((s) => <ShopRow key={s.id} s={s} onChange={load} master={master} />)}
      </div>
      {!others.length && (
        <p className="mt-4 text-sm text-[#5B6F6B] flex items-center gap-2"><Store size={16} /> No other shop yet. Send them your Stockbook address — they tap "Create account" on the login page.</p>
      )}
      {master && gone.length > 0 && (
        <div className="mt-6" data-testid="shops-deleted">
          <h3 className="font-semibold text-[#1A2E2C] flex items-center gap-2"><Trash2 size={16} className="text-[#B04A3A]" /> Recently deleted</h3>
          <p className="text-sm text-[#5B6F6B] mb-3">Kept for 30 days after deleting. Restore brings the shop back with all its data.</p>
          <div className="grid gap-3">{gone.map((s) => <ShopRow key={s.id} s={s} onChange={load} master={master} />)}</div>
        </div>
      )}
    </>
  );
}

export default function OwnerShops() {
  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-4xl">
        <PageHeader kicker="Your server" title="All shops">
          Every shop using Stockbook on your server. Each shop sees only its own data.
        </PageHeader>
        <ShopsPanel />
      </div>
    </AppShell>
  );
}

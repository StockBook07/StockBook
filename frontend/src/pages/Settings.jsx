import React, { useEffect, useState, useCallback } from "react";
import { useLiveRefresh } from "../lib/live";
import AppShell from "../components/AppShell";
import SupplierPicker from "../components/SupplierPicker";
import CompaniesCard from "../components/CompaniesCard";
import HealthAlertsCard from "../components/HealthAlertsCard";
import GmailBackupCard from "../components/GmailBackupCard";
import GmailAccountCard from "../components/GmailAccountCard";
import PasswordInput from "../components/PasswordInput";
import SettingsSection, { SettingsSearch, SettingsGroup } from "../components/SettingsSection";
import LanguageSwitch from "../components/LanguageSwitch";
import TextSizeSwitch from "../components/TextSizeSwitch";
import NotebookCard from "../components/NotebookCard";
import StorageCard, { PhoneAppOnServer, PhotosCard } from "../components/StorageCard";
import { OwnerShopsLink, ShopPlanCard } from "../components/ShopsCards";
import { useAuth } from "../context/AuthContext";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { AlertTriangle, Plus, Trash2, User, KeyRound, GitMerge, RefreshCw, PlugZap, HardDrive, Smartphone, Copy, Download, Upload, Sparkles, Phone, Bell, CalendarClock, Square, Eye, EyeOff, Contact, MessageCircle, Pencil, Search, X, Users, Truck, Languages, Type } from "lucide-react";
import { askNotificationPermission, notificationsSupported, notify, canPickContact, pickContact, whatsappUrl, openExternal, saveDownload } from "../lib/device";
import { reloadToNewest } from "../lib/reload";
import { CATEGORIES } from "../lib/categories";
import { useFeatures, setFeatures } from "../lib/features";
import { byName } from "../lib/sort";
import TallySendCard from "../components/TallySendCard";
import DeskCard from "../components/DeskCard";
import DailyContentCard from "../components/DailyContentCard";
import MotionCard from "../components/MotionCard";
import FeaturesCard from "../components/FeaturesCard";

// Every supplier with its sections, to check and change them in one place
function SuppliersBySection({ suppliers, onChange }) {
  const [q, setQ] = useState("");
  const [only, setOnly] = useState(""); // "" all, "none" not set, or a section id
  const count = (id) => suppliers.filter((s) => (id === "none" ? !s.deals_in?.length : s.deals_in?.includes(id))).length;
  const words = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const shown = suppliers.filter((s) => (!only || (only === "none" ? !s.deals_in?.length : s.deals_in?.includes(only)))
    && words.every((w) => s.name.toLowerCase().includes(w))).sort(byName);
  const chip = (id, label) => (
    <button key={id} type="button" onClick={() => setOnly(only === id ? "" : id)} data-testid={`deals-filter-${id || "all"}`}
      className={`px-2.5 py-1 rounded-full border text-[0.6875rem] ${only === id ? "bg-[#1A2E2C] text-white border-[#1A2E2C]" : "bg-white border-[#D9E6E3] text-[#41524F]"}`}>
      {label} ({id ? count(id) : suppliers.length})
    </button>
  );
  return (
    <details className="mt-5 rounded-2xl border border-[#D9E6E3] p-4" data-testid="suppliers-by-section">
      <summary className="cursor-pointer text-sm font-medium text-[#1A2E2C]">
        Sections of all suppliers <span className="text-xs text-[#5B6F6B] font-normal">— what each one deals in (a section on the board shows only its suppliers)</span>
      </summary>
      <div className="mt-3 flex flex-wrap gap-1.5">
        {chip("", "All")}
        {CATEGORIES.map((c) => chip(c.id, (["veterinary", "homeopathy", "milk"].includes(c.id) ? c.short : c.label)))}
        {chip("none", "Not set")}
      </div>
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a supplier…" data-testid="deals-search"
        className="mt-3 w-full max-w-sm px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
      <div className="mt-3 max-h-[26rem] overflow-y-auto divide-y divide-[#E5EFED]">
        {shown.map((s) => (
          <div key={s.id} className="py-2 flex flex-wrap items-center justify-between gap-2" data-testid={`deals-row-${s.id}`}>
            <span className="text-sm text-[#1A2E2C] break-words min-w-0">{s.name}</span>
            <DealsInChips value={s.deals_in || []} onChange={(v) => onChange(s, v)} testid={`deals-row-chips-${s.id}`} />
          </div>
        ))}
        {shown.length === 0 && <div className="py-3 text-sm text-[#5B6F6B]">No suppliers here.</div>}
      </div>
      <p className="text-xs text-[#5B6F6B] mt-2">Suppliers with nothing set show in every section. New suppliers from Tally start with nothing set.</p>
    </details>
  );
}

// Tap the board sections a supplier deals in (any number of them)
function DealsInChips({ value = [], onChange, testid }) {
  return (
    <div className="flex flex-wrap gap-1.5" data-testid={testid}>
      {CATEGORIES.map((c) => {
        const on = value.includes(c.id);
        return (
          <button key={c.id} type="button" aria-pressed={on} data-testid={`${testid}-${c.id}`}
            onClick={() => onChange(on ? value.filter((x) => x !== c.id) : [...value, c.id])}
            className="px-3 py-1 rounded-full border text-xs font-medium transition-colors"
            style={on ? { color: "white", backgroundColor: c.color, borderColor: c.color } : { color: c.color, backgroundColor: c.bg, borderColor: c.bg }}>
            {on ? "✓ " : ""}{(["veterinary", "homeopathy", "milk"].includes(c.id) ? c.short : c.label)}
          </button>
        );
      })}
    </div>
  );
}

// "HIND PHARMACEUTICAL TRADERS" and "Hind Pharmaceutical Traders (NEW)" -> same key
const supplierKey = (name) =>
  name.toLowerCase().replace(/\(.*?\)/g, " ").replace(/\b(new|old)\b/g, " ").replace(/[^a-z0-9]/g, "");

// Always the newest Android app: built on GitHub, kept on this server (works while GitHub is private)
const APK_URL = `${window.location.origin}/api/app/Stockbook.apk`;
// Install messages saved earlier had the GitHub link, which doesn't open while the code is private
const OLD_APK_LINK = /https:\/\/github\.com\/StockBook07\/Stockbook\/releases\/[^\s]*Stockbook\.apk/gi;
const withServerLink = (text) => (text || "").replace(OLD_APK_LINK, APK_URL);
// The server the Android app opens by itself (android MainActivity DEFAULT_URL)
const APP_SERVER = "https://stockbook07.duckdns.org";

const DEFAULT_INSTALL_MESSAGE = [
  "📱 Stockbook app – install kaise karein",
  "",
  "1. App download karein:",
  `   ${APK_URL}`,
  '   (Phone pooche to "Install unknown apps" ko Allow karein)',
  "",
  "2. Login karein:",
  "   Username - ",
  "   Password - ",
].join("\n");

/** Message for a new employee: the admin can change it (add / delete lines); saved on the server for every device. */
function InstallMessage({ copy }) {
  const [saved, setSaved] = useState("");    // "" = the standard message
  const [text, setText] = useState(DEFAULT_INSTALL_MESSAGE);
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    api.get("/install-message").then(({ data }) => { const t = withServerLink(data.text); setSaved(t); setText(t || DEFAULT_INSTALL_MESSAGE); }).catch(() => {});
  }, []);
  const msg = saved || DEFAULT_INSTALL_MESSAGE;
  const save = async (value) => {
    setBusy(true);
    try {
      const v = value.trim() === DEFAULT_INSTALL_MESSAGE.trim() ? "" : value;
      const { data } = await api.put("/install-message", { text: v });
      setSaved(data.text || ""); setText(data.text || DEFAULT_INSTALL_MESSAGE); setEditing(false);
      toast.success(data.text ? "Message saved" : "Standard message back");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-4 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-3 sm:p-4" data-testid="install-message">
      <div className="flex items-start justify-between gap-2">
        <div>
          <div className="text-sm font-medium text-[#1A2E2C]">Message for an employee</div>
          <div className="text-xs text-[#5B6F6B] mt-0.5">Copy it or send it on WhatsApp, then fill in their username and password. Tap Edit to add or delete lines.</div>
        </div>
        {!editing && (
          <button type="button" onClick={() => { setText(msg); setEditing(true); }} data-testid="install-message-edit"
            className="pill-btn shrink-0 inline-flex items-center gap-1.5 px-4 py-1.5 border border-[#D9E6E3] bg-white text-xs text-[#1A2E2C]">
            <Pencil size={13} /> Edit
          </button>
        )}
      </div>
      {editing ? (
        <>
          <textarea value={text} onChange={(e) => setText(e.target.value)} rows={Math.max(8, text.split("\n").length + 3)} autoFocus
            data-testid="install-message-input"
            className="mt-3 w-full text-[0.8125rem] leading-relaxed font-sans text-[#1A2E2C] bg-white rounded-xl border border-[#D9E6E3] p-3 focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
          <div className="mt-2 flex flex-wrap gap-2">
            <button type="button" disabled={busy || !text.trim()} onClick={() => save(text)} data-testid="install-message-save"
              className="pill-btn inline-flex items-center gap-2 px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">Save</button>
            <button type="button" disabled={busy} onClick={() => { setText(msg); setEditing(false); }} data-testid="install-message-cancel"
              className="pill-btn inline-flex items-center gap-2 px-5 py-2 border border-[#D9E6E3] bg-white text-sm text-[#1A2E2C]">Cancel</button>
            {saved && (
              <button type="button" disabled={busy} onClick={() => { if (window.confirm("Go back to the standard message? Your changes will be removed.")) save(""); }}
                data-testid="install-message-reset"
                className="pill-btn inline-flex items-center gap-2 px-5 py-2 border border-[#D9E6E3] bg-white text-sm text-[#5B6F6B]">
                <RefreshCw size={14} /> Standard message
              </button>
            )}
          </div>
        </>
      ) : (
        <>
          <pre className="mt-3 whitespace-pre-wrap [overflow-wrap:anywhere] text-[0.8125rem] leading-relaxed font-sans text-[#1A2E2C] bg-white rounded-xl border border-[#D9E6E3] p-3" data-testid="install-message-text">{msg}</pre>
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" onClick={() => copy(msg, "Message")} data-testid="install-message-copy"
              className="pill-btn inline-flex items-center gap-2 px-5 py-2 bg-[#0F766E] text-white text-sm">
              <Copy size={15} /> Copy message
            </button>
            <button type="button" onClick={() => openExternal(whatsappUrl("", msg))} data-testid="install-message-whatsapp"
              className="pill-btn inline-flex items-center gap-2 px-5 py-2 border border-[#D9E6E3] bg-white text-sm text-[#1A2E2C]">
              <MessageCircle size={15} /> Send on WhatsApp
            </button>
          </div>
        </>
      )}
    </div>
  );
}

function likelyDuplicates(suppliers) {
  const groups = {};
  suppliers.forEach((s) => {
    const k = supplierKey(s.name);
    if (k) (groups[k] = groups[k] || []).push(s);
  });
  return Object.values(groups).filter((g) => g.length > 1);
}


function UserRow({ u, isMe, onDelete, onChanged }) {
  const [shown, setShown] = useState(null);     // the password, once the eye is pressed
  const [editing, setEditing] = useState(false);
  const [pw, setPw] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [busy, setBusy] = useState(false);

  const toggleEye = async () => {
    if (shown !== null) { setShown(null); return; }
    try {
      const { data } = await api.get(`/users/${u.id}/password`);
      setShown(data.password ?? "");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const save = async (e) => {
    e.preventDefault();
    if (pw.length < 4) { toast.error("Password must be at least 4 characters"); return; }
    setBusy(true);
    try {
      const { data } = await api.put(`/users/${u.id}/password`, { password: pw });
      if (data.token) localStorage.setItem("access_token", data.token); // my own: stay logged in here
      toast.success(isMe ? "Your password is changed. Other devices need to log in again." : `Password changed for ${u.name}. They need to log in again.`);
      setEditing(false); setPw(""); setShown(null); onChanged();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  return (
    <li className="rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] px-3 py-2.5" data-testid={`user-${u.id}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="flex items-center gap-2.5 min-w-[8.5rem] flex-1">
          <div className="w-8 h-8 rounded-full bg-[#0F766E]/10 flex items-center justify-center text-[#0F766E] shrink-0"><User size={15} /></div>
          <div className="min-w-0">
            <div className="text-[#1A2E2C] truncate">{u.name}{isMe && <span className="text-xs text-[#5B6F6B]"> (you)</span>}</div>
            <div className="text-xs text-[#5B6F6B] capitalize">{u.role}</div>
          </div>
        </div>
        <div className="text-sm min-w-[6.5rem]">
          <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B]">Username</div>
          <div className="text-[#1A2E2C] font-mono" data-testid={`username-${u.id}`}>{u.username}</div>
        </div>
        <div className="text-sm min-w-[7.5rem]">
          <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B]">Password</div>
          <div className="flex items-center gap-1.5">
            <span className="font-mono text-[#1A2E2C]" data-testid={`password-${u.id}`}>
              {shown === null ? "••••••••" : shown === "" ? <span className="font-sans text-xs text-[#5B6F6B]">Not saved — set a new one to see it</span> : shown}
            </span>
            <button type="button" onClick={toggleEye} title={shown === null ? "Show password" : "Hide password"} data-testid={`eye-${u.id}`}
              className="p-1 rounded-full text-[#5B6F6B] hover:text-[#1A2E2C] hover:bg-white">
              {shown === null ? <Eye size={16} strokeWidth={1.75} /> : <EyeOff size={16} strokeWidth={1.75} />}
            </button>
          </div>
        </div>
        <div className="flex items-center gap-1 ml-auto">
          <button data-testid={`reset-password-${u.id}`} onClick={() => setEditing((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs text-[#1A2E2C] border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1]">
            <KeyRound size={13} /> Change password
          </button>
          {!isMe && (
            <button data-testid={`delete-user-${u.id}`} onClick={onDelete} title="Delete login" className="p-2 rounded-full text-[#5B6F6B] hover:text-[#B04A3A] hover:bg-[#F7E9E4]">
              <Trash2 size={14} />
            </button>
          )}
        </div>
      </div>
      {editing && (
        <form onSubmit={save} className="mt-3 flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white">
            <input autoFocus type={showNew ? "text" : "password"} value={pw} onChange={(e) => setPw(e.target.value)}
              placeholder={`New password for ${u.name}`} data-testid={`new-password-${u.id}`}
              className="w-52 text-sm bg-transparent focus:outline-none" />
            <button type="button" onClick={() => setShowNew((v) => !v)} className="text-[#5B6F6B] hover:text-[#1A2E2C]" title={showNew ? "Hide" : "Show"}>
              {showNew ? <EyeOff size={15} strokeWidth={1.75} /> : <Eye size={15} strokeWidth={1.75} />}
            </button>
          </div>
          <button type="submit" disabled={busy} data-testid={`save-password-${u.id}`} className="pill-btn px-4 py-1.5 bg-[#0F766E] text-white text-xs disabled:opacity-50">Save</button>
          <button type="button" onClick={() => { setEditing(false); setPw(""); }} className="px-3 py-1.5 text-xs text-[#5B6F6B]">Cancel</button>
        </form>
      )}
    </li>
  );
}

export default function Settings() {
  const [findSetting, setFindSetting] = useState(() => new URLSearchParams(window.location.search).get("find") || ""); // ?find= from the setup checklist
  const [noSettingFound, setNoSettingFound] = useState(false);
  useEffect(() => { // after the cards have checked the words: is any card left?
    if (!findSetting.trim()) { setNoSettingFound(false); return undefined; }
    const t = setTimeout(() => setNoSettingFound(!document.querySelector('[data-settings-card="shown"]')), 50);
    return () => clearTimeout(t);
  }, [findSetting]);
  const { user } = useAuth();
  // The server's own settings (updates, disk, health alerts) are only for the server owner's shop
  const owner = !user?.shop || !!user.shop.owner;
  const [suppliers, setSuppliers] = useState([]);
  const [supplierName, setSupplierName] = useState("");
  const [newDeals, setNewDeals] = useState([]);
  const [users, setUsers] = useState([]);
  const [newUser, setNewUser] = useState({ name: "", username: "", password: "", role: "employee" });

  const load = useCallback(async () => {
    try {
      const [s, u] = await Promise.all([api.get("/suppliers"), api.get("/users")]);
      setSuppliers(s.data); setUsers(u.data);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  }, []);

  useEffect(() => { load(); }, [load]);
  useLiveRefresh(load); // suppliers / logins changed on another phone or computer show here at once

  // ---- Supplier WhatsApp numbers ----
  const [phoneEdit, setPhoneEdit] = useState({}); // id -> text being typed
  const savePhone = async (s, typed) => {
    const phone = (typed ?? phoneEdit[s.id] ?? s.phone ?? "").trim();
    try {
      const { data } = await api.put(`/suppliers/${s.id}`, { phone });
      setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, ...data } : x)));
      setPhoneEdit((p) => { const n = { ...p }; delete n[s.id]; return n; });
      toast.success(phone ? `WhatsApp number saved for ${s.name}` : "Number removed");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const [nameEdit, setNameEdit] = useState(null); // { id, text }: supplier being renamed
  const saveName = async (s) => {
    const name = (nameEdit?.text || "").replace(/\s+/g, " ").trim();
    if (!name) { toast.error("Type the supplier name"); return; }
    if (name === s.name) { setNameEdit(null); return; }
    try {
      const { data } = await api.put(`/suppliers/${s.id}`, { name });
      setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, ...data } : x)).sort(byName));
      setNameEdit(null);
      toast.success(`Renamed to ${data.name}`);
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const saveDeals = async (s, deals_in) => {
    setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, deals_in } : x)));
    try {
      const { data } = await api.put(`/suppliers/${s.id}`, { deals_in });
      setSuppliers((p) => p.map((x) => (x.id === s.id ? { ...x, ...data } : x)));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); load(); }
  };
  const phoneFromContacts = async (s) => {
    try {
      const c = await pickContact();
      if (!c) return;
      if (!c.phone) { toast.error(`${c.name || "That contact"} has no phone number`); return; }
      await savePhone(s, c.phone);
    } catch (err) { toast.error("Couldn't open the contacts: " + (err?.message || "not allowed")); }
  };

  // ---- Board: carry unordered items to the next day ----
  const [carry, setCarry] = useState(null);
  const [hideOrderedItems, setHideOrderedItems] = useState(null);
  const takeBoard = (d) => { setCarry(d.carry_forward); setHideOrderedItems(!!d.hide_ordered_items); };
  useEffect(() => { api.get("/board-settings").then((r) => takeBoard(r.data)).catch(() => {}); }, []);
  const saveBoard = async (change) => {
    try { const { data } = await api.put("/board-settings", change); takeBoard(data); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const toggleCarry = () => saveBoard({ carry_forward: !carry });
  const toggleHideOrderedItems = () => saveBoard({ hide_ordered_items: !hideOrderedItems });
  // ---- Mark as urgent: on/off for everyone ----
  const { urgent: urgentOn } = useFeatures();
  const toggleUrgent = async () => {
    try {
      const { data } = await api.put("/features", { urgent: !urgentOn });
      setFeatures(data);
      toast.success(data.urgent ? "Mark as urgent is on" : "Mark as urgent is off");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const allowNotifications = async () => {
    const ok = await askNotificationPermission();
    if (ok) { notify("Stockbook", "Notifications are on. Urgent items will show up here."); toast.success("Notifications on"); }
    else toast.error("Notifications are blocked. Allow them in the browser / phone settings.");
  };

  // ---- Backups ----
  const [backupInfo, setBackupInfo] = useState(null);
  const [backingUp, setBackingUp] = useState(false);
  const loadBackup = useCallback(async () => {
    try { const { data } = await api.get("/backup/status"); setBackupInfo(data); } catch { /* not critical */ }
  }, []);
  useEffect(() => { loadBackup(); }, [loadBackup]);
  const backupNow = async () => {
    setBackingUp(true);
    try {
      const { data } = await api.post("/backup/now");
      if (data.extra_ok === false) toast.error(`Saved on this computer, but not on ${data.extra_dir}: ${data.extra_error}`, { duration: 10000 });
      else toast.success(data.extra_ok ? `Backup saved on this computer and on ${data.extra_dir}` : "Backup saved on this computer");
      loadBackup();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
    } finally { setBackingUp(false); }
  };

  // ---- Update Stockbook (server) ----
  const [version, setVersion] = useState(null);
  const [checking, setChecking] = useState(false);
  const [updating, setUpdating] = useState("");
  const loadVersion = useCallback(async (check = false) => {
    if (check) setChecking(true);
    try { const { data } = await api.get("/system/version", { params: { check } }); setVersion(data); return data; }
    catch { return null; }
    finally { if (check) setChecking(false); }
  }, []);
  useEffect(() => { loadVersion(true); }, [loadVersion]);
  const toggleAutoUpdate = async () => {
    const on = !version?.auto_update;
    try { const { data } = await api.put("/system/auto-update", { on }); setVersion((v) => ({ ...v, auto_update: data.auto_update })); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const [makingKey, setMakingKey] = useState(false);
  const makeAccessKey = async () => {
    setMakingKey(true);
    try { const { data } = await api.post("/system/access-key"); setVersion((v) => ({ ...v, access: data })); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setMakingKey(false); }
  };
  const updateNow = async () => {
    if (!window.confirm("Update Stockbook now?\n\nA safety backup is made first. Everyone can keep working: the other phones and computers switch to the new version by themselves.")) return;
    const before = version?.commit;
    try { await api.post("/system/update"); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail), { duration: 10000 }); return; }
    setUpdating("Starting…");
    const started = Date.now();
    const poll = async () => {
      let data = null;
      try { data = (await api.get("/system/version")).data; } catch { /* restarting */ }
      if (data?.update?.error) { setUpdating(""); toast.error(`Update failed: ${data.update.error}`, { duration: 15000 }); return; }
      if (data && data.commit && data.commit !== before && !data.update?.running) {
        setUpdating(""); toast.success("Stockbook is updated. Reloading…");
        setTimeout(() => reloadToNewest(), 1500);
        return;
      }
      if (data?.update?.step) setUpdating(data.update.step + "…");
      else if (!data) setUpdating("Restarting…");
      if (Date.now() - started > 10 * 60 * 1000) { setUpdating(""); toast.error("The update is taking long. Open Settings again in a few minutes."); return; }
      setTimeout(poll, 3000);
    };
    setTimeout(poll, 2000);
  };

  // ---- Keys for other computers ----
  const [keys, setKeys] = useState(null);
  const loadKeys = useCallback(async () => {
    try { const { data } = await api.get("/keys"); setKeys(data); } catch { /* not critical */ }
  }, []);
  useEffect(() => { loadKeys(); }, [loadKeys]);
  const copy = async (text, what) => {
    try {
      if (window.StockbookAndroid) window.StockbookAndroid.copyText(text);
      else await navigator.clipboard.writeText(text);
      toast.success(`${what} copied`);
    } catch { toast.error("Couldn't copy — select it and copy by hand"); }
  };
  const renewKey = async (name) => {
    if (!window.confirm("Make a new key? The old key stops working, so you'll have to enter the new one on that computer.")) return;
    try { await api.post(`/keys/${name}/new`); loadKeys(); toast.success("New key made"); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  // ---- Full backup download / restore ----
  const downloadFullBackup = async () => {
    try {
      const res = await api.get("/backup/download", { responseType: "blob" });
      const name = `stockbook-full-backup-${new Date().toISOString().slice(0, 10)}.zip`;
      await saveDownload(res.data, name, "application/zip");
    } catch (err) { toast.error("Backup download failed"); }
  };
  const restoreBackup = async (e) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    if (!window.confirm(`Replace ALL data here with "${file.name}"?\n\nA safety copy of the current data is made first. Everyone will need to log in again.`)) return;
    const fd = new FormData(); fd.append("file", file);
    try {
      await api.post("/backup/restore", fd, { headers: { "Content-Type": "multipart/form-data" } });
      alert("Restored. Please log in again.");
      try { await api.post("/auth/logout"); } catch { /* fine */ }
      localStorage.removeItem("access_token");
      window.location.href = "/login";
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  // ---- Tally connection ----
  const [tally, setTally] = useState(null);
  const [syncing, setSyncing] = useState(false);
  const toggleAuto = async () => {
    const auto = tally?.tally_agent_auto === false;
    setTally((t) => ({ ...t, tally_agent_auto: auto }));
    try {
      const { data } = await api.put("/tally/auto", { auto });
      setTally((t) => ({ ...t, ...data }));
      toast.success(auto ? "Automatic sync on: every 30 minutes" : "Automatic sync off: Tally syncs only when you press Sync now");
    } catch (err) {
      setTally((t) => ({ ...t, tally_agent_auto: !auto }));
      toast.error(formatApiError(err.response?.data?.detail));
    }
  };
  const loadTally = useCallback(async () => {
    try { const { data } = await api.get("/tally/settings"); setTally(data); } catch { /* shown on save */ }
  }, []);
  useEffect(() => { loadTally(); }, [loadTally]);

  const saveTally = async (extra = {}) => {
    const body = {
      tally_url: tally.tally_url,
      tally_company: tally.tally_company,
      tally_auto_minutes: Number(tally.tally_auto_minutes) || 0,
      tally_history_days: Number(tally.tally_history_days) || 365,
      ...extra,
    };
    const { data } = await api.put("/tally/settings", body);
    setTally(data);
    return data;
  };

  // Sync runs in the background on the shop computer; poll for progress until it finishes
  const syncTally = async () => {
    setSyncing(true);
    try {
      await saveTally();
      await api.post("/tally/sync");
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail), { duration: 10000 });
      setSyncing(false);
      return;
    }
    const poll = async () => {
      try {
        const { data } = await api.get("/tally/settings");
        setTally(data);
        if (data.tally_running) { setTimeout(poll, 1500); return; }
        setSyncing(false);
        if (data.tally_last_ok === "1") toast.success(`Synced with Tally — ${data.tally_last_status.replace(/^OK: /, "")}`, { duration: 8000 });
        else toast.error(data.tally_last_status, { duration: 12000 });
        load();
      } catch { setTimeout(poll, 3000); }
    };
    setTimeout(poll, 800);
  };

  // If a sync is already running (e.g. automatic one, or the page was reloaded), show its progress
  useEffect(() => {
    if (tally?.tally_running && !syncing) {
      setSyncing(true);
      const t = setInterval(async () => {
        try {
          const { data } = await api.get("/tally/settings");
          setTally(data);
          if (!data.tally_running) { clearInterval(t); setSyncing(false); }
        } catch { /* keep trying */ }
      }, 2000);
      return () => clearInterval(t);
    }
  }, [tally?.tally_running]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- Tally on the shop computer ("Sync now" from anywhere) ----
  const agentMode = !!tally?.tally_agent_seen;
  const agentOnline = agentMode && Date.now() - new Date(tally.tally_agent_seen).getTime() < 6 * 60 * 1000;
  const agentConnecting = tally?.tally_agent_request === "connect";
  const agentBusy = !!(tally?.tally_agent_running || (tally?.tally_agent_request && !agentConnecting));
  const tallyCheck = tally?.tally_agent_tally;
  const timeAgo = (iso) => {
    const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    if (m < 1) return "just now";
    if (m < 60) return `${m} min ago`;
    if (m < 48 * 60) return `${Math.round(m / 60)} h ago`;
    return new Date(iso).toLocaleString();
  };
  const waitingRef = React.useRef(false);
  const requestSync = async (mode) => {
    if (mode === "all" && !window.confirm("Read ALL old bills from Tally?\n\nFirst open every company in Tally on the shop computer (older years too). It can take a while.")) return;
    try {
      const { data } = await api.post("/tally/request-sync", { mode });
      setTally((t) => ({ ...t, ...data }));
      waitingRef.current = true;
      toast.success(agentOnline ? "Sent to the shop computer — it starts within about 2 minutes" : "Saved. It starts when the shop computer with Tally is on.");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const connectRef = React.useRef(null);
  const connectTally = async () => {
    try {
      const { data } = await api.post("/tally/connect");
      setTally((t) => ({ ...t, ...data }));
      connectRef.current = data.tally_agent_requested_at || new Date().toISOString();
      toast.success(agentOnline ? "Asking the shop computer — the answer comes within about 2 minutes" : "Saved. The shop computer answers when it is on.");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const cancelConnect = async () => {
    try {
      const { data } = await api.post("/tally/cancel-connect");
      connectRef.current = null;
      setTally((t) => ({ ...t, ...data }));
      toast.success("Stopped connecting");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const stopSync = async () => {
    if (!window.confirm("Stop the Tally sync?\n\nIt stops after the step it is on. Bills already sent are kept.")) return;
    try {
      const { data } = await api.post("/tally/stop-sync");
      waitingRef.current = false;
      setTally((t) => ({ ...t, ...data, tally_last_status: data.tally_last_status ?? t.tally_last_status }));
      toast.success("Stopped. The shop computer stops after the step it is on.");
      api.get("/tally/settings").then((r) => setTally(r.data)).catch(() => {});
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  useEffect(() => {
    if (!agentMode) return;
    const t = setInterval(async () => {
      try {
        const { data } = await api.get("/tally/settings");
        setTally(data);
        const chk = data.tally_agent_tally;
        if (connectRef.current && chk && chk.at >= connectRef.current) {
          connectRef.current = null;
          if (chk.open) toast.success(chk.text || "Tally is open", { duration: 10000 });
          else toast.error(chk.text || "Tally is not open", { duration: 15000 });
        }
        if (waitingRef.current && !data.tally_agent_running && !data.tally_agent_request) {
          waitingRef.current = false;
          if (data.tally_last_ok === "1") toast.success(`Synced with Tally — ${data.tally_last_status.replace(/^OK: /, "")}`, { duration: 10000 });
          else toast.error(data.tally_last_status, { duration: 15000 });
          load();
        }
      } catch { /* keep trying */ }
    }, agentBusy || agentConnecting ? 3000 : 30000);
    return () => clearInterval(t);
  }, [agentMode, agentBusy, agentConnecting, load]);

  const addSupplier = async (e) => {
    e.preventDefault();
    if (!supplierName.trim()) return;
    try {
      await api.post("/suppliers", { name: supplierName, deals_in: newDeals });
      setSupplierName(""); setNewDeals([]); load(); toast.success("Supplier added");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const deleteSupplier = async (id) => {
    if (!window.confirm("Delete this supplier? Medicines will become unassigned.")) return;
    try { await api.delete(`/suppliers/${id}`); load(); } catch { toast.error("Failed"); }
  };

  const [pickedSupplier, setPickedSupplier] = useState("");
  const [mergeFrom, setMergeFrom] = useState("");
  const [mergeInto, setMergeInto] = useState("");

  const mergeSuppliers = async (fromId, intoId) => {
    const from = suppliers.find((s) => s.id === fromId);
    const into = suppliers.find((s) => s.id === intoId);
    if (!from || !into || fromId === intoId) return;
    if (!window.confirm(`Merge "${from.name}" into "${into.name}"?\n\nAll medicines and today's items under "${from.name}" will move to "${into.name}", and "${from.name}" will be removed.`)) return;
    try {
      const { data } = await api.post(`/suppliers/${fromId}/merge`, { into_id: intoId });
      toast.success(`Merged into ${data.kept}`);
      setMergeFrom(""); setMergeInto("");
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const addUser = async (e) => {
    e.preventDefault();
    try {
      await api.post("/users", newUser);
      setNewUser({ name: "", username: "", password: "", role: "employee" });
      load(); toast.success("Account created");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const deleteUser = async (id) => {
    if (!window.confirm("Delete this user?")) return;
    try { await api.delete(`/users/${id}`); load(); } catch { toast.error("Failed"); }
  };

  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-5xl">
        <div className="mb-6 md:mb-10">
          <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Configuration</div>
          <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#1A2E2C]">Settings</h1>
        </div>

        {/* Find a setting: cards that don't match hide, matching cards open */}
        <div className="relative max-w-md mb-4">
          <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
          <input value={findSetting} onChange={(e) => setFindSetting(e.target.value)} data-main-input
            onKeyDown={(e) => { if (e.key === "Escape" && findSetting) { e.preventDefault(); setFindSetting(""); } }}
            placeholder="Find a setting… (e.g. password, backup, tally)" data-testid="settings-search" aria-label="Find a setting"
            className="w-full pl-11 pr-10 py-3 rounded-full bg-white border border-[#D9E6E3] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
          {findSetting && (
            <button type="button" onClick={() => setFindSetting("")} aria-label="Clear search" data-testid="settings-search-clear"
              className="absolute right-2 top-1/2 -translate-y-1/2 p-1.5 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={16} /></button>
          )}
        </div>
        {findSetting.trim() && noSettingFound && (
          <p className="mb-4 text-sm text-[#5B6F6B]" data-testid="settings-search-empty">No setting matches “{findSetting.trim()}”.</p>
        )}
        <SettingsSearch.Provider value={findSetting}>

        {owner ? <OwnerShopsLink /> : <ShopPlanCard shop={user?.shop} />}
        <FeaturesCard className="" />

        <SettingsGroup title="Shop & team" />

        <SettingsSection id="text-size-card" keywords="text size font big small bada chhota zoom letters read" title="Text size" icon={Type}
          desc="Bigger or smaller letters, for this phone or computer only">
          <div className="mt-3"><TextSizeSwitch /></div>
          <p className="mt-2 text-xs text-[#5B6F6B]">Every screen grows or shrinks together and still fits the screen. Each phone keeps its own choice.</p>
        </SettingsSection>
        {/* Team accounts */}
        <SettingsSection id="language-card" keywords="language hindi english bhasha भाषा हिन्दी" title="Language" icon={Languages}
          desc="English or हिन्दी, for this phone or computer only">
          <div className="mt-3"><LanguageSwitch /></div>
          <p className="mt-2 text-xs text-[#5B6F6B]">
            Each phone or computer chooses its own language, so one person can use Hindi while others keep English.
            Medicine names, customer names and notes stay exactly as typed.
          </p>
        </SettingsSection>
        <SettingsSection id="team-card" keywords="password login user staff employee account username role admin" title="Team accounts" icon={Users}
          desc={<>Logins for father, staff and yourself. Tap the eye to see a password, or change it.</>}>
          <div className="mt-4 grid gap-3 lg:grid-cols-[minmax(0,1fr)_17rem] items-start">
          <ul className="space-y-2" data-testid="users-list">
            {users.map((u) => (
              <UserRow key={u.id} u={u} isMe={u.id === user?.id} onDelete={() => deleteUser(u.id)} onChanged={load} />
            ))}
          </ul>
          <form onSubmit={addUser} className="rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4 lg:sticky lg:top-24" data-testid="new-login-card">
            <div className="text-sm font-semibold text-[#1A2E2C] mb-3 flex items-center gap-2"><Plus size={15} /> New login</div>
            <div className="grid sm:grid-cols-2 lg:grid-cols-1 gap-2">
              <input data-testid="new-user-name" required value={newUser.name} onChange={(e) => setNewUser({ ...newUser, name: e.target.value })} placeholder="Name" className="px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
              <select data-testid="new-user-role" value={newUser.role} onChange={(e) => setNewUser({ ...newUser, role: e.target.value })} className="px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30">
                <option value="employee">Employee</option>
                <option value="admin">Admin</option>
                <option value="desk">Desk (shop phone for visiting suppliers)</option>
              </select>
              <input data-testid="new-user-email" type="text" autoCapitalize="none" required value={newUser.username} onChange={(e) => setNewUser({ ...newUser, username: e.target.value })} placeholder="Mobile number (used to log in)" className="px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
              <PasswordInput testid="new-user-password" required value={newUser.password} onChange={(v) => setNewUser({ ...newUser, password: v })} placeholder="Password" className="w-full px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
            </div>
            <button data-testid="create-user-btn" type="submit" className="pill-btn mt-3 w-full sm:w-auto lg:w-full px-6 py-2.5 bg-[#0F766E] text-white text-sm">Create account</button>
          </form>
          </div>
          <GmailAccountCard />
        </SettingsSection>

        {/* Suppliers */}
        <SettingsSection id="suppliers-card" keywords="supplier distributor party agency deals in section pin phone whatsapp rename" title="Suppliers" icon={Truck}
          desc={<>Columns on the daily board · {suppliers.length.toLocaleString()} suppliers.</>}>
          <div className="mt-5 grid md:grid-cols-2 gap-4">
            <div>
              <div className="text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Find a supplier</div>
              <SupplierPicker suppliers={suppliers} value={pickedSupplier} onChange={setPickedSupplier} placeholder="Type a supplier name…" testid="supplier-find" />
              {(() => {
                const s = suppliers.find((x) => x.id === pickedSupplier);
                if (!s) return <div className="text-xs text-[#5B6F6B] mt-2">Pick one to set what it deals in, add its WhatsApp number or delete it.</div>;
                return (
                  <div className="mt-3 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] p-3" data-testid={`supplier-${s.id}`}>
                    {nameEdit?.id === s.id ? (
                      <div data-testid={`supplier-rename-${s.id}`}>
                        <div className="flex flex-wrap items-center gap-2">
                          <input autoFocus value={nameEdit.text} data-testid={`supplier-name-input-${s.id}`}
                            onChange={(e) => setNameEdit({ id: s.id, text: e.target.value })}
                            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); saveName(s); } else if (e.key === "Escape") { e.preventDefault(); setNameEdit(null); } }}
                            className="flex-1 min-w-[10rem] px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm font-medium text-[#1A2E2C] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
                          <button type="button" onClick={() => saveName(s)} data-testid={`supplier-name-save-${s.id}`}
                            className="pill-btn px-4 py-1.5 text-xs bg-[#0F766E] text-white">Save</button>
                          <button type="button" onClick={() => setNameEdit(null)}
                            className="pill-btn px-4 py-1.5 text-xs border border-[#D9E6E3] bg-white">Cancel</button>
                        </div>
                        <div className="text-[0.6875rem] text-[#5B6F6B] mt-1">The new name shows everywhere. Tally bills with the old name still go to this supplier.</div>
                      </div>
                    ) : (
                      <div className="flex items-start gap-2">
                        <div className="text-[#1A2E2C] font-medium break-words min-w-0">{s.name}</div>
                        <button type="button" onClick={() => setNameEdit({ id: s.id, text: s.name })} data-testid={`supplier-name-edit-${s.id}`}
                          title="Edit name" aria-label="Edit name"
                          className="shrink-0 inline-flex items-center gap-1 px-2 py-0.5 rounded-lg text-xs text-[#0F766E] hover:bg-[#EAF3F1]">
                          <Pencil size={13} /> Edit
                        </button>
                      </div>
                    )}
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <Phone size={14} strokeWidth={1.75} className={s.phone ? "text-[#115E59]" : "text-[#A9BFBA]"} />
                      <input value={phoneEdit[s.id] ?? s.phone ?? ""} inputMode="tel" placeholder="WhatsApp number"
                        data-testid={`supplier-phone-${s.id}`}
                        onChange={(e) => setPhoneEdit((p) => ({ ...p, [s.id]: e.target.value }))}
                        onKeyDown={(e) => { if (e.key === "Enter") savePhone(s); }}
                        className="flex-1 min-w-[8rem] max-w-[14rem] px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm" />
                      {canPickContact() && (
                        <button type="button" onClick={() => phoneFromContacts(s)} data-testid={`contact-${s.id}`} title="Pick from contacts"
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-xs text-[#0F766E] hover:bg-[#EAF3F1]">
                          <Contact size={14} strokeWidth={1.75} /> Contacts
                        </button>
                      )}
                      {phoneEdit[s.id] !== undefined && phoneEdit[s.id] !== (s.phone || "") && (
                        <button onClick={() => savePhone(s)} data-testid={`save-phone-${s.id}`}
                          className="pill-btn px-4 py-1.5 text-xs bg-[#0F766E] text-white">Save</button>
                      )}
                      <button data-testid={`delete-supplier-${s.id}`} onClick={async () => { await deleteSupplier(s.id); setPickedSupplier(""); }}
                        className="ml-auto inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs text-[#B04A3A] hover:bg-[#F7E9E4]">
                        <Trash2 size={13} /> Delete
                      </button>
                    </div>
                    <div className="mt-3">
                      <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B] mb-1">Deals in</div>
                      <DealsInChips value={s.deals_in || []} onChange={(v) => saveDeals(s, v)} testid={`supplier-deals-${s.id}`} />
                    </div>
                  </div>
                );
              })()}
            </div>
            <div>
              <div className="text-xs uppercase tracking-wider text-[#5B6F6B] mb-1.5">Add a supplier</div>
              <form onSubmit={addSupplier} className="flex gap-2">
                <input data-testid="supplier-name-input" value={supplierName} onChange={(e) => setSupplierName(e.target.value)} placeholder="Supplier name"
                  className="flex-1 min-w-0 px-4 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
                <button data-testid="add-supplier-btn" type="submit" className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 bg-[#0F766E] text-white text-sm">
                  <Plus size={15} /> Add
                </button>
              </form>
              <div className="mt-3">
                <div className="text-[0.6875rem] uppercase tracking-wider text-[#5B6F6B] mb-1">Deals in <span className="normal-case tracking-normal">(tap one or more)</span></div>
                <DealsInChips value={newDeals} onChange={setNewDeals} testid="new-supplier-deals" />
              </div>
            </div>
          </div>

          <SuppliersBySection suppliers={suppliers} onChange={saveDeals} />

          {/* Merge suppliers that are the same (e.g. old + "(NEW)" ledger in Tally) */}
          <div className="mt-5 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] p-4" data-testid="merge-suppliers">
            <div className="flex items-center gap-2 text-[#1A2E2C] font-medium text-sm">
              <GitMerge size={15} /> Same supplier, two names?
            </div>
            <div className="mt-3 grid md:grid-cols-[1fr_1fr_auto] gap-2 text-sm">
              <SupplierPicker suppliers={suppliers} value={mergeFrom} onChange={setMergeFrom} placeholder="Merge this supplier…" testid="merge-from" />
              <SupplierPicker suppliers={suppliers} value={mergeInto} onChange={setMergeInto} exclude={mergeFrom} placeholder="…into this one (keep)" testid="merge-into" />
              <button data-testid="merge-btn" disabled={!mergeFrom || !mergeInto} onClick={() => mergeSuppliers(mergeFrom, mergeInto)}
                className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40">Merge</button>
            </div>
            {likelyDuplicates(suppliers).length > 0 && (
              <details className="mt-3">
                <summary className="cursor-pointer text-sm text-[#0F766E]">Look alike: {likelyDuplicates(suppliers).length} possible pairs</summary>
                {likelyDuplicates(suppliers).map((group) => (
                  <div key={group.map((s) => s.id).join()} className="mt-2 rounded-xl bg-white border border-[#D9E6E3] p-3 text-sm" data-testid="duplicate-suggestion">
                    <div className="text-[#1A2E2C]">{group.map((s) => s.name).join("  ·  ")}</div>
                    <div className="flex flex-wrap gap-2 mt-2">
                      {group.map((keep) => (
                        <button key={keep.id} data-testid={`keep-${keep.id}`}
                          onClick={async () => { for (const other of group.filter((s) => s.id !== keep.id)) await mergeSuppliers(other.id, keep.id); }}
                          className="pill-btn px-3 py-1.5 border border-[#0F766E] text-[#0F766E] text-xs hover:bg-[#0F766E] hover:text-white">
                          Keep "{keep.name}"
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </details>
            )}
          </div>
        </SettingsSection>
        <DeskCard suppliers={suppliers} />
        <CompaniesCard />

        <SettingsGroup title="Daily work" />
        {owner && <NotebookCard />}

        {/* Mark as urgent: on/off for everyone (switch visible without opening the card) */}
        <SettingsSection id="urgent-settings" keywords="urgent red important" title="Mark as urgent" icon={AlertTriangle}
          desc={urgentOn ? "On — the team can mark items URGENT." : "Off — hidden everywhere."}
          right={
            <button type="button" role="switch" aria-checked={urgentOn} aria-label="Mark as urgent" onClick={toggleUrgent} data-testid="urgent-feature"
              className={`relative inline-flex h-7 w-12 items-center rounded-full transition-colors ${urgentOn ? "bg-[#0F766E]" : "bg-[#B7CBC7]"}`}>
              <span className={`inline-block h-5 w-5 rounded-full bg-white shadow transition-transform ${urgentOn ? "translate-x-6" : "translate-x-1"}`} />
            </button>
          }>
          <p className="mt-2 text-sm text-[#5B6F6B]">
            When it's off, the "Mark as urgent" button, the red URGENT badges, the urgent ring and the Urgent filter in History are hidden for everyone.
            Turn it on again and they all come back in their places.
          </p>
        </SettingsSection>

        {/* Shloka of the day, health tip, festivals, line under messages */}
        <DailyContentCard />
        <MotionCard />

        {/* Daily board + alerts */}
        <SettingsSection id="board-settings" keywords="daily list board carry forward reminder alert time morning hide ordered items" title="Daily list & alerts" icon={CalendarClock}
          desc={urgentOn ? "Move unordered items to the next day, hide ordered items, and urgent-item notifications." : "Move unordered items to the next day, and hide ordered items."}>
          {carry !== null && (
            <label className="mt-4 flex items-start gap-3 cursor-pointer">
              <input type="checkbox" checked={carry} onChange={toggleCarry} data-testid="carry-forward" className="mt-1 h-4 w-4 accent-[#0F766E]" />
              <span className="text-sm text-[#1A2E2C]">
                Move items that weren't ordered to the next day
                <span className="block text-xs text-[#5B6F6B]">Each morning, yesterday's unordered items come to today's list so nothing is forgotten. Ordered items stay in their day's history.</span>
              </span>
            </label>
          )}
          {hideOrderedItems !== null && (
            <label className="mt-4 flex items-start gap-3 cursor-pointer">
              <input type="checkbox" checked={hideOrderedItems} onChange={toggleHideOrderedItems} data-testid="hide-ordered-items" className="mt-1 h-4 w-4 accent-[#0F766E]" />
              <span className="text-sm text-[#1A2E2C]">
                Hide ordered items on the board
                <span className="block text-xs text-[#5B6F6B]">Once an item is ticked as ordered it leaves the supplier's list on Today's Board, so only what's still to order is shown. Ordered items stay in History and the Short item list.</span>
              </span>
            </label>
          )}
          {urgentOn && notificationsSupported() && (
            <div className="mt-5">
              <button onClick={allowNotifications} data-testid="allow-notifications"
                className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]">
                <Bell size={15} /> Allow notifications on this device
              </button>
              <p className="text-xs text-[#5B6F6B] mt-2">When someone marks an item URGENT, admins get a ring and a notification.</p>
            </div>
          )}
          <p className="text-xs text-[#5B6F6B] mt-4">Add WhatsApp numbers in Suppliers above to send order lists with one tap.</p>
        </SettingsSection>

        {/* Keys for other computers */}
        <SettingsGroup title="Phones, computers & updates" />

        {keys && (
          <SettingsSection id="keys-settings" keywords="key api token computer connect" title="Keys for other computers" icon={KeyRound}
            desc={<>Type these into the helper scripts on the Tally computer and the shop laptop. Keep them private, like passwords.</>}>
            <div className="mt-4 space-y-3 text-sm">
              <div className="rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] p-3">
                <div className="text-xs uppercase tracking-wider text-[#5B6F6B]">Server address</div>
                <div className="flex items-center justify-between gap-2 mt-1">
                  <code className="break-all">{window.location.origin}</code>
                  <button onClick={() => copy(window.location.origin, "Address")} className="p-2 rounded-full hover:bg-white" title="Copy"><Copy size={14} /></button>
                </div>
              </div>
              {[["tally_push_key", "Tally upload key"], ["backup_key", "Backup key"]].map(([name, label]) => (
                <div key={name} className="rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] p-3" data-testid={`key-${name}`}>
                  <div className="text-xs uppercase tracking-wider text-[#5B6F6B]">{label}</div>
                  <div className="text-xs text-[#5B6F6B]">{keys[name]?.about}</div>
                  <div className="flex items-center justify-between gap-2 mt-1">
                    <code className="break-all">{keys[name]?.key}</code>
                    <div className="flex shrink-0">
                      <button onClick={() => copy(keys[name]?.key, label)} className="p-2 rounded-full hover:bg-white" title="Copy"><Copy size={14} /></button>
                      <button onClick={() => renewKey(name)} className="p-2 rounded-full hover:bg-white" title="Make a new key"><RefreshCw size={14} /></button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </SettingsSection>
        )}

        {/* Android app */}
        <SettingsSection id="android-app" keywords="android apk phone install download app" title="Android app" icon={Smartphone}
          desc={"Install the Stockbook app on phones — it updates itself."}>
          <ol className="mt-3 list-decimal pl-5 space-y-1.5 text-sm text-[#3E4F4C]">
            <li>
              On the phone, download the app:{" "}
              <a className="text-[#0F766E] underline break-all" href={APK_URL} target="_blank" rel="noreferrer" data-testid="apk-link">{APK_URL}</a>
            </li>
            <li>Open the downloaded <b>Stockbook.apk</b>. If the phone asks, allow "Install unknown apps" for Chrome / Files.</li>
            <li>Open Stockbook. The login page opens by itself — no address to type.</li>
            <li>Log in with the mobile number and password from <b>Team accounts</b> above.</li>
          </ol>
          {owner && <PhoneAppOnServer />}
          {owner && window.StockbookAndroid && typeof window.StockbookAndroid.changeServer === "function" && (
            <button type="button" onClick={() => window.StockbookAndroid.changeServer()}
              className="mt-2 text-xs text-[#5B6F6B] underline">Change this phone's server address</button>
          )}
          {owner && window.location.origin !== APP_SERVER && (
            <p className="mt-2 text-xs text-[#5B6F6B]" data-testid="server-address-note">
              The app opens <b className="break-all">{APP_SERVER}</b> by itself. To use this server instead, press the phone's
              Back button in the app → <b>Change server address</b> and type{" "}
              <b className="break-all" data-testid="server-address">{window.location.origin}</b>
            </p>
          )}
          <InstallMessage copy={copy} />
          {typeof window.StockbookAndroid?.checkForUpdate === "function" && (
            <div className="mt-4 flex flex-wrap items-center gap-3 rounded-xl bg-[#F5FAF9] border border-[#D9E6E3] p-3" data-testid="app-update">
              <span className="text-sm text-[#1A2E2C]">This phone: app version <b>{window.StockbookAndroid.appVersion?.() || "?"}</b></span>
              <button onClick={() => window.StockbookAndroid.checkForUpdate()} data-testid="app-update-check"
                className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 border border-[#D9E6E3] bg-white text-xs">
                <RefreshCw size={13} /> Check for app update
              </button>
            </div>
          )}
          <p className="text-xs text-[#5B6F6B] mt-3">
            The app updates itself: when a new version is out, each phone shows "Stockbook update — Update now" when the app is opened
            (within a few minutes), then one tap on Install. New screens and features come from the server straight away, without any app update.
          </p>
        </SettingsSection>

        {/* Update Stockbook */}
        {version && owner && (
          <SettingsSection id="update-card" keywords="update version new app upgrade latest automatic auto by itself" title="Update Stockbook" icon={Sparkles}
            desc={<>Version: <b data-testid="version-commit">{version.commit || "unknown"}</b>
              {version.date && <> · {version.date}</>}
              {version.subject && <span className="block text-xs mt-0.5">Last change: {version.subject}</span>}
              {version.update_available && !updating && <span className="block text-[#B04A3A] font-medium mt-0.5">A new version is available — open to update.</span>}</>}>
            {version.can_update ? (
              <>
                <div className="mt-3 text-sm" data-testid="update-status">
                  {updating ? <span className="text-[#0F766E] font-medium">Updating: {updating}</span>
                    : version.update_available ? <span className="text-[#B04A3A] font-medium">A new version is available.</span>
                    : version.latest ? <span className="text-[#115E59]">✓ This is the newest version.</span>
                    : <span className="text-[#5B6F6B]">Couldn't check for a new version right now.</span>}
                </div>
                {version.access?.needs_key && !updating && (
                  <div className="mt-3 rounded-xl border border-[#E8C9A0] bg-[#FBF3E8] p-3 sm:p-4 text-sm text-[#1A2E2C]" data-testid="access-key-box">
                    <div className="font-semibold">GitHub needs to allow this server</div>
                    <p className="mt-1 text-[#5B6F6B]">Your Stockbook code on GitHub is private, so the server needs its own key to get new versions. Do this once:</p>
                    {!version.access.public_key ? (
                      <button type="button" onClick={makeAccessKey} disabled={makingKey} data-testid="access-key-make"
                        className="pill-btn mt-3 inline-flex items-center gap-2 px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                        <KeyRound size={15} /> {makingKey ? "Making…" : "1. Make the server's key"}
                      </button>
                    ) : (
                      <ol className="mt-2 space-y-2 list-decimal pl-5">
                        <li>
                          <button type="button" data-testid="access-key-copy"
                            onClick={() => navigator.clipboard?.writeText(version.access.public_key).then(() => toast.success("Key copied"), () => toast.error("Select the key below and copy it"))}
                            className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] bg-white text-sm"><Copy size={14} /> Copy the key</button>
                          <textarea readOnly value={version.access.public_key} rows={2} onFocus={(e) => e.target.select()} data-testid="access-key-text"
                            className="mt-2 w-full text-xs font-mono p-2 rounded-lg border border-[#D9E6E3] bg-white break-all" />
                        </li>
                        <li>
                          Open <button type="button" onClick={() => openExternal(version.access.add_url)} data-testid="access-key-github"
                            className="text-[#0F766E] font-semibold underline">GitHub → Add deploy key</button> (log in to GitHub if it asks).
                        </li>
                        <li>Title: <b>Stockbook server</b>. Paste the key in the <b>Key</b> box. Leave <b>Allow write access</b> off. Press <b>Add key</b>.</li>
                        <li>Come back here and press <b>Check again</b>.</li>
                      </ol>
                    )}
                    <p className="mt-2 text-xs text-[#5B6F6B]">This key only lets the server read the code. Your data and passwords never go to GitHub.</p>
                  </div>
                )}
                <div className="mt-4 flex flex-wrap gap-3">
                  <button data-testid="update-now" onClick={updateNow} disabled={!!updating}
                    className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                    <Sparkles size={15} /> {updating ? "Updating…" : "Update now"}
                  </button>
                  <button data-testid="update-check" onClick={() => loadVersion(true)} disabled={checking || !!updating}
                    className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm disabled:opacity-50">
                    <RefreshCw size={15} className={checking ? "animate-spin" : ""} /> Check again
                  </button>
                </div>
                <p className="text-xs text-[#5B6F6B] mt-2">Works from a phone too. A safety backup is made first; your data is kept. Nobody has to stop working — every device switches to the new version by itself.</p>
                {version.auto_update !== undefined && (
                  <label className="mt-4 flex items-start gap-3 cursor-pointer">
                    <input type="checkbox" checked={!!version.auto_update} onChange={toggleAutoUpdate} data-testid="auto-update" className="mt-1 h-4 w-4 accent-[#0F766E]" />
                    <span className="text-sm text-[#1A2E2C]">
                      Update by itself
                      <span className="block text-xs text-[#5B6F6B]">As soon as a new version is out, Stockbook updates itself (safety backup first). Open phones and computers switch over at a quiet moment — no button to press.</span>
                    </span>
                  </label>
                )}
              </>
            ) : (
              <p className="text-xs text-[#5B6F6B] mt-2">{version.reason}</p>
            )}
          </SettingsSection>
        )}

        <SettingsGroup title="Data & backup" />
        {owner && <StorageCard />}
        <PhotosCard />

        {/* Backups */}
        {backupInfo && (
          <SettingsSection id="backup-settings" keywords="backup restore download copy data export" title="Backups" icon={HardDrive}
            desc={<>A backup is made every time Stockbook starts and every day at 9 PM — on this computer, plus an extra copy on another drive.</>}>
            <div className="mt-4 grid gap-2 text-sm">
              <div>
                <span className="text-[#5B6F6B]">Last backup: </span>
                {backupInfo.time
                  ? <b data-testid="backup-last">{new Date(backupInfo.time).toLocaleString()}</b>
                  : <span className="text-[#B04A3A]">none yet</span>}
              </div>
              <div data-testid="backup-extra">
                <span className="text-[#5B6F6B]">Extra copy on another drive: </span>
                {!backupInfo.extra_dir_setting ? (
                  <span className="text-[#B04A3A]">not set up — on the shop computer double-click <b>Set-Backup-Drive.bat</b> in the Stockbook folder</span>
                ) : backupInfo.extra_ok === false ? (
                  <span className="text-[#B04A3A]">FAILED last time ({backupInfo.extra_error})</span>
                ) : backupInfo.extra_ok ? (
                  <span className="text-[#115E59]">✓ {backupInfo.extra_dir}</span>
                ) : (
                  <span>{backupInfo.extra_dir_setting} (used from the next backup)</span>
                )}
              </div>
            </div>
            <div className="mt-4 flex flex-wrap gap-3">
              <button data-testid="backup-now" onClick={backupNow} disabled={backingUp}
                className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                <HardDrive size={15} /> {backingUp ? "Backing up…" : "Backup now"}
              </button>
              <button data-testid="backup-download" onClick={downloadFullBackup}
                className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm">
                <Download size={15} /> Download full backup
              </button>
              <label className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm cursor-pointer text-[#B04A3A]">
                <Upload size={15} /> Restore from a backup file
                <input data-testid="backup-restore" type="file" accept=".zip,.db" className="hidden" onChange={restoreBackup} />
              </label>
            </div>
            <p className="text-xs text-[#5B6F6B] mt-2">
              Moving to a new server or computer: "Download full backup" on the old one, then "Restore from a backup file" on the new one.
            </p>
          </SettingsSection>
        )}

        {/* Nightly backup into Gmail */}
        <GmailBackupCard />

        {/* Health checks + email alerts */}
        {owner && <HealthAlertsCard />}

        {tally && <SettingsGroup title="Tally" />}

        {/* Tally Prime connection */}
        {tally && (
          <SettingsSection id="tally-settings" keywords="tally sync import export connection stock" title="Tally connection" icon={PlugZap}
            desc={<>Brings new items and purchase bills from Tally Prime, so new medicines and their suppliers appear here automatically.</>}>

            {agentMode ? (
              <>
                <div className={`mt-4 rounded-2xl border p-4 text-sm ${agentOnline ? "bg-[#E9F4F2] border-[#C2DDD7]" : "bg-[#FBEFEC] border-[#EBCFC7]"}`} data-testid="tally-agent-state">
                  <div className="font-medium text-[#1A2E2C] flex items-center gap-2">
                    <span className={`inline-block w-2.5 h-2.5 rounded-full ${agentOnline ? "bg-[#4A8A55]" : "bg-[#B04A3A]"}`} />
                    Shop computer (Tally): {agentOnline ? "connected" : "not connected right now"}
                  </div>
                  <div className="text-xs text-[#5B6F6B] mt-1">
                    Last checked in {timeAgo(tally.tally_agent_seen)}.
                    {!agentOnline && " Is that computer on, with Tally open? It checks in every 2 minutes."}
                  </div>
                  {tallyCheck && (
                    <div data-testid="tally-check" className={`text-xs mt-1 ${tallyCheck.open ? "text-[#115E59]" : "text-[#B04A3A]"}`}>
                      {tallyCheck.text || (tallyCheck.open ? "Tally is open" : "Tally is not open")} (checked {timeAgo(tallyCheck.at)})
                    </div>
                  )}
                </div>
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button data-testid="tally-connect" onClick={connectTally} disabled={agentBusy || agentConnecting}
                    className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm disabled:opacity-50">
                    <PlugZap size={15} className={agentConnecting ? "animate-pulse" : ""} /> {agentConnecting ? "Connecting…" : "Connect to Tally"}
                  </button>
                  {agentConnecting && (
                    <button data-testid="tally-connect-cancel" onClick={cancelConnect}
                      className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#EBCFC7] bg-[#FBEFEC] text-[#B04A3A] text-sm hover:bg-[#F7E3DE]">
                      <Square size={13} fill="currentColor" /> Stop connecting
                    </button>
                  )}
                  <button data-testid="tally-sync" onClick={() => requestSync("new")} disabled={agentBusy}
                    className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                    <RefreshCw size={15} className={agentBusy ? "animate-spin" : ""} /> {agentBusy ? "Syncing…" : "Sync now"}
                  </button>
                  <button data-testid="tally-sync-all" onClick={() => requestSync("all")} disabled={agentBusy}
                    className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#D9E6E3] text-sm disabled:opacity-50">
                    <Download size={15} /> Read all old bills
                  </button>
                  {agentBusy && (
                    <button data-testid="tally-stop" onClick={stopSync}
                      className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 border border-[#EBCFC7] bg-[#FBEFEC] text-[#B04A3A] text-sm hover:bg-[#F7E3DE]">
                      <Square size={13} fill="currentColor" /> Stop sync
                    </button>
                  )}
                </div>
                <label className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-[#D9E6E3] px-4 py-3 cursor-pointer" data-testid="tally-auto-row">
                  <span className="text-sm text-[#1A2E2C]">
                    <b>Automatic sync</b>
                    <span className="block text-xs text-[#5B6F6B]">
                      {tally.tally_agent_auto !== false
                        ? "On: new items and bills come by themselves every 30 minutes."
                        : "Off: Tally is read only when you press Sync now or Read all old bills."}
                    </span>
                  </span>
                  <button type="button" role="switch" aria-checked={tally.tally_agent_auto !== false} data-testid="tally-auto"
                    onClick={toggleAuto}
                    className={`relative shrink-0 w-12 h-7 rounded-full transition-colors ${tally.tally_agent_auto !== false ? "bg-[#0F766E]" : "bg-[#B7CBC7]"}`}>
                    <span className={`absolute top-1 left-1 w-5 h-5 rounded-full bg-white shadow transition-transform ${tally.tally_agent_auto !== false ? "translate-x-5" : ""}`} />
                  </button>
                </label>
                <div className="mt-3 text-sm" aria-live="polite">
                  {tally.tally_agent_running ? (
                    <span data-testid="tally-progress" className="text-[#0F766E]">{tally.tally_agent_progress || "Syncing on the shop computer…"}</span>
                  ) : agentConnecting ? (
                    <span data-testid="tally-connecting" className="text-[#0F766E]">Asking the shop computer whether Tally is open (within about 2 minutes). Nothing is synced.</span>
                  ) : tally.tally_agent_request ? (
                    <span data-testid="tally-waiting" className="text-[#0F766E]">Waiting for the shop computer to start (within about 2 minutes)…</span>
                  ) : tally.tally_last_run ? (
                    <span data-testid="tally-status" className={tally.tally_last_ok === "1" ? "text-[#115E59]" : "text-[#B04A3A]"}>
                      Last sync {new Date(tally.tally_last_run).toLocaleString()}: {tally.tally_last_status}
                    </span>
                  ) : null}
                </div>
                <p className="text-xs text-[#5B6F6B] mt-3">
                  <b>Connect to Tally</b> only checks that Tally is open and which companies, without syncing.<br />
                  <b>Sync now</b> brings new items and bills{tally.tally_agent_auto !== false ? ". It also runs by itself every 30 minutes" : ""}.<br />
                  <b>Read all old bills</b> gives suppliers to more medicines: first open every company in Tally on the shop
                  computer (older years too, with F3), then press it. It reads gently so this website stays quick, and can run
                  all night; if something goes wrong it goes on by itself. Bills already here are skipped.
                </p>
              </>
            ) : (
              <div className="mt-4 rounded-2xl bg-[#F5FAF9] border border-[#D9E6E3] p-4 text-sm text-[#3E4F4C]" data-testid="tally-agent-setup">
                <div className="font-medium text-[#1A2E2C] mb-1">Connect the shop computer (where Tally is)</div>
                <ol className="list-decimal pl-5 space-y-0.5">
                  <li>Copy the <b>Tally-Export</b> folder to that computer, e.g. C:\Stockbook-Tally</li>
                  <li>In Tally: <b>F1</b> → Settings → Connectivity → TallyPrime acts as <b>Both</b>, port <b>9000</b></li>
                  <li>Double-click <b>Setup-Auto-Upload.bat</b> and enter this server's address and the Tally upload key (below)</li>
                </ol>
                <div className="text-xs text-[#5B6F6B] mt-2">Then Sync now works here from any phone or computer.</div>
              </div>
            )}

            <details className="mt-5" open={!agentMode}>
              <summary className="cursor-pointer text-sm text-[#5B6F6B]">Tally on this same computer as Stockbook (advanced)</summary>
            <div className="mt-4 rounded-2xl bg-[#F5FAF9] border border-[#D9E6E3] p-4 text-sm text-[#3E4F4C]">
              <div className="font-medium text-[#1A2E2C] mb-1">One-time setup in Tally Prime</div>
              <ol className="list-decimal pl-5 space-y-0.5">
                <li>Press <b>F1</b> (Help) → <b>Settings</b> → <b>Connectivity</b></li>
                <li><b>Client/Server configuration</b> → <b>TallyPrime acts as: Both</b>, <b>Port: 9000</b> → save (Ctrl+A)</li>
                <li>Restart Tally and keep your company open while syncing</li>
              </ol>
            </div>
            <div className="mt-4 grid md:grid-cols-2 gap-3 text-sm">
              <label>
                <span className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1">Tally address</span>
                <input data-testid="tally-url" value={tally.tally_url} onChange={(e) => setTally({ ...tally, tally_url: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-[#D9E6E3]" />
                <span className="block text-xs text-[#5B6F6B] mt-1">
                  Use this only when Tally runs on the same computer as Stockbook: http://localhost:9000.
                  Stockbook on your own server and Tally at home? On the Tally computer run
                  <b>Tally-Export\Setup-Auto-Upload.bat</b> — it sends new items and bills here every 30 minutes.
                  Without internet: pen drive with <b>Tally-Export\Export-From-Tally.bat</b>, then
                  <b>Medicine Database → Import from Tally</b>.
                </span>
              </label>
              <label>
                <span className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1">Company name(s) in Tally (optional)</span>
                <textarea data-testid="tally-company" rows={2} value={tally.tally_company} onChange={(e) => setTally({ ...tally, tally_company: e.target.value })}
                  placeholder="Leave empty to use the open company" className="w-full px-3 py-2 rounded-lg border border-[#D9E6E3]" />
                <span className="block text-xs text-[#5B6F6B] mt-1">
                  If each financial year is a separate company in Tally, write each name on its own line (exactly as in Tally) and keep them open in Tally while syncing.
                </span>
              </label>
              <label>
                <span className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1">Sync automatically</span>
                <select data-testid="tally-auto" value={String(tally.tally_auto_minutes)} onChange={(e) => setTally({ ...tally, tally_auto_minutes: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-[#D9E6E3] bg-white">
                  <option value="0">Off (only when I press Sync now)</option>
                  <option value="15">Every 15 minutes</option>
                  <option value="30">Every 30 minutes</option>
                  <option value="60">Every hour</option>
                  <option value="240">Every 4 hours</option>
                </select>
              </label>
              <label>
                <span className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1">Read old bills from the last</span>
                <select data-testid="tally-history" value={String(tally.tally_history_days)} onChange={(e) => setTally({ ...tally, tally_history_days: e.target.value })}
                  className="w-full px-3 py-2 rounded-lg border border-[#D9E6E3] bg-white">
                  <option value="90">3 months</option>
                  <option value="180">6 months</option>
                  <option value="365">1 year</option>
                  <option value="730">2 years</option>
                  <option value="1825">5 years</option>
                  <option value="3660">10 years (all old data)</option>
                </select>
                <span className="block text-xs text-[#5B6F6B] mt-1">
                  Read once, then only new bills. Many years can take several minutes. If Tally closes midway, the next sync continues from there.
                </span>
              </label>
            </div>
            <div className="mt-4 flex flex-wrap items-center gap-3">
              <button data-testid="tally-save" onClick={async () => { try { await saveTally(); toast.success("Tally settings saved"); } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); } }}
                className="pill-btn px-5 py-2.5 border border-[#D9E6E3] text-sm">Save</button>
              <button data-testid="tally-sync-direct" onClick={syncTally} disabled={syncing}
                className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50">
                <RefreshCw size={15} className={syncing ? "animate-spin" : ""} /> {syncing ? "Syncing…" : "Sync now"}
              </button>
              {syncing && tally.tally_progress && (
                <span data-testid="tally-progress" className="text-sm text-[#0F766E]">{tally.tally_progress}</span>
              )}
              {!syncing && tally.tally_last_run && (
                <span data-testid="tally-status" className={`text-sm ${tally.tally_last_ok === "1" ? "text-[#115E59]" : "text-[#B04A3A]"}`}>
                  Last sync {new Date(tally.tally_last_run).toLocaleString()}: {tally.tally_last_status}
                </span>
              )}
            </div>
            </details>
          </SettingsSection>
        )}
        {tally && <TallySendCard />}
        </SettingsSearch.Provider>
      </div>
    </AppShell>
  );
}

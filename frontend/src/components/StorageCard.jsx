import React, { useCallback, useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Database, Sparkles, RefreshCw, ChevronDown } from "lucide-react";
import SettingsSection from "./SettingsSection";
import PhotosManager from "./PhotosManager";

export const size = (n) => {
  if (!n) return "0 MB";
  if (n >= 2 ** 30) return `${(n / 2 ** 30).toFixed(1)} GB`;
  if (n >= 2 ** 20) return `${(n / 2 ** 20).toFixed(n >= 100 * 2 ** 20 ? 0 : 1)} MB`;
  return `${Math.max(1, Math.round(n / 1024))} KB`;
};

// Settings card: how full the server's disk is, what uses it, and a clean-up button
// (the clean-up also runs by itself once a week)
export default function StorageCard() {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState(false);
  const [showPhotos, setShowPhotos] = useState(false);
  const load = useCallback(() => api.get("/system/storage").then((r) => setSt(r.data)).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  if (!st) return null;
  const { disk } = st;
  const usedPct = disk.total ? Math.round(((disk.total - disk.free) / disk.total) * 100) : 0; // what is not free to use
  const low = disk.total && disk.free / disk.total < 0.15;

  const cleanNow = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/system/cleanup");
      setSt(data);
      toast.success(data.freed > 2 ** 20 ? `Done — ${size(data.freed)} freed` : "Done — the disk was already clean");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  return (
    <SettingsSection id="storage-card" title="Storage & disk" icon={Database}
      keywords="disk space storage full free clean cleanup size memory"
      desc={disk.total ? <>{size(disk.free)} free of {size(disk.total)}{low && <b className="text-[#B04A3A]"> — getting full</b>}</> : "What uses the server's disk"}>
      {disk.total > 0 && (
        <div className="mt-3">
          <div className="h-3 rounded-full bg-[#F2EFEB] overflow-hidden" data-testid="disk-bar">
            <div className="h-full rounded-full" style={{ width: `${usedPct}%`, backgroundColor: low ? "#B04A3A" : "#4A5D4E" }} />
          </div>
          <div className="mt-1 text-xs text-[#6B726C]">{usedPct}% used · {size(disk.free)} free</div>
        </div>
      )}
      <ul className="mt-3 divide-y divide-[#E5E1DB] text-sm" data-testid="storage-parts">
        {st.parts.map((p) => (
          <li key={p.key} className="py-2">
            <div className="flex items-center justify-between gap-3">
              <span className="text-[#2C312E]">{p.label}</span>
              <span className="flex items-center gap-2">
                {p.key === "photos" && (
                  <button type="button" onClick={() => setShowPhotos((v) => !v)} data-testid="storage-photos-manage" aria-expanded={showPhotos}
                    className="pill-btn inline-flex items-center gap-1 px-3 py-1 text-xs border border-[#E5E1DB] bg-white">
                    {showPhotos ? "Close" : "See & delete"} <ChevronDown size={13} className={showPhotos ? "rotate-180" : ""} />
                  </button>
                )}
                <b className="tabular-nums text-[#2C312E]">{size(p.bytes)}</b>
              </span>
            </div>
            {p.key === "photos" && showPhotos && <PhotosManager onChanged={load} />}
          </li>
        ))}
      </ul>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" onClick={cleanNow} disabled={busy} data-testid="storage-clean"
          className="pill-btn inline-flex items-center gap-2 px-5 py-2.5 bg-[#4A5D4E] text-white text-sm disabled:opacity-50">
          <Sparkles size={15} /> {busy ? "Cleaning…" : "Clean up now"}
        </button>
        <button type="button" onClick={load} className="pill-btn inline-flex items-center gap-1.5 px-4 py-2.5 border border-[#E5E1DB] text-sm">
          <RefreshCw size={14} /> Refresh
        </button>
      </div>
      <p className="mt-2 text-xs text-[#6B726C]">
        Removes only what isn't needed: old update files, download leftovers and unused space in the data file. Your data, photos and
        backups stay. It also runs by itself once a week{st.last_clean ? ` (last: ${st.last_clean})` : ""}.
        Backups kept: every one of the last 14, then one a week for 2 months, then one a month for a year.
        To delete photos yourself, press “See &amp; delete” next to Photos.
      </p>
    </SettingsSection>
  );
}

/** For the Android app card: the copy of the phone app on this server. */
export function PhoneAppOnServer() {
  const [st, setSt] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { api.get("/system/storage").then((r) => setSt(r.data.phone_app || {})).catch(() => {}); }, []);
  if (!st) return null;
  const refresh = async () => {
    setBusy(true);
    try {
      const { data } = await api.post("/system/phone-app/refresh");
      setSt(data.phone_app || {});
      toast.success(data.changed ? "The newest phone app is now on the server" : data.built === false ? "No phone app has been built yet" : "Already the newest phone app");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };
  return (
    <div className="mt-3 flex flex-wrap items-center gap-3 rounded-xl bg-[#F9F8F6] border border-[#E5E1DB] p-3 text-sm" data-testid="phone-app-on-server">
      <span className="text-[#2C312E]">
        {st.versionName ? <>On this server: app version <b>{st.versionName}</b> ({size(st.size)})</> : <>The phone app isn't on this server yet.</>}
        {st.problem && <span className="block text-xs text-[#B04A3A] mt-0.5">{st.problem}</span>}
      </span>
      <button type="button" onClick={refresh} disabled={busy} data-testid="phone-app-refresh"
        className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 border border-[#E5E1DB] bg-white text-xs disabled:opacity-50">
        <RefreshCw size={13} className={busy ? "animate-spin" : ""} /> Get the newest
      </button>
    </div>
  );
}

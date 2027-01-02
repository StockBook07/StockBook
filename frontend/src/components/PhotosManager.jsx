import React, { useCallback, useEffect, useMemo, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { askConfirm } from "./ConfirmDialog";
import { toast } from "sonner";
import { Trash2, ImageOff } from "lucide-react";
import MedName from "./MedName";

const kb = (n) => (n >= 2 ** 20 ? `${(n / 2 ** 20).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const day = (iso) => (iso ? new Date(iso).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "");
const WHERE = { list: "On the lists", trash: "Item deleted (in trash)", none: "Not attached to any item" };

// A small picture, fetched with the login (photos never get a public link)
function Thumb({ file }) {
  const [url, setUrl] = useState(null);
  useEffect(() => {
    let u = null; let off = false;
    api.get(`/system/photos/${encodeURIComponent(file)}`, { responseType: "blob" })
      .then((r) => { if (!off) { u = URL.createObjectURL(r.data); setUrl(u); } }).catch(() => {});
    return () => { off = true; if (u) URL.revokeObjectURL(u); };
  }, [file]);
  return url ? <img src={url} alt="" className="w-14 h-14 rounded-lg object-cover bg-[#EAF3F1] shrink-0" />
    : <div className="w-14 h-14 rounded-lg bg-[#EAF3F1] shrink-0 flex items-center justify-center text-[#8BA09B]"><ImageOff size={16} /></div>;
}

/** Settings > Storage: every medicine photo on the server, to delete the ones not needed. */
export default function PhotosManager({ onChanged }) {
  const [photos, setPhotos] = useState(null);
  const [ticked, setTicked] = useState(new Set());
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get("/system/photos").then((r) => setPhotos(r.data)).catch(() => setPhotos([])), []);
  useEffect(() => { load(); }, [load]);
  const total = useMemo(() => (photos || []).reduce((a, p) => a + p.size, 0), [photos]);

  const del = async (files) => {
    const n = files.length;
    if (!(await askConfirm(`Delete ${n === 1 ? "this photo" : `these ${n} photos`}? The items stay on the lists, only the photo goes. This can't be undone.`,
      { title: n === 1 ? "Delete photo?" : "Delete photos?", yes: "Delete" }))) return;
    setBusy(true);
    try {
      const { data } = await api.post("/system/photos/delete", { files });
      toast.success(`${data.deleted} photo${data.deleted === 1 ? "" : "s"} deleted${data.freed ? ` — ${kb(data.freed)} freed` : ""}`);
      setTicked(new Set());
      await load();
      onChanged?.();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  if (!photos) return <p className="mt-2 text-sm text-[#5B6F6B]">Loading photos…</p>;
  if (!photos.length) return <p className="mt-2 text-sm text-[#5B6F6B]" data-testid="photos-empty">No photos on the server.</p>;
  const allTicked = ticked.size === photos.length;
  const unused = photos.filter((p) => p.where !== "list").map((p) => p.file);

  return (
    <div className="mt-2 rounded-xl border border-[#D9E6E3] bg-[#F5FAF9]" data-testid="photos-manager">
      <div className="flex flex-wrap items-center gap-2 px-3 py-2 border-b border-[#D9E6E3] text-sm">
        <label className="inline-flex items-center gap-2 cursor-pointer">
          <input type="checkbox" checked={allTicked} onChange={() => setTicked(allTicked ? new Set() : new Set(photos.map((p) => p.file)))}
            className="w-[18px] h-[18px] accent-[#0F766E]" data-testid="photos-tick-all" />
          {photos.length} photo{photos.length === 1 ? "" : "s"} · {kb(total)}
        </label>
        <div className="flex-1" />
        {unused.length > 0 && (
          <button type="button" disabled={busy} onClick={() => del(unused)} data-testid="photos-delete-unused"
            className="pill-btn px-3 py-1.5 text-xs border border-[#D9E6E3] bg-white disabled:opacity-50">
            Delete unused ({unused.length})
          </button>
        )}
        {ticked.size > 0 && (
          <button type="button" disabled={busy} onClick={() => del(Array.from(ticked))} data-testid="photos-delete-ticked"
            className="pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-xs bg-[#B04A3A] text-white disabled:opacity-50">
            <Trash2 size={13} /> Delete ticked ({ticked.size})
          </button>
        )}
      </div>
      <ul className="divide-y divide-[#D9E6E3] max-h-[28rem] overflow-y-auto">
        {photos.map((p) => (
          <li key={p.file} className="flex items-center gap-3 px-3 py-2" data-testid={`photo-row-${p.file}`}>
            <input type="checkbox" checked={ticked.has(p.file)} aria-label="Tick"
              onChange={() => setTicked((s) => { const n = new Set(s); if (n.has(p.file)) n.delete(p.file); else n.add(p.file); return n; })}
              className="w-[18px] h-[18px] shrink-0 accent-[#0F766E]" />
            <Thumb file={p.file} />
            <div className="min-w-0 flex-1 text-sm">
              <div className="font-medium text-[#1A2E2C] [overflow-wrap:anywhere]">{p.medicine_name ? <MedName name={p.medicine_name} /> : "Photo"}</div>
              <div className="text-xs text-[#5B6F6B]">
                {day(p.noted_at || p.at)}{p.added_by_name ? ` · by ${p.added_by_name}` : ""} · {kb(p.size)}
              </div>
              <div className={`text-xs ${p.where === "list" ? "text-[#0F766E]" : "text-[#9A6B1F]"}`}>{WHERE[p.where]}</div>
            </div>
            <button type="button" disabled={busy} onClick={() => del([p.file])} title="Delete photo" aria-label="Delete photo"
              data-testid={`photo-delete-${p.file}`} className="p-2 rounded-full text-[#B04A3A] hover:bg-white disabled:opacity-50 shrink-0">
              <Trash2 size={17} />
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}

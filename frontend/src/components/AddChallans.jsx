import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Camera, Image as ImageIcon, ReceiptText, X } from "lucide-react";
import { toast } from "sonner";
import { addChallans } from "../lib/challan/pending";
import { askNotificationPermission } from "../lib/device";

const MAX = 30;
const sameFile = (a, b) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

/** "Add from challan": any number of photos, then Read. They are read behind, and wait in Pending challans. */
export default function AddChallans({ onClose }) {
  const navigate = useNavigate();
  const [photos, setPhotos] = useState([]); // { file, url }
  const [busy, setBusy] = useState(false);
  const urls = useRef([]);
  useEffect(() => () => urls.current.forEach((u) => URL.revokeObjectURL(u)), []);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape" && !photos.length) { e.preventDefault(); onClose(); } };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, photos.length]);

  const pick = (e) => {
    const files = [...(e.target.files || [])].filter((f) => !f.type || f.type.startsWith("image/"));
    e.target.value = "";
    const fresh = files.filter((f, i) => !photos.some((p) => sameFile(p.file, f)) && files.findIndex((o) => sameFile(o, f)) === i);
    if (photos.length + fresh.length > MAX) toast.message(`Up to ${MAX} photos at a time. Add the others after these.`);
    const add = fresh.slice(0, MAX - photos.length).map((file) => ({ file, url: URL.createObjectURL(file) }));
    urls.current.push(...add.map((p) => p.url));
    setPhotos([...photos, ...add]);
  };
  const close = () => { if (!photos.length || window.confirm("Close without reading? These photos will not be kept.")) onClose(); };
  const read = async () => {
    setBusy(true);
    askNotificationPermission().catch(() => {});
    const kept = await addChallans(photos.map((p) => p.file));
    if (kept < photos.length) {
      toast.error(kept ? `This phone is full: only ${kept} of ${photos.length} photos could be kept.` : "The photos couldn't be kept on this phone. Free some space and try again.");
      setPhotos(photos.slice(kept)); setBusy(false);
      return;
    }
    toast.success("Reading has started. You can keep working.", { action: { label: "View", onClick: () => navigate("/admin/challans") } });
    onClose();
  };
  const n = photos.length;
  const choose = (testid, Icon, text, extra, look) => (
    <label className={`pill-btn inline-flex items-center justify-center gap-2 px-4 py-3 text-sm cursor-pointer ${look}`}>
      <Icon size={16} /> {text}
      <input type="file" accept="image/*" className="sr-only" onChange={pick} disabled={busy} data-testid={testid} {...extra} />
    </label>
  );
  const main = "bg-[#0F766E] text-white hover:bg-[#115E59]", line = "border border-[#0F766E] bg-white text-[#0F766E] hover:bg-[#EAF3F1]";

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm sm:px-4" data-testid="challan-add">
      <div role="dialog" aria-modal="true" aria-labelledby="challan-add-title" className="anim-rise w-full sm:max-w-xl max-h-[94vh] flex flex-col bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] shadow-xl">
        <div className="flex items-center gap-2 px-4 sm:px-6 pt-4 pb-3 border-b border-[#EAF3F1]">
          <ReceiptText size={20} className="text-[#0F766E]" />
          <h2 id="challan-add-title" className="font-serif text-xl sm:text-2xl text-[#1A2E2C] flex-1">Add from challan</h2>
          <button type="button" onClick={close} disabled={busy} aria-label="Close" className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={18} /></button>
        </div>
        <div className="p-4 sm:p-6 overflow-y-auto">
          <p className="text-sm text-[#5B6F6B]">Add every printed challan or bill that came. Each photo is one challan.</p>
          {n > 0 && (
            <ul className="mt-4 grid grid-cols-3 sm:grid-cols-4 gap-3" data-testid="challan-photos">
              {photos.map((p, i) => (
                <li key={p.url} className="relative">
                  <img src={p.url} alt={`Challan ${i + 1}`} className="w-full h-28 object-cover rounded-xl border border-[#D9E6E3] bg-[#F5FAF9]" />
                  <button type="button" disabled={busy} onClick={() => setPhotos(photos.filter((x) => x !== p))} aria-label={`Remove photo ${i + 1}`} className="absolute -top-2 -right-2 p-2 rounded-full bg-[#1A2E2C] text-white"><X size={14} /></button>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-4 grid grid-cols-2 gap-2">
            {choose("challan-camera", Camera, n ? "Take another" : "Take photo", { capture: "environment" }, n ? line : main)}
            {choose("challan-gallery", ImageIcon, "Gallery", { multiple: true }, line)}
          </div>
          {n > 0 ? (
            <button type="button" onClick={read} disabled={busy} data-testid="challan-read" className={`mt-3 w-full pill-btn px-5 py-3.5 font-semibold disabled:opacity-50 ${main}`}>{busy ? "Keeping the photos…" : `Read ${n} challan${n === 1 ? "" : "s"}`}</button>
          ) : (
            <ul className="mt-4 text-sm text-[#5B6F6B] list-disc pl-5 space-y-1">
              <li>Lay the paper flat, in good light, with the whole paper in the photo.</li>
              <li>Handwritten challans can't be read. You can type those medicines beside the photo.</li>
              <li>The photos are read on this phone and stay on it. They are not sent anywhere.</li>
            </ul>
          )}
          <p className="mt-3 text-xs text-center text-[#5B6F6B]">Keep working while they are read. Nothing is saved until you check the lists.</p>
        </div>
      </div>
    </div>
  );
}

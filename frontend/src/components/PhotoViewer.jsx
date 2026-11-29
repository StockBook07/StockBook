import React, { useEffect, useState } from "react";
import { X } from "lucide-react";
import { api } from "../lib/api";

// Full-screen view of a medicine photo attached to an entry.
// The photo is fetched with the login token, so it never needs a public link.
export default function PhotoViewer({ log, onClose }) {
  const [url, setUrl] = useState(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let objectUrl = null;
    let cancelled = false;
    api.get(`/logs/${log.id}/photo`, { responseType: "blob" })
      .then((res) => {
        if (cancelled) return;
        objectUrl = URL.createObjectURL(res.data);
        setUrl(objectUrl);
      })
      .catch(() => !cancelled && setError(true));
    return () => { cancelled = true; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [log.id]);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4" onClick={onClose} data-testid="photo-viewer">
      <div className="relative max-w-3xl w-full" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between text-white mb-3">
          <div>
            <div className="font-medium">{log.medicine_name}</div>
            <div className="text-xs opacity-75">Photo by {log.added_by_name}</div>
          </div>
          <button onClick={onClose} className="p-2 rounded-full hover:bg-white/10" aria-label="Close"><X size={20} /></button>
        </div>
        {error ? (
          <div className="bg-white rounded-2xl p-10 text-center text-[#6B726C]">Couldn't load the photo.</div>
        ) : url ? (
          <img src={url} alt={log.medicine_name} className="w-full max-h-[80vh] object-contain rounded-2xl bg-black" data-testid="photo-viewer-img" />
        ) : (
          <div className="bg-white/10 rounded-2xl p-16 text-center text-white">Loading…</div>
        )}
      </div>
    </div>
  );
}

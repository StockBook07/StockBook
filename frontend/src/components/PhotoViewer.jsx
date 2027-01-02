import React, { useEffect, useState } from "react";
import { X, Trash2 } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { askConfirm } from "./ConfirmDialog";
import { toast } from "sonner";
import MedName from "./MedName";
import { medText } from "../lib/medIndex";

// Full-screen view of a medicine photo attached to an entry.
// The photo is fetched with the login token, so it never needs a public link.
// canDelete + onDeleted: shows a "Delete photo" button (the item stays, only the photo goes)
export default function PhotoViewer({ log, onClose, canDelete = false, onDeleted }) {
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

  const [deleting, setDeleting] = useState(false);
  const del = async () => {
    if (!(await askConfirm(`Delete the photo of ${medText(log.medicine_name, log.medicine_id)}? The item stays, only the photo goes.`, { title: "Delete photo?", yes: "Delete" }))) return;
    setDeleting(true);
    try {
      await api.delete(`/logs/${log.id}/photo`);
      toast.success("Photo deleted");
      onDeleted?.(log);
      onClose();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); setDeleting(false); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4" onClick={onClose} data-testid="photo-viewer">
      <div className="relative max-w-3xl w-full" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between text-white mb-3">
          <div>
            <div className="font-medium"><MedName name={log.medicine_name} id={log.medicine_id} /></div>
            <div className="text-xs opacity-75">Photo by {log.added_by_name}</div>
          </div>
          <div className="flex items-center gap-1">
            {canDelete && (
              <button onClick={del} disabled={deleting} data-testid="photo-viewer-delete"
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-full text-sm hover:bg-white/10 disabled:opacity-50">
                <Trash2 size={16} /> Delete photo
              </button>
            )}
            <button onClick={onClose} className="p-2 rounded-full hover:bg-white/10" aria-label="Close"><X size={20} /></button>
          </div>
        </div>
        {error ? (
          <div className="bg-white rounded-2xl p-10 text-center text-[#5B6F6B]">Couldn't load the photo.</div>
        ) : url ? (
          <img src={url} alt={log.medicine_name} className="w-full max-h-[80vh] object-contain rounded-2xl bg-black" data-testid="photo-viewer-img" />
        ) : (
          <div className="bg-white/10 rounded-2xl p-16 text-center text-white">Loading…</div>
        )}
      </div>
    </div>
  );
}

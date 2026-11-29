import React, { useEffect, useState, useCallback, useRef } from "react";
import AppShell from "../components/AppShell";
import MedicineAutocomplete from "../components/MedicineAutocomplete";
import PhotoViewer from "../components/PhotoViewer";
import { api, formatApiError } from "../lib/api";
import { CATEGORIES, categoryById } from "../lib/categories";
import { shrinkPhoto, uploadLogPhoto } from "../lib/photo";
import { toast } from "sonner";
import { Check, Trash2, PackageOpen, Camera, ImagePlus, X } from "lucide-react";

// One section of the employee screen: Ethical / Generic / Ayurvedic / Veterinary
function CategoryColumn({ cat, logs, onPick, onRemove, onViewPhoto }) {
  const [name, setName] = useState("");
  return (
    <section className="bg-white rounded-2xl border border-[#E5E1DB] flex flex-col min-h-[360px]" data-testid={`category-column-${cat.id}`}>
      <header className="px-4 py-3 rounded-t-2xl flex items-center justify-between" style={{ backgroundColor: cat.bg }}>
        <h2 className="font-serif text-2xl" style={{ color: cat.color }}>{cat.label}</h2>
        <span className="text-xs font-medium px-2 py-0.5 rounded-full bg-white/70" style={{ color: cat.color }}>{logs.length}</span>
      </header>
      <div className="p-3 space-y-2">
        <MedicineAutocomplete
          value={name}
          onChange={setName}
          onSelect={(m) => { onPick(cat.id, m, m.name); setName(""); }}
          testid={`employee-medicine-input-${cat.id}`}
          placeholder={`Add ${cat.label.toLowerCase()} medicine…`}
          compact
        />
        {name.trim() && (
          <button
            data-testid={`add-new-medicine-btn-${cat.id}`}
            onClick={() => { onPick(cat.id, null, name.trim()); setName(""); }}
            className="w-full pill-btn px-4 py-2 text-white text-sm"
            style={{ backgroundColor: cat.color }}
          >
            Not in the list? Add "{name.trim()}"
          </button>
        )}
      </div>
      <ul className="px-3 pb-3 space-y-2 flex-1" data-testid={`employee-logs-${cat.id}`}>
        {logs.length === 0 && (
          <li className="text-xs text-[#6B726C] text-center py-6 opacity-70">
            <PackageOpen size={18} className="mx-auto mb-1" /> Nothing noted yet
          </li>
        )}
        {logs.map((l) => (
          <li key={l.id} data-testid={`log-${l.id}`} className="flex items-center justify-between gap-2 border border-[#E5E1DB] rounded-xl px-3 py-2.5">
            <div className="min-w-0">
              <div className="font-medium text-[#2C312E] text-sm leading-snug break-words">{l.medicine_name}</div>
              <div className="text-xs text-[#6B726C] mt-0.5">Qty left: <span className="text-[#2C312E]">{l.quantity || "—"}</span></div>
            </div>
            <div className="flex items-center shrink-0">
              {l.photo && (
                <button
                  data-testid={`view-photo-${l.id}`}
                  onClick={() => onViewPhoto(l)}
                  className="p-2 rounded-full text-[#4A5D4E] hover:bg-[#F2EFEB]"
                  title="View photo"
                >
                  <Camera size={15} />
                </button>
              )}
              <button
                data-testid={`delete-log-${l.id}`}
                onClick={() => onRemove(l.id)}
                className="p-2 rounded-full text-[#6B726C] hover:text-[#B04A3A] hover:bg-[#F7E9E4]"
                title="Delete"
              >
                <Trash2 size={15} />
              </button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function EmployeeHome() {
  const [logs, setLogs] = useState([]);
  const [tab, setTab] = useState(CATEGORIES[0].id); // which section shows on phones
  // Quantity dialog: { category, medicine (from suggestions or null), name }
  const [entry, setEntry] = useState(null);
  const [quantity, setQuantity] = useState("");
  const [photo, setPhoto] = useState(null); // File
  const [photoPreview, setPhotoPreview] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [viewing, setViewing] = useState(null);
  const fileRef = useRef(null);

  const loadLogs = useCallback(async () => {
    try {
      const { data } = await api.get("/logs");
      setLogs(data);
    } catch (err) {
      console.error("Failed to load logs:", err);
      toast.error("Couldn't load today's notes");
    }
  }, []);

  useEffect(() => { loadLogs(); }, [loadLogs]);

  const setPhotoFile = (file) => {
    if (photoPreview) URL.revokeObjectURL(photoPreview);
    setPhoto(file || null);
    setPhotoPreview(file ? URL.createObjectURL(file) : null);
  };

  const openEntry = (category, medicine, name) => {
    setEntry({ category, medicine, name });
    setQuantity("");
    setPhotoFile(null);
  };

  const closeEntry = () => { setEntry(null); setPhotoFile(null); };

  const submit = async () => {
    setSubmitting(true);
    try {
      const { data } = await api.post("/logs", {
        medicine_id: entry.medicine?.id || null,
        medicine_name: entry.medicine?.name || entry.name,
        quantity: quantity.trim(),
        category: entry.category,
      });
      if (photo) {
        try {
          await uploadLogPhoto(data.id, await shrinkPhoto(photo));
        } catch (err) {
          toast.error("Saved, but the photo couldn't be uploaded: " + formatApiError(err.response?.data?.detail));
        }
      }
      toast.success("Noted down — thank you.");
      closeEntry();
      loadLogs();
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail) || "Failed to save");
    } finally { setSubmitting(false); }
  };

  const remove = async (id) => {
    try {
      await api.delete(`/logs/${id}`);
      loadLogs();
    } catch (err) {
      console.error("Delete log failed:", err);
      toast.error("Couldn't delete the note");
    }
  };

  const byCategory = (id) => logs.filter((l) => (l.category || "ethical") === id);
  const cat = entry && categoryById(entry.category);

  return (
    <AppShell>
      <div className="max-w-7xl mx-auto px-4 md:px-6 py-8 md:py-12">
        <div className="mb-6 md:mb-8">
          <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">Today · {new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })}</div>
          <h1 className="font-serif text-4xl md:text-5xl mt-2 text-[#2C312E] leading-none">Note a medicine that's running low</h1>
          <p className="mt-3 text-[#6B726C]">Type it in the right section, pick it from the list, then enter what's left on the shelf.</p>
        </div>

        {/* Phones: one section at a time */}
        <div className="md:hidden grid grid-cols-4 gap-1 mb-4 p-1 rounded-2xl bg-[#F2EFEB]" role="tablist">
          {CATEGORIES.map((c) => (
            <button
              key={c.id}
              role="tab"
              aria-selected={tab === c.id}
              data-testid={`category-tab-${c.id}`}
              onClick={() => setTab(c.id)}
              className="py-2 rounded-xl text-[13px] font-medium"
              style={tab === c.id ? { backgroundColor: c.color, color: "white" } : { color: c.color }}
            >
              {c.label}
              <span className="block text-[10px] opacity-80">{byCategory(c.id).length}</span>
            </button>
          ))}
        </div>

        <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-4">
          {CATEGORIES.map((c) => (
            <div key={c.id} className={tab === c.id ? "" : "hidden md:block"}>
              <CategoryColumn cat={c} logs={byCategory(c.id)} onPick={openEntry} onRemove={remove} onViewPhoto={setViewing} />
            </div>
          ))}
        </div>
      </div>

      {/* Quantity (+ optional photo) dialog */}
      {entry && (
        <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#2C312E]/40 backdrop-blur-sm px-0 sm:px-4" data-testid="quantity-dialog">
          <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#E5E1DB] max-w-md w-full p-6 sm:p-8 shadow-[0_30px_60px_rgba(0,0,0,0.15)] max-h-[95vh] overflow-y-auto">
            <span className="inline-block px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wider" style={{ color: cat.color, backgroundColor: cat.bg }}>
              {cat.label}
            </span>
            <h3 className="font-serif text-3xl mt-2 text-[#2C312E]">{entry.medicine?.name || entry.name}</h3>
            {entry.medicine?.company && <div className="text-sm text-[#6B726C] mt-1">{entry.medicine.company}</div>}
            {!entry.medicine && (
              <div className="text-xs text-[#B04A3A] mt-1">New medicine — a photo helps the admin identify it.</div>
            )}

            <label className="block mt-5 text-xs uppercase tracking-wider text-[#6B726C]">Quantity left</label>
            <input
              data-testid="quantity-input"
              autoFocus
              value={quantity}
              onChange={(e) => setQuantity(e.target.value)}
              placeholder="e.g. 3 strips, 1 bottle, none"
              className="mt-2 w-full px-4 py-3 rounded-xl bg-white border border-[#E5E1DB] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/40 focus:border-[#4A5D4E]"
            />

            <label className="block mt-5 text-xs uppercase tracking-wider text-[#6B726C]">Photo (optional)</label>
            <input
              ref={fileRef}
              data-testid="photo-input"
              type="file"
              accept="image/*"
              capture="environment"
              className="hidden"
              onChange={(e) => setPhotoFile(e.target.files?.[0])}
            />
            {photoPreview ? (
              <div className="mt-2 relative">
                <img src={photoPreview} alt="" className="w-full max-h-56 object-contain rounded-xl border border-[#E5E1DB] bg-[#F9F8F6]" data-testid="photo-preview" />
                <button
                  onClick={() => { setPhotoFile(null); if (fileRef.current) fileRef.current.value = ""; }}
                  className="absolute top-2 right-2 p-1.5 rounded-full bg-white/90 border border-[#E5E1DB]"
                  title="Remove photo"
                >
                  <X size={14} />
                </button>
              </div>
            ) : (
              <button
                data-testid="add-photo-btn"
                onClick={() => fileRef.current?.click()}
                className="mt-2 w-full inline-flex items-center justify-center gap-2 px-4 py-3 rounded-xl border border-dashed border-[#C9C3BA] text-[#4A5D4E] hover:bg-[#F9F8F6]"
              >
                <ImagePlus size={18} /> Take or attach a photo
              </button>
            )}

            <div className="mt-6 flex items-center justify-end gap-3">
              <button
                data-testid="cancel-quantity-btn"
                onClick={closeEntry}
                className="pill-btn px-5 py-2.5 border border-[#E5E1DB] text-[#2C312E] hover:bg-[#F2EFEB]"
              >
                Cancel
              </button>
              <button
                data-testid="submit-quantity-btn"
                onClick={submit}
                disabled={submitting}
                className="pill-btn inline-flex items-center gap-2 px-6 py-2.5 bg-[#4A5D4E] text-white hover:bg-[#3D4D40] disabled:opacity-50"
              >
                <Check size={16} /> {submitting ? "Saving…" : "Save"}
              </button>
            </div>
          </div>
        </div>
      )}

      {viewing && <PhotoViewer log={viewing} onClose={() => setViewing(null)} />}
    </AppShell>
  );
}

import React, { useEffect, useMemo, useRef, useState } from "react";
import { ClipboardPaste, X, Check, AlertTriangle, Trash2, ListPlus, Camera } from "lucide-react";
import { toast } from "sonner";
import { api, formatApiError } from "../lib/api";
import { noteMany, keptText } from "../lib/offlineQueue";
import { CATEGORIES } from "../lib/categories";
import { parsePastedList, splitItems } from "../lib/pasteList";
import { searchKey } from "../lib/search";
import { medText, partsOf, refreshMedicines, searchMedicines } from "../lib/medIndex";
import { suggestHere, withNear } from "../lib/suggest";
import { rememberHeard } from "../lib/heard";
import { shrinkPhoto } from "../lib/photo";
import { splitName } from "../lib/medForm";
import NameForm from "./NameForm";
import { MedParts } from "./MedName";

// Is "Notebook photo to list" turned on (the admin saved a Gemini key in Settings)? Asked once per page load.
let notebookReady = null;
function useNotebookReady() {
  const [ready, setReady] = useState(notebookReady);
  useEffect(() => {
    if (notebookReady !== null) return;
    api.get("/notebook/status").then((r) => { notebookReady = !!r.data?.ready; setReady(notebookReady); }).catch(() => {});
  }, []);
  return ready;
}

/** Photos of the notebook -> the list as text lines (read by Google Gemini on the server). */
async function readNotebookPhotos(fileList) {
  const files = Array.from(fileList || []).slice(0, 10);
  if (!files.length) return "";
  const busy = toast.loading(files.length === 1 ? "Reading the photo…" : `Reading ${files.length} photos…`);
  try {
    const fd = new FormData();
    for (const f of files) fd.append("files", await shrinkPhoto(f, 2000, 0.85), "page.jpg");
    const { data } = await api.post("/notebook/read", fd, { headers: { "Content-Type": "multipart/form-data" }, timeout: 180000 });
    if (!data.items) { toast.error("No items found in the photo. Try a clearer photo, in good light."); return ""; }
    return data.text;
  } catch (err) {
    toast.error(formatApiError(err.response?.data?.detail) || "Couldn't read the photo");
    return "";
  } finally { toast.dismiss(busy); }
}

/** Camera button: pick or take notebook photos; the list they make opens for checking. */
function NotebookPhotoButton({ onText, className = "", testid = "notebook-photo-btn" }) {
  const ready = useNotebookReady();
  if (!ready) return null;
  return (
    <label data-testid={testid} title="Photo of the notebook page → list"
      className={`pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] bg-white text-xs sm:text-sm text-[#0F766E] hover:bg-[#EAF3F1] cursor-pointer ${className}`}>
      <Camera size={15} /> Notebook photo
      <input type="file" accept="image/*" multiple className="hidden"
        onChange={async (e) => { const t = await readNotebookPhotos(e.target.files); e.target.value = ""; if (t) onText(t); }} />
    </label>
  );
}

/** "Paste list" button + dialog: many items at once (e.g. from notebook photos turned into a list). */
export function PasteListButton({ onAdded, needSection = false, className = "" }) {
  const [open, setOpen] = useState(false);
  const [fromPhoto, setFromPhoto] = useState("");
  const close = () => { setOpen(false); setFromPhoto(""); };
  return (
    <>
      <NotebookPhotoButton className={className} onText={(t) => { setFromPhoto(t); setOpen(true); }} />
      <button type="button" onClick={() => setOpen(true)} data-testid="paste-list-btn"
        className={`pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] bg-white text-xs sm:text-sm text-[#0F766E] hover:bg-[#EAF3F1] ${className}`}>
        <ClipboardPaste size={15} /> Paste list
      </button>
      {open && <PasteListDialog key={fromPhoto ? "photo" : "paste"} onClose={close} onAdded={onAdded} needSection={needSection} initialText={fromPhoto} />}
    </>
  );
}

/** The medicine of the list with this name; "Rosuvas 10mg TAB" is also "ROSUVAS-10MG (10TAB)" when only one fits. */
const inList = (name) => {
  const found = searchMedicines(name, 20) || [];
  const exact = found.find((m) => searchKey(m.name) === searchKey(name));
  const s = splitName(name);
  if (exact || !s.form) return exact || null;
  const same = found.map((m) => [m, partsOf(m)]).filter(([, p]) => p.form === s.form && searchKey(p.title) === searchKey(s.title) && (!s.pack || !p.pack || p.pack === s.pack));
  return same.length === 1 ? same[0][0] : null;
};

/** While writing or speaking: for the line the cursor is in, the medicines each of its names may be. */
function LineSuggestions({ text, at, known, onUse }) {
  const [items, setItems] = useState([]);
  useEffect(() => {
    // a moment after the last letter, so typing stays smooth
    const t = setTimeout(() => {
      const start = text.lastIndexOf("\n", at - 1) + 1;
      const end = text.indexOf("\n", at);
      const line = text.slice(start, end < 0 ? text.length : end);
      const out = [];
      for (const p of parsePastedList(line, known)) {
        if (known.includes(p.name) || inList(p.name)) continue;
        const found = suggestHere(p.name, 3);
        if (found.length) out.push({ name: p.name, qty: p.qty, start, line, found });
      }
      setItems(out.slice(-3)); // the last ones said
    }, 200);
    return () => clearTimeout(t);
  }, [text, at, known]);
  if (!items.length) return null;
  return (
    <div className="mt-2 space-y-2 rounded-2xl border border-[#EFE0B4] bg-[#FFF8E6] px-3 py-2.5" data-testid="paste-line-suggestions">
      {items.map((it, i) => (
        <div key={`${i}-${it.name}`} className="flex flex-wrap items-center gap-1.5 text-sm text-[#7A5A10]">
          <span className="basis-full text-xs"><span className="font-medium" data-no-translate>{it.name}</span> · <span>Did you mean</span></span>
          {it.found.map((m) => (
            <button key={m.id} type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => onUse(it, m)} data-testid={`paste-line-use-${m.id}`}
              className="px-3 py-1.5 rounded-full bg-[#0F766E] text-white text-sm font-medium hover:bg-[#115E59]"><MedParts m={m} /></button>
          ))}
        </div>
      ))}
    </div>
  );
}

const FOUND = 5; // names offered for each item when checking
const field = "w-full min-w-0 px-2.5 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";

export default function PasteListDialog({ onClose, onAdded, needSection, initialText = "" }) {
  const [text, setText] = useState(initialText);
  const [at, setAt] = useState(initialText.length); // where the cursor is in the box
  const [known, setKnown] = useState([]); // names chosen from the suggestions while writing
  const box = useRef(null);
  const [rows, setRows] = useState(null); // null = still pasting
  const [section, setSection] = useState("");
  const [today, setToday] = useState(new Set());
  const [adding, setAdding] = useState(null); // { done, total }

  useEffect(() => {
    refreshMedicines();
    api.get("/logs").then((r) => setToday(new Set((r.data || []).map((l) => searchKey(l.medicine_name))))).catch(() => {});
    const onKey = (e) => { if (e.key === "Escape" && !adding) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, adding]);

  const pasteClipboard = async () => {
    try { const t = await navigator.clipboard.readText(); if (t) setText((v) => (v ? `${v}\n${t}` : t)); }
    catch { toast.message("Long-press in the box and choose Paste"); }
  };

  // A suggestion tapped while writing: the right name takes the place of what was written, the quantity stays
  const useName = (it, m) => {
    if (text.slice(it.start, it.start + it.line.length) !== it.line) return; // the line changed meanwhile
    let line;
    if (it.line.includes(it.name)) line = it.line.replace(it.name, () => m.name);
    else {
      const piece = splitItems(it.line).find((p) => parsePastedList(p, known)[0]?.name === it.name);
      if (!piece) return;
      line = it.line.replace(piece, () => (it.qty ? `${m.name} - ${it.qty}` : m.name));
    }
    if (m.near) rememberHeard(it.name, m.name);
    setText(text.slice(0, it.start) + line + text.slice(it.start + it.line.length));
    setKnown((k) => (k.includes(m.name) ? k : [...k, m.name]));
    const to = it.start + line.length;
    setAt(to);
    setTimeout(() => { try { box.current?.focus(); box.current?.setSelectionRange(to, to); } catch { /* closed meanwhile */ } }, 0);
  };

  // Find each item in the medicine list: the same name → linked; spelt or heard a bit differently → "Did you mean"
  const review = async (from) => {
    const parsed = parsePastedList(typeof from === "string" ? from : text, known);
    if (!parsed.length) { toast.error("No items found in the text"); return; }
    await refreshMedicines();
    const base = parsed.map((p, i) => {
      const exact = inList(p.name);
      return { ...p, key: i, include: true, match: exact, suggestions: exact ? [] : suggestHere(p.name, FOUND), dup: false };
    });
    setRows(base);
    const need = base.filter((r) => !r.match);
    await Promise.all(need.map(async (r) => {
      try {
        const { data } = await api.get("/medicines/suggest", { params: { q: r.name } });
        const found = withNear(r.name, data).slice(0, FOUND);
        if (found.length) setRows((rs) => (rs || []).map((x) => (x.key === r.key && x.name === r.name ? { ...x, suggestions: found } : x)));
      } catch { /* offline: the ones found on this device stay */ }
    }));
  };
  // Came from a notebook photo: go straight to checking the items
  useEffect(() => { if (initialText) review(initialText); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const addPhotoText = (t) => { const all = text.trim() ? `${text.trim()}\n${t}` : t; setText(all); review(all); };

  // Already on today's list (by this name): left unticked so nothing is added twice
  useEffect(() => {
    if (!rows || !today.size) return;
    setRows((rs) => rs.map((r) => {
      const dup = today.has(searchKey(r.match?.name || r.name));
      return dup && !r.dup ? { ...r, dup, include: false } : r;
    }));
  }, [today, rows?.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const set = (key, patch) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const chosen = useMemo(() => (rows || []).filter((r) => r.include && r.name.trim()), [rows]);
  const missingSection = needSection && chosen.some((r) => !r.section && !section);

  const add = async () => {
    if (!chosen.length) return;
    if (missingSection) { toast.error("Choose a section for every item (or one for all)"); return; }
    setAdding({ done: 0, total: chosen.length });
    let out;
    try {
      out = await noteMany(chosen.map((r) => ({
        medicine_id: r.match?.id || undefined,
        medicine_name: (r.match?.name || r.name).trim(),
        quantity: r.qty.trim(),
        category: r.section || section || null,
        company: r.company || undefined,
      })), (done) => setAdding({ done, total: chosen.length }));
    } catch (err) {
      toast.error(formatApiError(err.response?.data?.detail));
      return;
    } finally { setAdding(null); }
    window.dispatchEvent(new Event("stockbook-changed"));
    onAdded && onAdded();
    const { sent, kept, refused } = out;
    if (kept) toast(`${kept} item${kept === 1 ? "" : "s"}: ${keptText(out)}`, { duration: out.safe ? 6000 : 12000 });
    if (refused.length) {
      // Only the ones that didn't go in stay ticked, so pressing Add again never adds the others twice
      const left = new Set(refused.map((r) => r.name));
      setRows((rs) => rs.map((r) => (left.has((r.match?.name || r.name).trim()) ? r : { ...r, include: false })));
      toast.error(`Added ${sent}. Not added: ${refused.map((r) => `${medText(r.name)}: ${r.reason}`).join("; ")}`, { duration: 12000 });
      return;
    }
    if (sent) toast.success(`Added ${sent} item${sent === 1 ? "" : "s"} to today's list`);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm sm:px-4" data-testid="paste-list-dialog"
      onClick={(e) => { if (e.target === e.currentTarget && !adding) onClose(); }}>
      <div className="anim-rise w-full sm:max-w-3xl max-h-[92vh] flex flex-col bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] shadow-xl">
        <div className="flex items-center gap-2 px-4 sm:px-6 pt-4 pb-3 border-b border-[#EAF3F1]">
          <ListPlus size={20} className="text-[#0F766E]" />
          <h2 className="font-serif text-xl sm:text-2xl text-[#1A2E2C] flex-1">{rows ? `Check ${rows.length} item${rows.length === 1 ? "" : "s"}` : "Paste a list"}</h2>
          <button type="button" onClick={onClose} disabled={!!adding} aria-label="Close" className="p-2 rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><X size={18} /></button>
        </div>

        {!rows ? (
          <div className="p-4 sm:p-6 overflow-y-auto">
            <p className="text-sm text-[#5B6F6B]">One item per line, with what's left. You can also speak several items, with a comma between them. For example:</p>
            <pre className="mt-1.5 text-xs bg-[#F5FAF9] border border-[#D9E6E3] rounded-xl px-3 py-2 text-[#3E4F4C] whitespace-pre-wrap">{"Dolo 650 - 2\nPan 40 - 1 strip\nLiv 52 (Himalaya) - 1\nTelvas AM —        (a line means Nil)\nAcizap D - 1LB     (1 left behind)"}</pre>
            <textarea value={text} onChange={(e) => { setText(e.target.value); setAt(e.target.selectionStart); }} rows={9} autoFocus data-testid="paste-list-text"
              ref={box} onSelect={(e) => setAt(e.currentTarget.selectionStart)}
              placeholder="Paste the list here, or speak it…"
              className="mt-3 w-full px-3 py-2.5 rounded-2xl border border-[#D9E6E3] bg-white text-base focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
            <LineSuggestions text={text} at={at} known={known} onUse={useName} />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <button type="button" onClick={pasteClipboard} className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]">
                <ClipboardPaste size={15} /> Paste from clipboard
              </button>
              <NotebookPhotoButton onText={addPhotoText} testid="paste-list-photo" className="!px-4 !py-2" />
              <span className="flex-1" />
              <button type="button" onClick={review} disabled={!text.trim()} data-testid="paste-list-review"
                className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] disabled:opacity-40">Next: check items</button>
            </div>
          </div>
        ) : (
          <>
            <div className="px-4 sm:px-6 py-3 flex flex-wrap items-center gap-2 border-b border-[#EAF3F1] text-sm">
              <label className="inline-flex items-center gap-2">Section for all
                <select value={section} onChange={(e) => setSection(e.target.value)} data-testid="paste-list-section"
                  className={`px-2 py-1.5 rounded-lg border bg-white text-sm ${missingSection ? "border-[#B04A3A]" : "border-[#D9E6E3]"}`}>
                  <option value="">{needSection ? "Choose…" : "As in the list / none"}</option>
                  {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                </select>
              </label>
              <span className="text-xs text-[#5B6F6B]">Items go to today's list. Check the yellow ones — the name may have been read or heard wrong.</span>
            </div>
            <ul className="flex-1 overflow-y-auto divide-y divide-[#EAF3F1]" data-testid="paste-list-rows">
              {rows.map((r) => {
                const same = r.suggestions.find((m) => searchKey(m.name) === searchKey(r.name));
                const warn = !r.match && (r.check || !same);
                return (
                  <li key={r.key} className={`px-4 sm:px-6 py-2.5 ${!r.include ? "opacity-50" : warn ? "bg-[#FFF8E6]" : ""}`} data-testid={`paste-row-${r.key}`}>
                    <div className="flex items-start gap-2.5">
                      <input type="checkbox" checked={r.include} onChange={(e) => set(r.key, { include: e.target.checked })} aria-label="Add this item"
                        className="mt-2 w-5 h-5 accent-[#0F766E] shrink-0" />
                      <div className="flex-1 min-w-0 grid gap-1.5 sm:grid-cols-[minmax(0,1fr)_7rem_9rem]">
                        <NameForm value={r.match ? r.match.name : r.name} onChange={(name) => set(r.key, { name, match: null, suggestions: suggestHere(name, FOUND) })} onDone={() => { const m = r.match || inList(r.name); if (m && !r.match) set(r.key, { match: m }); }}
                          aria-label="Item name" className={`${field} font-medium`} formClassName="rounded-lg" testid={`paste-name-${r.key}`} />
                        <input value={r.qty} onChange={(e) => set(r.key, { qty: e.target.value })} placeholder="Qty left" aria-label="Quantity left" className={field} />
                        <select value={r.section || ""} onChange={(e) => set(r.key, { section: e.target.value || null })} aria-label="Section"
                          className={`${field} ${needSection && !r.section && !section && r.include ? "border-[#B04A3A]" : ""}`}>
                          <option value="">{section ? `${CATEGORIES.find((c) => c.id === section)?.label} (all)` : "Section…"}</option>
                          {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
                        </select>
                      </div>
                      <button type="button" onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))} aria-label="Remove" className="mt-1 p-1.5 rounded-full text-[#B04A3A] hover:bg-[#F7E9E4] shrink-0"><Trash2 size={15} /></button>
                    </div>
                    <div className="ml-7 mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                      {r.match && <span className="inline-flex items-center gap-1 text-[#115E59]"><Check size={12} /> In your medicine list{r.match.company ? ` · ${r.match.company}` : ""}</span>}
                      {!r.match && !same && r.suggestions.length > 0 && (
                        <span className="inline-flex flex-wrap items-center gap-1.5 text-[#7A5A10]">
                          <span>Did you mean</span>
                          {r.suggestions.map((m, i) => (
                            <button key={m.id} type="button" onClick={() => { if (m.near) rememberHeard(r.name, m.name); set(r.key, { match: m }); }} data-testid={`paste-use-${r.key}${i ? `-${i}` : ""}`}
                              className="px-2.5 py-1 rounded-full bg-[#0F766E] text-white font-medium"><MedParts m={m} /></button>
                          ))}
                        </span>
                      )}
                      {!r.match && same && (
                        <button type="button" onClick={() => set(r.key, { match: same })} className="text-[#115E59] underline">Link to <MedParts m={same} /></button>
                      )}
                      {!r.match && !r.suggestions.length && <span className="text-[#7A5A10]">New medicine (not in your list yet)</span>}
                      {r.check && <span className="inline-flex items-center gap-1 text-[#B04A3A]"><AlertTriangle size={12} /> Not read clearly — please check</span>}
                      {r.company && !r.match && <span className="text-[#5B6F6B]">Company: {r.company}</span>}
                      {r.dup && <span className="text-[#B04A3A]">Already on today's list</span>}
                    </div>
                  </li>
                );
              })}
            </ul>
            <div className="px-4 sm:px-6 py-3 border-t border-[#EAF3F1] flex flex-wrap items-center gap-2">
              <button type="button" onClick={() => setRows(null)} disabled={!!adding} className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm hover:bg-[#EAF3F1]">Back</button>
              <span className="flex-1 text-xs text-[#5B6F6B]">{adding ? `Adding ${adding.done} of ${adding.total}…` : `${chosen.length} ticked`}</span>
              <button type="button" onClick={add} disabled={!chosen.length || !!adding} data-testid="paste-list-add"
                className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] disabled:opacity-40">
                {adding ? "Adding…" : `Add ${chosen.length} item${chosen.length === 1 ? "" : "s"}`}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

import React, { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import { toast } from "sonner";
import { api, formatApiError } from "../lib/api";
import { formText } from "../lib/medIndex";
import { askConfirm } from "./ConfirmDialog";
import FormInput from "./FormInput";

const PAGE = 200;
const fail = (err) => toast.error(formatApiError(err.response?.data?.detail) || "Check the internet and try again.");
const box = "px-2.5 py-1.5 rounded-lg border border-[#D9E6E3] bg-white text-sm";

/** One name to split by hand. The full name, which Tally knows, stays. */
function ByHand({ m, onSaved }) {
  const [title, setTitle] = useState(m.title);
  const [form, setForm] = useState(m.form);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.put(`/medicines/${m.id}/form`, { title, form }); onSaved(m.id); } catch (err) { fail(err); setBusy(false); }
  };
  return (
    <div className="mt-1.5 flex gap-1.5">
      <input value={title} onChange={(e) => setTitle(e.target.value)} aria-label={`Name of ${m.name}`} className={`${box} flex-1 min-w-0`} />
      <FormInput value={form} onChange={setForm} className="w-[5rem] px-2 py-1.5 rounded-lg text-sm" />
      <button type="button" onClick={save} disabled={busy || !title.trim()} className="pill-btn px-3 py-1.5 bg-[#0F766E] text-white text-sm disabled:opacity-40">Save</button>
    </div>
  );
}

/** Medicine Database > Medicine forms: what the names become, seen first and changed only on "Move". */
export default function MedicineForms({ onClose, onChanged }) {
  const [kind, setKind] = useState("sure"); // sure | unsure | none
  const [form, setForm] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [skip, setSkip] = useState(() => new Set());
  const [busy, setBusy] = useState(false);

  const load = useCallback(async (offset = 0) => {
    try {
      const r = await api.get("/medicines/forms/preview", { params: { kind, form, q, offset, limit: PAGE } });
      setData((d) => (offset && d ? { ...r.data, items: [...d.items, ...r.data.items] } : r.data));
    } catch (err) { fail(err); }
  }, [kind, form, q]);
  useEffect(() => { const t = setTimeout(load, q ? 250 : 0); return () => clearTimeout(t); }, [load, q]);

  const toggle = (id) => setSkip((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const byHand = (id) => { setData((d) => ({ ...d, items: d.items.filter((x) => x.id !== id), total: d.total - 1, [kind]: d[kind] - 1 })); onChanged(); };
  const ready = data ? data.sure - skip.size : 0;

  const move = async () => {
    if (!(await askConfirm(`${ready.toLocaleString()} medicines get their form in its own box. A backup is made first, Tally is not touched, and you can undo it here at any time.`, { title: "Move the forms out of the names?", yes: "Move them" }))) return;
    setBusy(true);
    try {
      const r = await api.post("/medicines/forms/move", { skip: [...skip] }, { timeout: 180000 });
      toast.success(`${r.data.moved.toLocaleString()} medicines now have their form in its own box`, { duration: 8000 });
      setSkip(new Set()); onChanged(); await load();
    } catch (err) { fail(err); } finally { setBusy(false); }
  };
  const back = async () => {
    if (!(await askConfirm("The names go back to how they were. Medicines changed since then keep their change.", { title: "Undo the move?", yes: "Undo" }))) return;
    setBusy(true);
    try {
      const r = await api.post("/medicines/forms/back", {}, { timeout: 180000 });
      toast.success(`${r.data.back.toLocaleString()} names are as before`);
      onChanged(); await load();
    } catch (err) { fail(err); } finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm sm:px-4" data-testid="medicine-forms">
      <div role="dialog" aria-modal="true" aria-label="Medicine forms" className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-2xl w-full flex flex-col max-h-[94vh]">
        <div className="p-4 sm:p-6 pb-3 border-b border-[#D9E6E3]">
          <div className="flex items-start justify-between gap-3">
            <h3 className="font-serif text-2xl text-[#1A2E2C]">Medicine forms</h3>
            <button type="button" onClick={onClose} aria-label="Close" className="p-2 rounded-full hover:bg-[#EAF3F1]"><X size={18} /></button>
          </div>
          <p className="text-sm text-[#5B6F6B]">See what each name becomes. Nothing changes until you press Move. New medicines are split by themselves.</p>
          {data && (
            <>
              <div className="mt-3 flex flex-wrap gap-2">
                {[["sure", "Ready"], ["unsure", "Not sure"], ["none", "No form in the name"]].map(([k, label]) => (
                  <button key={k} type="button" onClick={() => { setKind(k); setForm(""); }} data-testid={`forms-${k}`} aria-pressed={kind === k}
                    className={`pill-btn px-3 py-1.5 text-sm border ${kind === k ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3] text-[#1A2E2C]"}`}>{label} ({data[k].toLocaleString()})</button>
                ))}
              </div>
              <div className="mt-2 flex gap-2">
                <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search a name…" aria-label="Search a name" className={`${box} flex-1 min-w-0`} />
                {kind === "sure" && data.forms.length > 0 && (
                  <select value={form} onChange={(e) => setForm(e.target.value)} aria-label="Form" className={box}>
                    <option value="">All forms</option>
                    {data.forms.map(([f, n]) => <option key={f} value={f}>{f} ({n})</option>)}
                  </select>
                )}
              </div>
            </>
          )}
        </div>
        <div className="flex-1 overflow-y-auto px-4 sm:px-6 py-2">
          {!data ? <p className="py-10 text-center text-sm text-[#5B6F6B]">Loading…</p> : (
            <>
              {kind === "unsure" && data.items.length > 0 && <p className="py-2 text-sm text-[#7A5A10]">These names could be read in more than one way. Move leaves them alone; put the name and form right here if you like.</p>}
              {kind === "none" && data.words.length > 0 && <p className="py-2 text-xs text-[#5B6F6B]">Last words seen most in these names: {data.words.map(([w, n]) => `${w} (${n})`).join(", ")}</p>}
              <ul className="divide-y divide-[#EAF3F1]">
                {data.items.map((m) => (
                  <li key={m.id} className="py-2.5 text-sm" data-testid={`form-row-${m.id}`}>
                    {kind === "sure" ? (
                      <label className="flex items-start gap-2.5 cursor-pointer">
                        <input type="checkbox" checked={!skip.has(m.id)} onChange={() => toggle(m.id)} aria-label={`Move the form of ${m.name}`} className="mt-0.5 w-4 h-4 accent-[#0F766E]" />
                        <span className={`min-w-0 flex-1 ${skip.has(m.id) ? "opacity-50" : ""}`}>
                          <span className="block text-xs text-[#5B6F6B] [overflow-wrap:anywhere]">{m.name}</span>
                          <span className="block font-medium text-[#1A2E2C] [overflow-wrap:anywhere]">{m.title}</span>
                        </span>
                        <span className="shrink-0 text-right">
                          <span className="inline-block px-2 py-0.5 rounded-md border border-[#BBD6D0] bg-[#EAF3F1] text-[#115E59] text-xs font-semibold">{m.form}</span>
                          {m.pack && <span className="block mt-0.5 text-xs text-[#5B6F6B]">Packing {formText({ form: "", pack: m.pack })}</span>}
                        </span>
                      </label>
                    ) : (<><span className="font-medium text-[#1A2E2C] [overflow-wrap:anywhere]">{m.name}</span><ByHand m={m} onSaved={byHand} /></>)}
                  </li>
                ))}
              </ul>
              {data.items.length === 0 && <p className="py-10 text-center text-sm text-[#5B6F6B]">Nothing here.</p>}
              {data.items.length < data.total && <button type="button" onClick={() => load(data.items.length)} className="my-3 w-full pill-btn px-4 py-2 border border-[#D9E6E3] text-sm">Show more ({(data.total - data.items.length).toLocaleString()} left)</button>}
            </>
          )}
        </div>
        {data && (
          <div className="px-4 sm:px-6 py-3 border-t border-[#D9E6E3] flex flex-wrap items-center gap-2">
            {data.moved > 0 && <button type="button" onClick={back} disabled={busy} data-testid="forms-back" className="pill-btn px-4 py-2 border border-[#D9E6E3] text-sm disabled:opacity-40">Undo the move</button>}
            <span className="flex-1" />
            <button type="button" onClick={move} disabled={busy || ready < 1} data-testid="forms-move" className="pill-btn px-5 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40">{busy ? "Please wait…" : `Move ${ready.toLocaleString()}`}</button>
          </div>
        )}
      </div>
    </div>
  );
}

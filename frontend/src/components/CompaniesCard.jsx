import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Building2, Pencil, Check, X } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { smartMatch } from "../lib/search";
import { useLiveRefresh } from "../lib/live";
import { askConfirm } from "./ConfirmDialog";
import SettingsSection from "./SettingsSection";

/** Settings > Companies: correct a company name once, and it changes everywhere it is used. */
function CompaniesList() {
  const [list, setList] = useState(null);
  const [q, setQ] = useState("");
  const [editing, setEditing] = useState(null); // name being corrected
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(() => {
    api.get("/companies/all").then((r) => setList(r.data)).catch((err) => toast.error(formatApiError(err.response?.data?.detail)));
  }, []);
  useEffect(load, [load]);
  useLiveRefresh(() => api.get("/companies/all").then((r) => setList(r.data)).catch(() => {}));

  const start = (c) => { setEditing(c.name); setText(c.name); };
  const cancel = () => { setEditing(null); setText(""); };
  const save = async () => {
    const name = text.trim().replace(/\s+/g, " ");
    if (!name) { toast.error("Type the company name"); return; }
    if (name === editing) { cancel(); return; }
    const same = (list || []).find((c) => c.name.toLowerCase() === name.toLowerCase() && c.name !== editing);
    if (same && !(await askConfirm(`"${same.name}" is already in the list. Join "${editing}" into it?`, { title: "Same company?", yes: "Join", no: "Cancel" }))) return;
    setSaving(true);
    try {
      const { data } = await api.post("/companies/rename", { old: editing, new: name });
      toast.success(`Changed to ${data.name} everywhere (${data.changed})`);
      cancel();
      load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setSaving(false); }
  };

  const shown = (list || []).filter((c) => smartMatch(c.name, q));
  return (
    <div className="mt-4">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a company…" data-testid="companies-search"
        className="w-full max-w-sm px-3 py-2 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
      {list === null ? (
        <div className="mt-3 text-sm text-[#5B6F6B]">Loading…</div>
      ) : (
        <ul className="mt-3 max-h-[26rem] overflow-y-auto divide-y divide-[#E5EFED]" data-testid="companies-list">
          {shown.map((c) => (
            <li key={c.name} className="py-2 flex items-center gap-2 min-h-[44px]" data-testid="company-row">
              {editing === c.name ? (
                <>
                  <input autoFocus value={text} onChange={(e) => setText(e.target.value)} data-testid="company-edit-input"
                    onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); save(); } else if (e.key === "Escape") { e.preventDefault(); cancel(); } }}
                    className="flex-1 min-w-0 px-3 py-1.5 rounded-lg bg-white border border-[#0F766E] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
                  <button type="button" onClick={save} disabled={saving} aria-label="Save" title="Save" data-testid="company-edit-save"
                    className="shrink-0 w-9 h-9 inline-flex items-center justify-center rounded-full bg-[#0F766E] text-white disabled:opacity-50"><Check size={16} /></button>
                  <button type="button" onClick={cancel} aria-label="Cancel" title="Cancel"
                    className="shrink-0 w-9 h-9 inline-flex items-center justify-center rounded-full border border-[#D9E6E3] text-[#5B6F6B]"><X size={16} /></button>
                </>
              ) : (
                <>
                  <span className="flex-1 min-w-0 text-sm text-[#1A2E2C] break-words">{c.name}</span>
                  <span className="shrink-0 text-xs text-[#7E928E]" title="Medicines and items with this company">{c.count.toLocaleString()}</span>
                  <button type="button" onClick={() => start(c)} aria-label={`Correct ${c.name}`} title="Correct the name" data-testid="company-edit"
                    className="shrink-0 w-9 h-9 inline-flex items-center justify-center rounded-full text-[#5B6F6B] hover:bg-[#EAF3F1]"><Pencil size={15} /></button>
                </>
              )}
            </li>
          ))}
          {!shown.length && <li className="py-3 text-sm text-[#5B6F6B]">No company found.</li>}
        </ul>
      )}
    </div>
  );
}

export default function CompaniesCard() {
  return (
    <SettingsSection id="companies-card" keywords="company companies manufacturer brand rename correct spelling" title="Companies" icon={Building2}
      desc="Correct a company name (e.g. a spelling mistake) and it changes everywhere: Medicine Database, noted items, return lists and the Company boxes.">
      <CompaniesList />
    </SettingsSection>
  );
}

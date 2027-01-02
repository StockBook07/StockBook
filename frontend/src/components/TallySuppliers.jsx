import React, { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";
import { Users, ChevronDown, Trash2 } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import SupplierPicker from "./SupplierPicker";

const btn = "min-h-[40px] px-4 rounded-full text-sm font-medium disabled:opacity-50";
const main = `${btn} bg-[#0F766E] text-white hover:bg-[#115E59]`;
const light = `${btn} border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#F3F8F7]`;

/** Suppliers from Tally that Stockbook didn't know: save, rename, or merge with a supplier that is already here.
 *  Those found by a count (no id yet) are sorted out before anything is synced. Nothing shows when there are none. */
export default function TallySuppliers({ refresh, onChange }) {
  const [list, setList] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [open, setOpen] = useState(false);
  const [edit, setEdit] = useState(null);     // {party, how: "name" | "merge", name, into}
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.get("/tally/new-suppliers").then((r) => setList(r.data || [])).catch(() => { /* offline: keep what is shown */ }), []);
  useEffect(() => { load(); }, [load, refresh]);
  useEffect(() => {
    if (open) api.get("/suppliers").then((r) => setSuppliers(r.data || [])).catch(() => {});
  }, [open, list]);

  const send = async (body) => {
    setBusy(true);
    try {
      const r = await api.post("/tally/new-suppliers", body);
      setList(r.data);
      setEdit(null);
      onChange?.();
      return true;
    } catch (e) {
      toast.error(formatApiError(e.response?.data?.detail) || "Could not save. Please try again.");
      load();
      return false;
    } finally { setBusy(false); }
  };
  const save = async (x, name) => { if (await send({ action: "save", party: x.party, id: x.id, name })) toast.success(`Saved as ${name}`); };
  const merge = async (x, intoId) => {
    const into = suppliers.find((s) => s.id === intoId);
    if (!into) return;
    if (x.id && !window.confirm(`Merge "${x.name}" into "${into.name}"?\n\nIts medicines move to "${into.name}", and "${x.name}" is removed.`)) return;
    if (!(await send({ action: "merge", party: x.party, id: x.id, into_id: intoId }))) return;
    toast.success(`${x.name} now goes to ${into.name}`, x.id ? undefined
      : { action: { label: "Undo", onClick: () => send({ action: "undo", party: x.party }) } });
  };

  const remove = async (x) => {
    if (!window.confirm(`Delete "${x.name}"?\n\nIt ${x.id ? "is removed from" : "will not be added to"} Stockbook, and its Tally bills are not used here. Nothing changes in Tally.\n\nIf you have this supplier under another name, use Merge instead.`)) return;
    if (await send({ action: "delete", party: x.party, id: x.id })) toast.success(`${x.name} deleted`);
  };
  const back = async (x) => { if (await send({ action: "undo", party: x.party })) toast.success(`${x.name} is back. Its bills come with the next sync.`); };

  if (!list.length) return null;
  const fresh = list.filter((x) => !x.deleted);
  const gone = list.filter((x) => x.deleted);
  return (
    <div className="mt-3 rounded-2xl border border-[#D9E6E3] p-4" data-testid="tally-suppliers">
      <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)} data-testid="tally-suppliers-open"
        className="w-full min-h-[40px] flex items-center gap-2 text-left text-sm font-medium text-[#1A2E2C]">
        <Users size={16} className="shrink-0" />
        <span className="flex-1">New suppliers from Tally ({fresh.length})</span>
        <ChevronDown size={16} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <>
          {fresh.length > 0 && <p className="text-xs text-[#5B716D]">
            These names are not in Stockbook. If one is a supplier you already have, merge it, so you don't get it twice. Its Tally bills then go to your supplier.
          </p>}
          <ul className="mt-2 divide-y divide-[#E6EFED]">
            {fresh.map((x) => {
              const key = x.id || x.party;
              const like = suppliers.find((s) => s.id === x.like);
              const now = edit?.key === key ? edit : null;
              return (
                <li key={key} className="py-3" data-testid={`tally-supplier-${x.party}`}>
                  <div className="text-sm font-medium text-[#1A2E2C] break-words">{x.name}</div>
                  {like && !now && <div className="text-xs text-[#5B716D] mt-0.5">Probably the same as <b>{like.name}</b></div>}
                  {now?.how === "name" && (
                    <form className="mt-2 flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); if (now.name.trim()) save(x, now.name.trim()); }}>
                      <input autoFocus aria-label="Supplier name" value={now.name} onChange={(e) => setEdit({ ...now, name: e.target.value })}
                        className="flex-1 min-w-[12rem] min-h-[40px] px-3 rounded-lg border border-[#D9E6E3] bg-white text-sm" />
                      <button type="submit" disabled={busy || !now.name.trim()} className={main}>Save name</button>
                      <button type="button" onClick={() => setEdit(null)} className={light}>Cancel</button>
                    </form>
                  )}
                  {now?.how === "merge" && (
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <div className="flex-1 min-w-[12rem]">
                        <SupplierPicker suppliers={suppliers} value={now.into} exclude={x.id} placeholder="Which supplier is it?" testid="tally-supplier-into"
                          onChange={(id) => setEdit({ ...now, into: id })} />
                      </div>
                      <button type="button" disabled={busy || !now.into} onClick={() => merge(x, now.into)} className={main}>Merge</button>
                      <button type="button" onClick={() => setEdit(null)} className={light}>Cancel</button>
                    </div>
                  )}
                  {!now && (
                    <div className="mt-2 flex flex-wrap gap-2">
                      {like && <button type="button" disabled={busy} onClick={() => merge(x, like.id)} className={main}>Merge with it</button>}
                      <button type="button" disabled={busy} onClick={() => save(x, x.name)} className={like ? light : main}>Save as new</button>
                      <button type="button" disabled={busy} onClick={() => setEdit({ key, how: "name", name: x.name })} className={light}>Edit name</button>
                      <button type="button" disabled={busy} onClick={() => setEdit({ key, how: "merge", into: "" })} className={light}>{like ? "Merge with another" : "Merge"}</button>
                      <button type="button" disabled={busy} onClick={() => remove(x)}
                        className={`${btn} inline-flex items-center gap-1.5 border border-[#EBCFC7] bg-white text-[#B04A3A] hover:bg-[#FBEFEC]`}><Trash2 size={14} /> Delete</button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {gone.length > 0 && (
            <div className="mt-3 border-t border-[#E6EFED] pt-3" data-testid="tally-suppliers-deleted">
              <div className="text-xs text-[#5B716D]">Deleted suppliers. Their Tally bills are not used.</div>
              {gone.map((x) => (
                <div key={x.party} className="mt-2 flex items-center justify-between gap-2">
                  <span className="min-w-0 break-words text-sm text-[#5B716D]">{x.name}</span>
                  <button type="button" disabled={busy} onClick={() => back(x)} className={`${light} shrink-0`}>Bring back</button>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}

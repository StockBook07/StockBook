import React, { useCallback, useEffect, useRef, useState } from "react";
import { useLiveRefresh } from "../lib/live";
import { rangeIds } from "../lib/range";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Search, RotateCcw, Trash2, ListChecks, AlertTriangle, Undo2 } from "lucide-react";
import { CategoryBadge } from "../lib/categories";
import { smartMatch } from "../lib/search";
import { useFeatures } from "../lib/features";
import { askConfirm } from "../components/ConfirmDialog";
import MedName from "../components/MedName";
import { medText } from "../lib/medIndex";

const box = "h-4 w-4 accent-[#B04A3A] cursor-pointer align-middle";

/** Ticked rows: a Set of ids, a header box that ticks all shown rows, and "Delete forever". */
function useTicks(shownIds) {
  const [ticked, setTicked] = useState(() => new Set());
  const shownTicked = shownIds.filter((id) => ticked.has(id));
  const all = shownIds.length > 0 && shownTicked.length === shownIds.length;
  const some = shownTicked.length > 0 && !all;
  const last = useRef(null);
  // e (optional): with Shift held, everything between the last box clicked and this one follows it
  const toggle = (id, e) => {
    const range = rangeIds(e, shownIds, last, id);
    setTicked((t) => {
      const n = new Set(t);
      const on = !n.has(id);
      (range || [id]).forEach((x) => (on ? n.add(x) : n.delete(x)));
      return n;
    });
  };
  const toggleAll = () => setTicked(all ? new Set() : new Set(shownIds));
  const clear = () => setTicked(new Set());
  return { ticked, shownTicked, all, some, toggle, toggleAll, clear };
}

function DeleteBar({ count, onDelete, busy, testid }) {
  if (!count) return null;
  return (
    <div className="mb-3 flex flex-wrap items-center gap-3 rounded-2xl border border-[#E8C9C1] bg-[#FBF1EE] px-4 py-2.5" data-testid={`${testid}-bar`}>
      <span className="text-sm text-[#1A2E2C]">{count.toLocaleString()} selected</span>
      <button onClick={onDelete} disabled={busy} data-testid={`${testid}-delete`}
        className="pill-btn ml-auto inline-flex items-center gap-1.5 px-4 py-2 text-sm bg-[#B04A3A] text-white disabled:opacity-60">
        <Trash2 size={14} /> {busy ? "Deleting…" : "Delete forever"}
      </button>
    </div>
  );
}

function HeadBox({ t, testid }) {
  return (
    <input type="checkbox" className={box} checked={t.all} aria-label="Select all"
      ref={(el) => { if (el) el.indeterminate = t.some; }} onChange={t.toggleAll} data-testid={testid} />
  );
}

const when = (s) => {
  try { return new Date(s).toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }); }
  catch { return s; }
};
const PAGE = 100;

function ActivityList() {
  const [q, setQ] = useState("");
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);

  const shownCount = useRef(0);
  shownCount.current = items.length;
  // quiet: a change made on another phone or computer - fetch the rows shown again, without "Loading…"
  const load = useCallback(async (quiet = false) => {
    if (!quiet) setLoading(true);
    try {
      const limit = quiet ? Math.max(PAGE, shownCount.current) : PAGE;
      const r = await api.get("/activity", { params: { q: q || undefined, limit, offset: 0 } });
      setItems(r.data); setTotal(Number(r.headers["x-total-count"] || r.data.length));
    } catch (err) { if (!quiet) toast.error(formatApiError(err.response?.data?.detail)); }
    finally { if (!quiet) setLoading(false); }
  }, [q]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  useLiveRefresh(() => load(true));

  const [busy, setBusy] = useState(null);
  // Undo one activity: what it changed goes back as it was (later changes to the same items: asked first)
  const undo = async (a) => {
    if (!window.confirm(`Undo "${a.action}"${a.details ? `\n${a.details}` : ""}?`)) return;
    setBusy(a.id);
    try {
      try {
        await api.post(`/activity/${a.id}/undo`);
      } catch (err) {
        if (err.response?.status !== 409) throw err;
        if (!window.confirm(`${err.response.data.detail}\n\nUndo all of them?`)) return;
        await api.post(`/activity/${a.id}/undo`, null, { params: { force: true } });
      }
      toast.success(`Undone: ${a.action}`);
      await load();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(null); }
  };

  const more = async () => {
    const r = await api.get("/activity", { params: { q: q || undefined, limit: PAGE, offset: items.length } });
    setItems((p) => [...p, ...r.data]);
  };

  const t = useTicks(items.map((a) => a.id));
  const [deleting, setDeleting] = useState(false);
  const deleteTicked = async () => {
    const ids = t.shownTicked;
    if (!(await askConfirm(`Delete ${ids.length} activit${ids.length === 1 ? "y" : "ies"} forever? They can't be undone or brought back afterwards.`,
      { title: "Delete forever?", yes: "Delete", no: "Cancel" }))) return;
    setDeleting(true);
    try {
      const { data } = await api.post("/activity/delete", { ids });
      const kept = new Set(data.kept || []);
      toast.success(kept.size
        ? `${data.deleted} deleted. ${kept.size} security record${kept.size === 1 ? " was" : "s were"} kept: logins, passwords and keys can't be deleted.`
        : `${data.deleted} deleted`);
      setItems((p) => p.filter((a) => !ids.includes(a.id) || kept.has(a.id)));
      setTotal((n) => Math.max(0, n - data.deleted));
      t.clear();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setDeleting(false); }
  };

  return (
    <>
      <div className="relative max-w-md mb-4">
        <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search who, what…" data-testid="activity-search" data-main-input
          className="w-full pl-11 pr-4 py-2.5 rounded-full bg-white border border-[#D9E6E3] focus:outline-none" />
      </div>
      <DeleteBar count={t.shownTicked.length} onDelete={deleteTicked} busy={deleting} testid="activity" />
      <div className="bg-white rounded-2xl border border-[#D9E6E3] overflow-x-auto">
        <table className="w-full text-sm" data-testid="activity-table">
          <thead className="bg-[#EAF3F1] text-left text-xs uppercase tracking-wider text-[#5B6F6B]">
            <tr><th className="pl-4 pr-1 py-3 w-0"><HeadBox t={t} testid="activity-select-all" /></th><th className="px-4 py-3">When</th><th className="px-4 py-3">Who</th><th className="px-4 py-3">What</th><th className="px-4 py-3 w-0" /></tr>
          </thead>
          <tbody>
            {loading ? <tr><td colSpan={5} className="px-4 py-10 text-center text-[#5B6F6B]">Loading…</td></tr>
              : items.length === 0 ? <tr><td colSpan={5} className="px-4 py-10 text-center text-[#5B6F6B]">Nothing yet.</td></tr>
              : items.map((a) => (
                <tr key={a.id} className={`border-t border-[#D9E6E3] align-top ${t.ticked.has(a.id) ? "bg-[#FBF1EE]" : ""}`}>
                  <td className="pl-4 pr-1 py-3"><input type="checkbox" className={box} checked={t.ticked.has(a.id)} onChange={(e) => t.toggle(a.id, e)}
                    aria-label="Select" data-testid={`activity-tick-${a.id}`} /></td>
                  <td className="px-4 py-2.5 whitespace-nowrap text-[#5B6F6B]">{when(a.at)}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap">{a.user_name || "—"}</td>
                  <td className="px-4 py-2.5">
                    <div className="text-[#1A2E2C]">{a.action}</div>
                    {a.details && <div className="text-xs text-[#5B6F6B] mt-0.5 break-words">{a.details}</div>}
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    {a.can_undo ? (
                      <button onClick={() => undo(a)} disabled={busy === a.id} data-testid={`activity-undo-${a.id}`} title="Undo this"
                        className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 text-xs border border-[#D9E6E3] bg-white text-[#1A2E2C] hover:bg-[#EAF3F1] disabled:opacity-50">
                        <Undo2 size={13} /> {busy === a.id ? "Undoing…" : "Undo"}
                      </button>
                    ) : a.undone_at ? <span className="text-[0.6875rem] text-[#8BA09B]">Undone</span> : null}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      {!loading && items.length > 0 && (
        <div className="mt-3 flex items-center justify-between text-sm text-[#5B6F6B]">
          <span>Showing {items.length.toLocaleString()} of {total.toLocaleString()}</span>
          {items.length < total && <button onClick={more} className="pill-btn px-5 py-2 border border-[#D9E6E3] bg-white">Show more</button>}
        </div>
      )}
    </>
  );
}

function Trash() {
  const [items, setItems] = useState(null);
  const { urgent: urgentOn } = useFeatures();
  const [q, setQ] = useState("");
  const load = useCallback(() => {
    api.get("/trash").then((r) => setItems(r.data)).catch((err) => toast.error(formatApiError(err.response?.data?.detail)));
  }, []);
  useEffect(load, [load]);
  useLiveRefresh(() => api.get("/trash").then((r) => setItems(r.data)).catch(() => {}));

  const restore = async (it) => {
    try {
      const { data } = await api.post(`/trash/${it.id}/restore`);
      toast.success(`${medText(it.medicine_name, it.medicine_id)} is back${data.date ? ` (on ${data.date})` : ""}`);
      setItems((p) => p.filter((x) => x.id !== it.id));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const shown = (items || []).filter((it) => smartMatch(it.medicine_name, q));
  const t = useTicks(shown.map((it) => it.id));
  const [deleting, setDeleting] = useState(false);
  const deleteTicked = async () => {
    const ids = t.shownTicked;
    if (!(await askConfirm(`Delete ${ids.length} item${ids.length === 1 ? "" : "s"} forever? They can't be brought back afterwards.`,
      { title: "Delete forever?", yes: "Delete", no: "Cancel" }))) return;
    setDeleting(true);
    try {
      const { data } = await api.post("/trash/delete", { ids });
      toast.success(`${data.deleted} deleted forever`);
      setItems((p) => p.filter((x) => !ids.includes(x.id)));
      t.clear();
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setDeleting(false); }
  };
  return (
    <>
      <p className="text-sm text-[#5B6F6B] mb-3">Deleted items stay here for 30 days. Bring one back if it was deleted by mistake, or tick items and delete them forever to free space.</p>
      <div className="relative max-w-md mb-4">
        <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#5B6F6B]" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search medicine…" data-testid="trash-search" data-main-input
          className="w-full pl-11 pr-4 py-2.5 rounded-full bg-white border border-[#D9E6E3] focus:outline-none" />
      </div>
      <DeleteBar count={t.shownTicked.length} onDelete={deleteTicked} busy={deleting} testid="trash" />
      <div className="bg-white rounded-2xl border border-[#D9E6E3] overflow-x-auto">
        <table className="w-full text-sm" data-testid="trash-table">
          <thead className="bg-[#EAF3F1] text-left text-xs uppercase tracking-wider text-[#5B6F6B]">
            <tr><th className="pl-4 pr-1 py-3 w-0"><HeadBox t={t} testid="trash-select-all" /></th><th className="px-4 py-3">Medicine</th><th className="px-4 py-3">Left</th><th className="px-4 py-3">Noted</th>
              <th className="px-4 py-3">Deleted</th><th className="px-4 py-3"></th></tr>
          </thead>
          <tbody>
            {items === null ? <tr><td colSpan={6} className="px-4 py-10 text-center text-[#5B6F6B]">Loading…</td></tr>
              : shown.length === 0 ? <tr><td colSpan={6} className="px-4 py-10 text-center text-[#5B6F6B]">The trash is empty.</td></tr>
              : shown.map((it) => (
                <tr key={it.id} className={`border-t border-[#D9E6E3] align-top ${t.ticked.has(it.id) ? "bg-[#FBF1EE]" : ""}`}>
                  <td className="pl-4 pr-1 py-3"><input type="checkbox" className={box} checked={t.ticked.has(it.id)} onChange={(e) => t.toggle(it.id, e)}
                    aria-label="Select" data-testid={`trash-tick-${it.id}`} /></td>
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-[#1A2E2C]">
                      {it.urgent && urgentOn ? <AlertTriangle size={13} className="inline text-[#B04A3A] mr-1 -mt-0.5" /> : null}<MedName name={it.medicine_name} id={it.medicine_id} />
                    </div>
                    {it.category && <div className="mt-1"><CategoryBadge id={it.category} /></div>}
                  </td>
                  <td className="px-4 py-2.5">{it.quantity || "—"}</td>
                  <td className="px-4 py-2.5 text-[#5B6F6B] whitespace-nowrap">{it.date}{it.added_by_name ? ` · ${it.added_by_name}` : ""}</td>
                  <td className="px-4 py-2.5 text-[#5B6F6B] whitespace-nowrap">{when(it.deleted_at)}{it.deleted_by ? ` · ${it.deleted_by}` : ""}</td>
                  <td className="px-4 py-2.5 text-right">
                    <button onClick={() => restore(it)} data-testid={`restore-${it.id}`}
                      className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 text-xs bg-[#0F766E] text-white hover:bg-[#115E59]">
                      <RotateCcw size={13} /> Bring back
                    </button>
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function ActivityPage() {
  const [tab, setTab] = useState("activity");
  return (
    <AppShell>
      <div className="px-3 sm:px-4 md:px-10 py-6 md:py-8 max-w-6xl">
        <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">Records</div>
        <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#1A2E2C]">Activity & trash</h1>
        <p className="mt-2 text-[#5B6F6B] text-sm">Who changed what — tap Undo on any change made by mistake (last 30 days). Changes are kept for 90 days. Deleted items you can bring back.</p>
        <div className="flex gap-2 mt-6 mb-5">
          {[["activity", "Activity", ListChecks], ["trash", "Trash", Trash2]].map(([k, label, Icon]) => (
            <button key={k} data-testid={`tab-${k}`} onClick={() => setTab(k)}
              className={`pill-btn inline-flex items-center gap-2 px-5 py-2 text-sm border ${tab === k ? "bg-[#0F766E] text-white border-[#0F766E]" : "bg-white border-[#D9E6E3]"}`}>
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>
        {tab === "activity" ? <ActivityList /> : <Trash />}
      </div>
    </AppShell>
  );
}

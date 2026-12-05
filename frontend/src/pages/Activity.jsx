import React, { useCallback, useEffect, useState } from "react";
import AppShell from "../components/AppShell";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { Search, RotateCcw, Trash2, ListChecks, AlertTriangle, Undo2 } from "lucide-react";
import { CategoryBadge } from "../lib/categories";
import { smartMatch } from "../lib/search";
import { useFeatures } from "../lib/features";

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

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await api.get("/activity", { params: { q: q || undefined, limit: PAGE, offset: 0 } });
      setItems(r.data); setTotal(Number(r.headers["x-total-count"] || r.data.length));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setLoading(false); }
  }, [q]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);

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

  return (
    <>
      <div className="relative max-w-md mb-4">
        <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#6B726C]" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search who, what…" data-testid="activity-search"
          className="w-full pl-11 pr-4 py-2.5 rounded-full bg-white border border-[#E5E1DB] focus:outline-none" />
      </div>
      <div className="bg-white rounded-2xl border border-[#E5E1DB] overflow-x-auto">
        <table className="w-full text-sm" data-testid="activity-table">
          <thead className="bg-[#F2EFEB] text-left text-xs uppercase tracking-wider text-[#6B726C]">
            <tr><th className="px-4 py-3">When</th><th className="px-4 py-3">Who</th><th className="px-4 py-3">What</th><th className="px-4 py-3 w-0" /></tr>
          </thead>
          <tbody>
            {loading ? <tr><td colSpan={4} className="px-4 py-10 text-center text-[#6B726C]">Loading…</td></tr>
              : items.length === 0 ? <tr><td colSpan={4} className="px-4 py-10 text-center text-[#6B726C]">Nothing yet.</td></tr>
              : items.map((a) => (
                <tr key={a.id} className="border-t border-[#E5E1DB] align-top">
                  <td className="px-4 py-2.5 whitespace-nowrap text-[#6B726C]">{when(a.at)}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap">{a.user_name || "—"}</td>
                  <td className="px-4 py-2.5">
                    <div className="text-[#2C312E]">{a.action}</div>
                    {a.details && <div className="text-xs text-[#6B726C] mt-0.5 break-words">{a.details}</div>}
                  </td>
                  <td className="px-3 py-2 text-right whitespace-nowrap">
                    {a.can_undo ? (
                      <button onClick={() => undo(a)} disabled={busy === a.id} data-testid={`activity-undo-${a.id}`} title="Undo this"
                        className="pill-btn inline-flex items-center gap-1 px-3 py-1.5 text-xs border border-[#E5E1DB] bg-white text-[#2C312E] hover:bg-[#F2EFEB] disabled:opacity-50">
                        <Undo2 size={13} /> {busy === a.id ? "Undoing…" : "Undo"}
                      </button>
                    ) : a.undone_at ? <span className="text-[11px] text-[#9AA09B]">Undone</span> : null}
                  </td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      {!loading && items.length > 0 && (
        <div className="mt-3 flex items-center justify-between text-sm text-[#6B726C]">
          <span>Showing {items.length.toLocaleString()} of {total.toLocaleString()}</span>
          {items.length < total && <button onClick={more} className="pill-btn px-5 py-2 border border-[#E5E1DB] bg-white">Show more</button>}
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

  const restore = async (it) => {
    try {
      const { data } = await api.post(`/trash/${it.id}/restore`);
      toast.success(`${it.medicine_name} is back${data.date ? ` (on ${data.date})` : ""}`);
      setItems((p) => p.filter((x) => x.id !== it.id));
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };

  const shown = (items || []).filter((it) => smartMatch(it.medicine_name, q));
  return (
    <>
      <p className="text-sm text-[#6B726C] mb-3">Deleted items stay here for 30 days. Bring one back if it was deleted by mistake.</p>
      <div className="relative max-w-md mb-4">
        <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-[#6B726C]" />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search medicine…" data-testid="trash-search"
          className="w-full pl-11 pr-4 py-2.5 rounded-full bg-white border border-[#E5E1DB] focus:outline-none" />
      </div>
      <div className="bg-white rounded-2xl border border-[#E5E1DB] overflow-x-auto">
        <table className="w-full text-sm" data-testid="trash-table">
          <thead className="bg-[#F2EFEB] text-left text-xs uppercase tracking-wider text-[#6B726C]">
            <tr><th className="px-4 py-3">Medicine</th><th className="px-4 py-3">Left</th><th className="px-4 py-3">Noted</th>
              <th className="px-4 py-3">Deleted</th><th className="px-4 py-3"></th></tr>
          </thead>
          <tbody>
            {items === null ? <tr><td colSpan={5} className="px-4 py-10 text-center text-[#6B726C]">Loading…</td></tr>
              : shown.length === 0 ? <tr><td colSpan={5} className="px-4 py-10 text-center text-[#6B726C]">The trash is empty.</td></tr>
              : shown.map((it) => (
                <tr key={it.id} className="border-t border-[#E5E1DB] align-top">
                  <td className="px-4 py-2.5">
                    <div className="font-medium text-[#2C312E]">
                      {it.urgent && urgentOn ? <AlertTriangle size={13} className="inline text-[#B04A3A] mr-1 -mt-0.5" /> : null}{it.medicine_name}
                    </div>
                    {it.category && <div className="mt-1"><CategoryBadge id={it.category} /></div>}
                  </td>
                  <td className="px-4 py-2.5">{it.quantity || "—"}</td>
                  <td className="px-4 py-2.5 text-[#6B726C] whitespace-nowrap">{it.date}{it.added_by_name ? ` · ${it.added_by_name}` : ""}</td>
                  <td className="px-4 py-2.5 text-[#6B726C] whitespace-nowrap">{when(it.deleted_at)}{it.deleted_by ? ` · ${it.deleted_by}` : ""}</td>
                  <td className="px-4 py-2.5 text-right">
                    <button onClick={() => restore(it)} data-testid={`restore-${it.id}`}
                      className="pill-btn inline-flex items-center gap-1.5 px-4 py-1.5 text-xs bg-[#4A5D4E] text-white hover:bg-[#3D4D40]">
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
        <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">Records</div>
        <h1 className="font-serif text-4xl md:text-5xl mt-1 text-[#2C312E]">Activity & trash</h1>
        <p className="mt-2 text-[#6B726C] text-sm">Who changed what — tap Undo on any change made by mistake (last 30 days) — and deleted items you can bring back.</p>
        <div className="flex gap-2 mt-6 mb-5">
          {[["activity", "Activity", ListChecks], ["trash", "Trash", Trash2]].map(([k, label, Icon]) => (
            <button key={k} data-testid={`tab-${k}`} onClick={() => setTab(k)}
              className={`pill-btn inline-flex items-center gap-2 px-5 py-2 text-sm border ${tab === k ? "bg-[#4A5D4E] text-white border-[#4A5D4E]" : "bg-white border-[#E5E1DB]"}`}>
              <Icon size={15} /> {label}
            </button>
          ))}
        </div>
        {tab === "activity" ? <ActivityList /> : <Trash />}
      </div>
    </AppShell>
  );
}

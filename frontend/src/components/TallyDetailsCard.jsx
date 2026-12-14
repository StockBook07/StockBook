import React, { useCallback, useEffect, useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { saveDownload } from "../lib/device";

const FIELDS = [["mrp", "MRP"], ["pack", "Packing"], ["company", "Manufacturer"]];
const FIELD_NAME = Object.fromEntries(FIELDS);
const MODE_NAME = { fill: "Fill missing information", refresh: "Refresh Tally-managed fields", full: "Full refresh" };
const ACTIONS = [
  ["update", "Will change"], ["conflict", "Conflicts"], ["keep", "Kept (has a value)"], ["invalid", "Not usable"], ["ambiguous", "Unclear match"],
];
const COMPANY_FROM = [
  ["auto", "Automatic: only a manufacturer field in Tally, or your mapping below"],
  ["field", "Only a manufacturer field in Tally"],
  ["group", "From the stock group (generic groups like “Tablets” are skipped)"],
  ["category", "From the stock category (generic ones are skipped)"],
  ["mapping", "Only from my mapping below"],
  ["off", "Don't take the manufacturer from Tally"],
];
const SOURCE = {
  "tally-mrp": "Tally MRP", "tally-field": "Tally packing field", "tally-units": "Tally units", "tally-desc": "Tally description",
  "tally-name": "Item name", "tally-custom": "Your Tally field", group: "Stock group", category: "Stock category", mapping: "Your mapping",
};
const when = (s) => {
  if (!s) return "—";
  try { return new Date(s).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); } catch { return s; }
};
const box = "rounded-2xl border border-[#D9E6E3] p-4";
const btn = "pill-btn px-4 py-2 text-sm border border-[#0F766E] text-[#0F766E] disabled:opacity-50";
const btnMain = "pill-btn px-4 py-2 text-sm bg-[#0F766E] text-white disabled:opacity-50";

/** Settings → Tally: packing, MRP and manufacturer. A sync looks after values Tally gave; existing items are filled
 *  only by a preview the admin checks and applies (after a backup), and an applied update can be rolled back. */
export default function TallyDetailsCard({ tally, onChange, onSyncNow, syncBusy }) {
  const d = tally?.tally_details;
  const [fields, setFields] = useState(["mrp", "pack"]);
  const [run, setRun] = useState(null);
  const [tab, setTab] = useState("update");
  const [rows, setRows] = useState({ total: 0, rows: [] });
  const [busy, setBusy] = useState(false);
  const [review, setReview] = useState(null);
  const [map, setMap] = useState(null);
  const [disc, setDisc] = useState(undefined);
  const [cfg, setCfg] = useState({ pack: "", maker: "" });
  useEffect(() => { setCfg({ pack: tally?.tally_pack_field || "", maker: tally?.tally_maker_field || "" }); },
    [tally?.tally_pack_field, tally?.tally_maker_field]);

  const loadRows = useCallback(async (id, action) => {
    try { const { data } = await api.get(`/tally/runs/${id}/rows`, { params: { action, limit: 200 } }); setRows(data); } catch { /* shown elsewhere */ }
  }, []);
  const openRun = useCallback(async (id) => {
    const { data } = await api.get(`/tally/runs/${id}`);
    setRun(data);
    return data;
  }, []);
  useEffect(() => { if (run?.id) loadRows(run.id, tab); }, [run?.id, tab, loadRows]);
  // While an update is being applied, show its progress
  useEffect(() => {
    if (run?.status !== "applying") return undefined;
    const t = setInterval(async () => {
      try {
        const r = await openRun(run.id);
        if (r.status !== "applying") { onChange?.(); loadRows(r.id, tab); toast.success("Update finished"); }
      } catch { /* keep trying */ }
    }, 2000);
    return () => clearInterval(t);
  }, [run?.status, run?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!d) return null;
  const err = (e) => toast.error(formatApiError(e.response?.data?.detail));
  const toggleField = (f) => setFields((x) => (x.includes(f) ? x.filter((y) => y !== f) : [...x, f]));

  const makePreview = async (mode) => {
    if (!fields.length) { toast.error("Tick MRP, Packing or Manufacturer first"); return; }
    setBusy(true);
    try {
      const { data } = await api.post("/tally/runs/preview", { mode, fields });
      setRun(data);
      setTab(data.actions?.update ? "update" : data.actions?.conflict ? "conflict" : "keep");
      toast.success("Preview ready — nothing has changed yet");
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  const choose = async (body) => {
    try {
      const { data } = await api.post(`/tally/runs/${run.id}/choose`, body);
      setRun(data);
      loadRows(run.id, tab);
    } catch (e) { err(e); }
  };
  const applyRun = async () => {
    let confirm = "";
    if (run.mode === "full") {
      confirm = window.prompt(`Full refresh: Tally's values replace ${run.chosen} values in Stockbook (old MRPs stay in each item's MRP history).\n\nA backup is made first, and you can roll it back.\n\nType REFRESH to go ahead.`) || "";
      if (confirm.trim().toUpperCase() !== "REFRESH") return;
    } else if (!window.confirm(`Change ${run.chosen} values now?\n\nA backup of the shop is made first. You can roll this update back later.`)) return;
    setBusy(true);
    try {
      const { data } = await api.post(`/tally/runs/${run.id}/apply`, { confirm });
      setRun(data);
      toast.success("Updating in the background…");
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  const report = async (id) => {
    try {
      const { data } = await api.get(`/tally/runs/${id}/report.csv`, { responseType: "blob" });
      await saveDownload(data, `tally-update-${id}.csv`, "text/csv");
    } catch (e) { err(e); }
  };
  const rollback = async (r) => {
    const pick = window.prompt(`Roll back update ${r.id}?\n\nOnly values still as the update left them go back; anything changed since stays.\n\nWhich fields? Type: mrp, pack, company (or all)`, "all");
    if (!pick) return;
    const want = pick.trim().toLowerCase() === "all" ? ["mrp", "pack", "company"] : pick.toLowerCase().split(/[\s,]+/).filter((f) => FIELD_NAME[f]);
    if (!want.length) return;
    try {
      const { data } = await api.post(`/tally/runs/${r.id}/rollback`, { fields: want });
      toast.success(`${data.rolled_back} values put back, ${data.kept} kept (changed since)`);
      onChange?.();
      if (run?.id === r.id) setRun(data.run);
    } catch (e) { err(e); }
  };
  const retry = async (r) => {
    try { const { data } = await api.post(`/tally/runs/${r.id}/retry`); setRun(data); toast.success("Trying the failed ones again"); } catch (e) { err(e); }
  };
  const saveCfg = async (body) => {
    try { await api.put("/tally/details/settings", body); onChange?.(); toast.success("Saved"); } catch (e) { err(e); }
  };
  const loadReview = async () => { try { const { data } = await api.get("/tally/review"); setReview(data); } catch (e) { err(e); } };
  const resolve = async (id, action, medicine_id = "") => {
    try { await api.post(`/tally/review/${id}`, { action, medicine_id }); loadReview(); onChange?.(); } catch (e) { err(e); }
  };
  const loadMap = async () => { try { const { data } = await api.get("/tally/company-map"); setMap(data); } catch (e) { err(e); } };
  const setMapping = async (kind, value, company) => {
    try { const { data } = await api.put("/tally/company-map", { kind, value, company }); setMap(data); } catch (e) { err(e); }
  };
  const loadDisc = async () => { try { const { data } = await api.get("/tally/discovery"); setDisc(data); } catch (e) { err(e); } };
  const askDisc = async () => {
    try {
      await api.post("/tally/discovery/request");
      toast.success("Asked the shop computer. It reads about 25 items (it changes nothing in Tally). Check back in a few minutes.");
    } catch (e) { err(e); }
  };

  const conn = tally.tally_connector || {};
  const progress = run?.status === "applying" ? `${run.progress || 0} of ${run.chosen}` : "";
  return (
    <div className={`mt-5 ${box} text-sm text-[#3E4F4C]`} data-testid="tally-details">
      <div className="font-medium text-[#1A2E2C]">Packing, MRP and manufacturer from Tally</div>
      <div className="text-xs text-[#5B6F6B] mt-1">
        Each sync fills new items that Tally adds and keeps values that came from Tally up to date. A value typed in
        Stockbook is never changed by a sync. Your existing items are filled only when you make a preview and apply it.
      </div>

      <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mt-3 text-xs" data-testid="tally-details-counts">
        <Stat label="Items in Tally" value={d.tally_items} />
        {FIELDS.map(([f, name]) => <Stat key={f} label={`${name}: have / missing`} value={`${d.with[f]} / ${d.missing[f]}`} />)}
        <Stat label="Changed in Stockbook (kept)" value={d.manual_overrides} />
        <Stat label="To review" value={d.review_open} />
        <Stat label="Last sync" value={tally.tally_last_run ? `${when(tally.tally_last_run)} · ${tally.tally_last_ok === "1" ? "worked" : "failed"}` : "—"} />
        <Stat label="Last failure" value={tally.tally_last_fail_at ? when(tally.tally_last_fail_at) : "—"} title={tally.tally_last_fail} />
      </div>
      {d.last_sync && (
        <div className="text-xs text-[#5B6F6B] mt-2">
          Last sync: {d.last_sync.matched} matched, MRP {d.last_sync.mrp_set} · packing {d.last_sync.pack_set} · manufacturer {d.last_sync.company_set} updated,
          {" "}{d.last_sync.waiting_fill} waiting for “Fill missing”, {d.last_sync.manual_kept} kept as typed in Stockbook.
        </div>
      )}
      <div className="text-xs text-[#5B6F6B] mt-1" data-testid="tally-connector-version">
        Shop computer connector: {conn.running ? `version ${conn.running}` : "not seen yet"}
        {conn.offered && conn.running && conn.running !== conn.offered ? ` (approved version: ${conn.offered})` : ""}
        {Number(conn.running || 0) < 5 ? " · needs version 5 for packing/MRP details" : ""}
      </div>
      {onSyncNow && (
        <button data-testid="tally-details-sync" onClick={onSyncNow} disabled={syncBusy} className={`${btn} mt-3`}>Sync now</button>
      )}

      <div className="mt-4 font-medium text-[#1A2E2C]">Update existing items</div>
      <div className="flex flex-wrap gap-3 mt-2">
        {FIELDS.map(([f, name]) => (
          <label key={f} className="inline-flex items-center gap-1.5">
            <input type="checkbox" data-testid={`tally-field-${f}`} checked={fields.includes(f)} onChange={() => toggleField(f)} /> {name}
          </label>
        ))}
      </div>
      <div className="flex flex-wrap gap-2 mt-2">
        <button data-testid="tally-preview-fill" onClick={() => makePreview("fill")} disabled={busy} className={btnMain}>Fill missing information</button>
        <button data-testid="tally-preview-refresh" onClick={() => makePreview("refresh")} disabled={busy} className={btn}>Refresh Tally-managed fields</button>
        <button data-testid="tally-preview-full" onClick={() => makePreview("full")} disabled={busy} className={btn}>Preview full refresh</button>
      </div>
      <div className="text-xs text-[#5B6F6B] mt-1">Each button only makes a preview. Nothing changes until you press Apply.</div>

      {run && (
        <div className={`mt-3 ${box} bg-[#F5FAF9]`} data-testid="tally-run">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="font-medium text-[#1A2E2C]">
              {MODE_NAME[run.mode]} · {run.fields.map((f) => FIELD_NAME[f]).join(", ")} · <span data-testid="tally-run-status">{run.status}</span>
              {progress && <span className="ml-2 text-[#0F766E]" data-testid="tally-run-progress">{progress}</span>}
            </div>
            <button onClick={() => setRun(null)} className="text-xs underline">Close</button>
          </div>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mt-2 text-xs">
            <Stat label="Tally items" value={run.counts.tally_items} />
            <Stat label="Matched" value={run.counts.matched} />
            <Stat label="Not in Stockbook" value={run.counts.new} />
            <Stat label="Unclear matches" value={run.counts.ambiguous} />
            {run.fields.map((f) => <Stat key={f} label={`${FIELD_NAME[f]}: missing / will fill`} value={`${run.counts[`missing_${f}`]} / ${run.counts[`update_${f}`]}`} />)}
            <Stat label="Kept (typed in Stockbook)" value={run.counts.manual_kept} />
            <Stat label="Conflicts" value={run.counts.conflicts} />
            <Stat label="Not usable from Tally" value={run.counts.invalid} />
            <Stat label="Already the same" value={run.counts.unchanged_records} />
          </div>
          <div className="flex flex-wrap gap-1 mt-3">
            {ACTIONS.map(([a, name]) => (
              <button key={a} data-testid={`tally-run-tab-${a}`} onClick={() => setTab(a)}
                className={`px-3 py-1 rounded-full text-xs border ${tab === a ? "bg-[#0F766E] text-white border-[#0F766E]" : "border-[#D9E6E3]"}`}>
                {name} ({run.actions?.[a] || 0})
              </button>
            ))}
          </div>
          {run.status === "preview" && tab === "conflict" && (run.actions?.conflict || 0) > 0 && (
            <div className="flex gap-2 mt-2 text-xs">
              <button className="underline" onClick={() => choose({ action: "conflict", include: true })}>Include all conflicts</button>
              <button className="underline" onClick={() => choose({ action: "conflict", include: false })}>Leave all out</button>
            </div>
          )}
          <div className="overflow-x-auto mt-2 max-h-80 overflow-y-auto">
            <table className="w-full text-xs" data-testid="tally-run-rows">
              <thead><tr className="text-left text-[#5B6F6B]">
                <th className="py-1 pr-2">Use</th><th className="pr-2">Medicine</th><th className="pr-2">Field</th>
                <th className="pr-2">Now</th><th className="pr-2">From Tally</th><th className="pr-2">Source</th><th>Note</th>
              </tr></thead>
              <tbody>
                {rows.rows.map((r) => {
                  const can = run.status === "preview" && (r.action === "update" || r.action === "conflict");
                  return (
                    <tr key={r.id} className="border-t border-[#E8F0EE] align-top">
                      <td className="py-1 pr-2">
                        <input type="checkbox" checked={!r.excluded} disabled={!can} data-testid={`tally-row-${r.id}`}
                          onChange={() => choose({ row_ids: [r.id], include: !!r.excluded })} />
                      </td>
                      <td className="pr-2">{r.med_name || r.tally_name}{r.tally_name && r.med_name && r.tally_name !== r.med_name ? <div className="text-[#5B6F6B]">Tally: {r.tally_name}</div> : null}</td>
                      <td className="pr-2">{FIELD_NAME[r.field] || ""}</td>
                      <td className="pr-2">{r.old || <span className="text-[#9AAFAB]">empty</span>}</td>
                      <td className="pr-2 font-medium">{r.new || "—"}</td>
                      <td className="pr-2">{SOURCE[r.source] || r.source}</td>
                      <td>{r.note}{r.state ? ` · ${r.state}` : ""}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            {rows.total > rows.rows.length && <div className="text-xs text-[#5B6F6B] mt-1">Showing {rows.rows.length} of {rows.total}. Download the report for all.</div>}
          </div>
          <div className="flex flex-wrap gap-2 mt-3">
            <button onClick={() => report(run.id)} className={btn} data-testid="tally-run-report">Download report</button>
            {run.status === "preview" && (
              <button onClick={applyRun} disabled={busy || !run.chosen} className={btnMain} data-testid="tally-run-apply">
                Apply {run.chosen} changes
              </button>
            )}
          </div>
        </div>
      )}

      {d.runs?.length > 0 && (
        <div className="mt-4">
          <div className="font-medium text-[#1A2E2C]">Recent updates</div>
          <ul className="mt-1 space-y-1 text-xs">
            {d.runs.filter((r) => r.status !== "cancelled").map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-2" data-testid={`tally-runs-${r.id}`}>
                <span>{when(r.created_at)} · {MODE_NAME[r.mode]} · {r.fields.map((f) => FIELD_NAME[f]).join(", ")} · {r.status}
                  {r.states?.applied ? ` · ${r.states.applied} changed` : ""}{r.states?.error ? ` · ${r.states.error} failed` : ""}</span>
                <button className="underline" onClick={() => openRun(r.id)}>Open</button>
                {r.can_roll_back && <button className="underline text-[#B04A3A]" onClick={() => rollback(r)} data-testid={`tally-rollback-${r.id}`}>Roll back</button>}
                {r.status === "applied" && r.states?.error > 0 && <button className="underline" onClick={() => retry(r)}>Retry failed</button>}
              </li>
            ))}
          </ul>
        </div>
      )}

      <details className="mt-4" onToggle={(e) => e.target.open && review === null && loadReview()}>
        <summary className="cursor-pointer font-medium text-[#1A2E2C]" data-testid="tally-review-open">Review conflicts and unclear matches ({d.review_open})</summary>
        <ul className="mt-2 space-y-2 text-xs">
          {(review || []).map((x) => (
            <li key={x.id} className="rounded-xl border border-[#E8F0EE] p-2">
              {x.kind === "renamed" ? (
                <>
                  <div>Renamed in Tally: <b>{x.tally_name}</b> ({x.detail})</div>
                  <div className="flex gap-3 mt-1">
                    <button className="underline" onClick={() => resolve(x.id, "rename")}>Use Tally's name in Stockbook</button>
                    <button className="underline" onClick={() => resolve(x.id, "ignore")}>Keep Stockbook's name</button>
                  </div>
                </>
              ) : (
                <>
                  <div>Tally item <b>{x.tally_name}</b> matches more than one medicine. Which one is it?</div>
                  <div className="flex flex-wrap gap-2 mt-1">
                    {(x.candidates || []).map((m) => (
                      <button key={m.id} className="underline" onClick={() => resolve(x.id, "link", m.id)}>
                        {m.name}{m.company ? ` (${m.company})` : ""}{m.pack ? ` · ${m.pack}` : ""}
                      </button>
                    ))}
                    <button className="underline text-[#5B6F6B]" onClick={() => resolve(x.id, "ignore")}>Not sure — leave it</button>
                  </div>
                </>
              )}
            </li>
          ))}
          {review && !review.length && <li className="text-[#5B6F6B]">Nothing to review.</li>}
        </ul>
      </details>

      <details className="mt-3">
        <summary className="cursor-pointer font-medium text-[#1A2E2C]">Where the manufacturer and packing come from</summary>
        <label className="block mt-2">
          <span className="block text-xs uppercase tracking-wider text-[#5B6F6B] mb-1">Manufacturer</span>
          <select data-testid="tally-company-from" value={tally.tally_company_from || "auto"}
            onChange={(e) => saveCfg({ company_from: e.target.value })}
            className="w-full md:w-[30rem] rounded-xl border border-[#D9E6E3] px-3 py-2 bg-white">
            {COMPANY_FROM.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
          </select>
          <span className="block text-xs text-[#5B6F6B] mt-1">Distributors (your suppliers) and your own Tally company are never used as a manufacturer.</span>
        </label>
        <div className="grid md:grid-cols-2 gap-2 mt-2">
          <label className="text-xs">Your own Tally field for packing (optional)
            <input value={cfg.pack} onChange={(e) => setCfg({ ...cfg, pack: e.target.value })} placeholder="e.g. PACKING"
              className="mt-1 w-full rounded-xl border border-[#D9E6E3] px-3 py-2" data-testid="tally-pack-field" />
          </label>
          <label className="text-xs">Your own Tally field for manufacturer (optional)
            <input value={cfg.maker} onChange={(e) => setCfg({ ...cfg, maker: e.target.value })} placeholder="e.g. MANUFACTURER"
              className="mt-1 w-full rounded-xl border border-[#D9E6E3] px-3 py-2" data-testid="tally-maker-field" />
          </label>
        </div>
        <button className={`${btn} mt-2`} onClick={() => saveCfg({ pack_field: cfg.pack, maker_field: cfg.maker })}>Save fields</button>
        <div className="mt-3">
          <button className="underline text-xs" onClick={loadMap} data-testid="tally-map-open">Show stock groups and categories</button>
          {map && ["group", "category"].map((kind) => (
            <div key={kind} className="mt-2">
              <div className="text-xs uppercase tracking-wider text-[#5B6F6B]">{kind === "group" ? "Stock groups" : "Stock categories"}</div>
              <ul className="text-xs space-y-1 mt-1 max-h-60 overflow-y-auto">
                {map[kind].map((g) => (
                  <MapRow key={g.value} g={g} onSet={(company) => setMapping(kind, g.value, company)} />
                ))}
                {!map[kind].length && <li className="text-[#5B6F6B]">None yet</li>}
              </ul>
            </div>
          ))}
        </div>
      </details>

      <details className="mt-3" onToggle={(e) => e.target.open && disc === undefined && loadDisc()}>
        <summary className="cursor-pointer font-medium text-[#1A2E2C]">Check which fields your Tally has</summary>
        <div className="text-xs text-[#5B6F6B] mt-1">The shop computer reads about 25 items from Tally (read only) and keeps a copy on that computer. Stockbook keeps only this short list.</div>
        <button className={`${btn} mt-2`} onClick={askDisc} data-testid="tally-discover">Check now</button>
        {disc && (
          <div className="mt-2 text-xs" data-testid="tally-discovery">
            <div className="text-[#5B6F6B]">Checked {when(disc.at)} · {disc.items_read} items</div>
            <ul className="mt-1 grid md:grid-cols-2 gap-x-4">
              {disc.fields.map((f) => (
                <li key={f.field}>{f.found ? "✓" : "—"} {f.field}{f.tags[0] ? `: ${f.tags[0].example}` : " (not found)"}</li>
              ))}
            </ul>
            {disc.custom_fields?.length > 0 && <div className="mt-1">Your own fields: {disc.custom_fields.map((c) => c.tag.split("/").pop()).join(", ")}</div>}
            <div className="text-[#5B6F6B] mt-1">{disc.note}</div>
          </div>
        )}
      </details>
    </div>
  );
}

function Stat({ label, value, title }) {
  return (
    <div className="rounded-xl bg-white border border-[#E8F0EE] px-2 py-1.5" title={title}>
      <div className="text-[#5B6F6B]">{label}</div>
      <div className="font-medium text-[#1A2E2C]">{value ?? "—"}</div>
    </div>
  );
}

function MapRow({ g, onSet }) {
  const [v, setV] = useState(g.company || "");
  return (
    <li className="flex flex-wrap items-center gap-2">
      <span className="min-w-[8rem]">{g.value} <span className="text-[#9AAFAB]">({g.items})</span></span>
      {g.mapped && g.company === "" ? <span className="text-[#5B6F6B]">not a manufacturer</span> : null}
      <input value={v} onChange={(e) => setV(e.target.value)} placeholder={g.looks_generic ? "looks like a kind of medicine" : "manufacturer"}
        className="rounded-lg border border-[#D9E6E3] px-2 py-1" />
      <button className="underline" onClick={() => onSet(v)}>Save</button>
      <button className="underline text-[#5B6F6B]" onClick={() => onSet("")}>Not a manufacturer</button>
      {g.mapped && <button className="underline text-[#5B6F6B]" onClick={() => onSet(null)}>Forget</button>}
    </li>
  );
}

import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import Sheet from "./Sheet";
import { api, formatApiError } from "../lib/api";
import { saveDownload } from "../lib/device";

const KINDS = { pdf: "PDF", docx: "Word", print: "Printed list" };
const FILES = [["pdf", "PDF", "application/pdf"],
  ["docx", "Word", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
  ["xlsx", "Excel", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"]];
const time = (iso) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
const STATE = {
  on: (x) => ["text-[#0F766E]", `Works until ${time(x.ends_at)}`],
  ended: (x) => ["text-[#9A6B1F]", `Ended ${time(x.ends_at)}`],
  stopped: () => ["text-[#B42318]", "Stopped"],
};

/** QR codes of one return list ({ supplier, ids }) or of all lists ({ all: true }): open, extend or stop them. */
export default function ReturnLinksSheet({ list, onClose }) {
  const [links, setLinks] = useState(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(null);
  const [find, setFind] = useState("");
  useEffect(() => {
    setLinks(null); setFailed(false); setFind("");
    if (!list) return undefined;
    let here = true;
    api.post("/returns/links", list.all ? {} : { ids: list.ids }).then((r) => { if (here) setLinks(r.data); })
      .catch((err) => { if (here) { setFailed(true); toast.error(formatApiError(err.response?.data?.detail)); } });
    return () => { here = false; };
  }, [list]);

  const run = async (link, job) => {
    setBusy(link.id);
    try { await job(`/returns/links/${encodeURIComponent(link.id)}`); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail) || "Something went wrong. Please try again."); }
    finally { setBusy(null); }
  };
  const put = (data) => setLinks((p) => p && p.map((x) => (x.id === data.id ? data : x)));
  const extend = (link, days) => run(link, async (url) => {
    const { data } = await api.post(`${url}/extend`, { days });
    put(data); toast.success(`QR code works until ${time(data.ends_at)}`);
  });
  const stop = (link) => run(link, async (url) => { put((await api.delete(url)).data); toast.success("QR code stopped"); });
  const openFile = (link, [kind, , mime]) => run(link, async (url) => {
    const { data } = await api.get(`${url}/${kind}`, { responseType: "blob" });
    await saveDownload(data, `return-list-${(link.supplier || "").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-|-$/g, "") || "list"}.${kind}`, mime);
  });

  const shown = (links || []).filter((x) => (x.supplier || "").toLowerCase().includes(find.trim().toLowerCase()));
  const btn = "pill-btn px-3 py-1.5 text-xs border bg-white disabled:opacity-60";
  return (
    <Sheet open={!!list} onClose={onClose} title={list?.all ? "All QR codes" : `QR codes for ${list?.supplier || ""}`} testid="return-links-sheet">
      <p className="text-sm text-[#5B6F6B] -mt-2">A supplier can save a list by scanning its QR code for 1 week, with no login. You can give more time or stop it.
        You can always open the list here, also after it has ended.</p>
      {links?.length > 6 && (
        <input value={find} onChange={(e) => setFind(e.target.value)} placeholder="Find a supplier…" aria-label="Find a supplier" data-testid="return-links-find"
          className="mt-3 w-full px-4 py-2.5 rounded-xl bg-white border border-[#D9E6E3] text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40" />
      )}
      {links === null ? <p className="mt-4 text-sm text-[#5B6F6B]">{failed ? "Couldn't load the QR codes. Close this and try again." : "Loading…"}</p>
        : shown.length === 0 ? <p className="mt-4 text-sm text-[#1A2E2C]" data-testid="return-links-none">{links.length ? "No supplier matches." : "No QR codes yet. Switch the QR code on for a list, then print it or export it as PDF or Word."}</p>
          : (
            <ul className="mt-4 space-y-2">
              {shown.map((x) => {
                const [color, text] = STATE[x.state](x);
                return (
                  <li key={x.id} className="rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] px-4 py-3" data-testid="return-link">
                    {list.all && <div className="font-semibold text-[#1A2E2C] [overflow-wrap:anywhere]">{x.supplier || "No supplier"}</div>}
                    <div className={`text-sm text-[#1A2E2C] ${list.all ? "" : "font-semibold"}`}>{KINDS[x.kind]} · {x.items} item{x.items === 1 ? "" : "s"}</div>
                    <div className={`text-xs font-semibold ${color}`} data-testid="return-link-state">{text}</div>
                    <div className="text-xs text-[#5B6F6B]">Made {time(x.created_at)} · {x.opened_at ? `last scanned ${time(x.opened_at)}` : "not scanned yet"}</div>
                    <div className="mt-2 flex flex-wrap items-center gap-1.5">
                      <span className="text-xs text-[#5B6F6B] w-12">Open</span>
                      {FILES.map((f) => (
                        <button key={f[0]} type="button" disabled={busy === x.id} onClick={() => openFile(x, f)} data-testid={`return-link-open-${f[0]}`} className={`${btn} border-[#D9E6E3] text-[#1A2E2C]`}>{f[1]}</button>
                      ))}
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                      <span className="text-xs text-[#5B6F6B] w-12">Extend</span>
                      {[[7, "+1 week"], [30, "+1 month"]].map(([days, label]) => (
                        <button key={days} type="button" disabled={busy === x.id} onClick={() => extend(x, days)} data-testid={`return-link-extend-${days}`} className={`${btn} border-[#B7DAD4] text-[#0F766E]`}>{label}</button>
                      ))}
                      {x.state === "on" && <button type="button" disabled={busy === x.id} onClick={() => stop(x)} data-testid="return-link-stop" className={`${btn} ml-auto border-[#E5C4BC] text-[#B42318]`}>Stop</button>}
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
    </Sheet>
  );
}

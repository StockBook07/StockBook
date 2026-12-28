import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import Sheet from "./Sheet";
import { api, formatApiError } from "../lib/api";

const KINDS = { pdf: "PDF", docx: "Word", print: "Printed list" };
const day = (iso) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
const time = (iso) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });

/** The QR codes given out with one return list: when each was made and last opened, and Stop. */
export default function ReturnLinksSheet({ list, onClose }) {
  const [links, setLinks] = useState(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(null);
  useEffect(() => {
    setLinks(null); setFailed(false);
    if (!list) return undefined;
    let here = true;
    api.post("/returns/links", { ids: list.ids }).then((r) => { if (here) setLinks(r.data); })
      .catch((err) => { if (here) { setFailed(true); toast.error(formatApiError(err.response?.data?.detail)); } });
    return () => { here = false; };
  }, [list]);

  const stop = async (link) => {
    setBusy(link.id);
    try {
      await api.delete(`/returns/links/${encodeURIComponent(link.id)}`);
      setLinks((p) => p && p.filter((x) => x.id !== link.id));
      toast.success("QR code stopped");
    } catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
    finally { setBusy(null); }
  };

  return (
    <Sheet open={!!list} onClose={onClose} title={`QR links for ${list?.supplier || ""}`} testid="return-links-sheet">
      <p className="text-sm text-[#5B6F6B] -mt-2">Anyone with the paper or file can scan its QR code and open that list, with no login.
        They see only what is printed on it. Stopping a code can&apos;t be undone; print or export again for a new one.</p>
      {links === null ? <p className="mt-4 text-sm text-[#5B6F6B]">{failed ? "Couldn't load the QR links. Close this and try again." : "Loading…"}</p>
        : links.length === 0 ? <p className="mt-4 text-sm text-[#1A2E2C]" data-testid="return-links-none">No working QR codes. Print this list, or export it as PDF or Word, to make one.</p>
          : (
            <ul className="mt-4 space-y-2">
              {links.map((x) => (
                <li key={x.id} className="flex items-center gap-3 rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] px-4 py-3" data-testid="return-link">
                  <div className="min-w-0 flex-1 text-sm">
                    <div className="font-semibold text-[#1A2E2C]">{KINDS[x.kind]} · {x.items} item{x.items === 1 ? "" : "s"}</div>
                    <div className="text-xs text-[#5B6F6B]">Made {time(x.created_at)} · works until {day(x.ends_at)}</div>
                    <div className="text-xs text-[#0F766E]">{x.opened_at ? `Last opened ${time(x.opened_at)}` : "Not opened yet"}</div>
                  </div>
                  <button type="button" disabled={busy === x.id} onClick={() => stop(x)} data-testid="return-link-stop"
                    className="pill-btn px-4 py-2 text-sm border border-[#E5C4BC] text-[#B42318] bg-white disabled:opacity-60">Stop</button>
                </li>
              ))}
            </ul>
          )}
    </Sheet>
  );
}

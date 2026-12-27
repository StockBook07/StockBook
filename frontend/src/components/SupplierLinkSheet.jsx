import React, { useEffect, useState } from "react";
import { toast } from "sonner";
import { Copy, Link2, MessageCircle, RefreshCw } from "lucide-react";
import Sheet from "./Sheet";
import { api, formatApiError } from "../lib/api";
import { whatsappUrl, openExternal } from "../lib/device";
import { copyText } from "../lib/money";
import { askConfirm } from "./ConfirmDialog";
import { useDaily } from "../lib/daily";

const linkUrl = (token) => `${window.location.origin}/s/${token}`;

/** A supplier's own link: they open it on their phone (no login) and tick what they can bring. */
export default function SupplierLinkSheet({ supplier, phone, onClose }) {
  const [info, setInfo] = useState(null);
  const [busy, setBusy] = useState(false);
  const daily = useDaily();
  useEffect(() => {
    setInfo(null);
    if (supplier) api.get(`/supplier-links/${supplier.id}`).then((r) => setInfo(r.data)).catch(() => setInfo({ token: null }));
  }, [supplier]);

  const make = async (renew = false) => {
    if (renew && !(await askConfirm("Make a new link? The old link will stop working.", { yes: "Make new link" }))) return null;
    setBusy(true);
    try { const { data } = await api.post(`/supplier-links/${supplier.id}`, { renew }); setInfo(data); return data; }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); return null; }
    finally { setBusy(false); }
  };
  const turnOff = async () => {
    if (!(await askConfirm(`Turn off ${supplier.name}'s link? It will stop working.`, { yes: "Turn off" }))) return;
    try { setInfo((await api.delete(`/supplier-links/${supplier.id}`)).data); toast.success("Link turned off"); }
    catch (err) { toast.error(formatApiError(err.response?.data?.detail)); }
  };
  const message = (token) => `Hello ${supplier.name}, here is the list of medicines ${daily.shop_name || "we"} need${daily.shop_name ? "s" : ""} today. `
    + `Please open this link and tick what you can bring:\n${linkUrl(token)}`;
  const send = async () => {
    const d = info?.token ? info : await make(false);
    if (d?.token) openExternal(whatsappUrl(phone || "", message(d.token)));
  };
  const copy = async () => {
    try { await copyText(linkUrl(info.token)); toast.success("Link copied"); } catch { toast.error("Copy failed"); }
  };
  const btn = "pill-btn inline-flex items-center justify-center gap-2 px-4 py-2.5 text-sm";

  return (
    <Sheet open={!!supplier} onClose={onClose} title={`Link for ${supplier?.name || ""}`} testid="supplier-link-sheet">
      <p className="text-sm text-[#5B6F6B] -mt-2">Send this link to the supplier. They open it on their phone, with no login, see what you
        still need today and tick what they can bring. Their ticks show on your board as <b>Can bring</b>.</p>
      <p className="mt-2 text-xs text-[#5B6F6B]">They see only medicine names, company and quantity — no rates and nothing about other suppliers.</p>
      {info === null ? <p className="mt-4 text-sm text-[#5B6F6B]">Loading…</p> : (
        <div className="mt-4 space-y-3">
          {info.token && (
            <div className="rounded-2xl bg-[#F5FAF9] border border-[#D9E6E3] p-3 text-sm break-all" data-testid="supplier-link-url">
              <Link2 size={14} className="inline mr-1 text-[#0F766E]" />{linkUrl(info.token)}
              <div className="mt-1 text-xs text-[#5B6F6B]">{info.opened_at ? `Last opened ${new Date(info.opened_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}` : "Not opened yet"}</div>
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" disabled={busy} onClick={send} data-testid="supplier-link-whatsapp" className={`${btn} bg-[#1F8F4E] text-white`}>
              <MessageCircle size={16} /> Send on WhatsApp
            </button>
            {info.token ? (
              <button type="button" onClick={copy} data-testid="supplier-link-copy" className={`${btn} border border-[#D9E6E3]`}><Copy size={16} /> Copy link</button>
            ) : (
              <button type="button" disabled={busy} onClick={() => make(false)} data-testid="supplier-link-make" className={`${btn} border border-[#D9E6E3]`}><Link2 size={16} /> Make link</button>
            )}
          </div>
          {!phone && <p className="text-xs text-[#5B6F6B]">Tip: add this supplier's WhatsApp number in the Supplier Database to send it straight to them.</p>}
          {info.token && (
            <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 text-sm">
              <button type="button" onClick={() => make(true)} data-testid="supplier-link-renew" className="inline-flex items-center gap-1 text-[#0F766E] underline"><RefreshCw size={13} /> Make a new link</button>
              <button type="button" onClick={turnOff} data-testid="supplier-link-off" className="text-[#B42318] underline">Turn off</button>
            </div>
          )}
        </div>
      )}
    </Sheet>
  );
}

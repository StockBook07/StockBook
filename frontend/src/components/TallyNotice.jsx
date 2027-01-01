import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, PlugZap, X } from "lucide-react";
import { api } from "../lib/api";

const HIDDEN = "stockbook-tally-notice-hidden";
const HINT_HIDDEN = "stockbook-tally-hint-hidden";
const SETTINGS = "/admin/settings?find=tally connection";
const today = () => new Date().toDateString();
const lastGood = (h) => (h.last_good ? `Last full sync: ${new Date(h.last_good).toLocaleString()}.` : "No full sync yet.");

/** What is wrong with the Tally sync, and since when. Nothing when all is well. */
export function TallyHealth({ health }) {
  if (!health || health.ok) return null;
  return (
    <div role="status" data-testid="tally-health" className="mt-4 rounded-2xl border border-[#EBCFC7] bg-[#FBEFEC] p-4 text-sm text-[#B04A3A] flex items-start gap-2.5">
      <AlertTriangle size={17} className="shrink-0 mt-0.5" />
      <span><b>{health.text}</b> <span className="block text-xs mt-1">{lastGood(health)}</span></span>
    </div>
  );
}

/** The same on the home screen, for admins; can be hidden until tomorrow.
 *  A shop that never connected Tally sees where to do it instead, until that is closed for good. */
export default function TallyNotice({ className = "" }) {
  const [health, setHealth] = useState(null);
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(HIDDEN) === today(); } catch { return false; } });
  const [hint, setHint] = useState(false);
  useEffect(() => {
    if (hidden) return undefined;
    let gone = false;
    api.get("/tally/health").then(({ data }) => { 
      if (gone) return;
      setHealth(data?.health || null);
      try { setHint(data?.set_up === false && !localStorage.getItem(HINT_HIDDEN)); } catch { /* no hint */ }
    }).catch(() => { /* offline: say nothing */ });
    return () => { gone = true; };
  }, [hidden]);
  if (hint) {
    const close = () => { try { localStorage.setItem(HINT_HIDDEN, "1"); } catch { /* shows again next time */ } setHint(false); };
    return (
      <div data-testid="tally-hint" className={`rounded-2xl border border-[#D9E6E3] bg-[#F5FAF9] px-4 py-3 text-sm text-[#3E4F4C] flex items-start gap-2.5 ${className}`}>
        <PlugZap size={17} className="shrink-0 mt-0.5 text-[#0F766E]" />
        <span className="flex-1 min-w-0">
          <span className="block font-medium text-[#1A2E2C]">Do you use Tally?</span>
          <span>Stockbook can bring your medicines and purchase bills from it.</span>{" "}
          <Link to={SETTINGS} className="underline font-medium text-[#0F766E] whitespace-nowrap">Connect Tally</Link>
        </span>
        <button type="button" onClick={close} aria-label="Close" title="Close" data-testid="tally-hint-close"
          className="shrink-0 p-1.5 -m-1 rounded-full hover:bg-[#E6F2F0]"><X size={16} /></button>
      </div>
    );
  }
  if (hidden || !health || health.ok) return null;
  const hide = () => { try { localStorage.setItem(HIDDEN, today()); } catch { /* shows again next time */ } setHidden(true); };
  return (
    <div role="status" data-testid="tally-notice" className={`rounded-2xl border border-[#EBCFC7] bg-[#FBEFEC] px-4 py-3 text-sm text-[#B04A3A] flex items-start gap-2.5 ${className}`}>
      <AlertTriangle size={17} className="shrink-0 mt-0.5" />
      <span className="flex-1 min-w-0">
        {health.text} {lastGood(health)}{" "}
        <Link to={SETTINGS} className="underline font-medium whitespace-nowrap">Open Settings</Link>
      </span>
      <button type="button" onClick={hide} aria-label="Hide until tomorrow" title="Hide until tomorrow" data-testid="tally-notice-hide"
        className="shrink-0 p-1.5 -m-1 rounded-full hover:bg-[#F7E3DE]"><X size={16} /></button>
    </div>
  );
}

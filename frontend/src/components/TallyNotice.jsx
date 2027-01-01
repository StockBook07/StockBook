import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { AlertTriangle, X } from "lucide-react";
import { api } from "../lib/api";

const HIDDEN = "stockbook-tally-notice-hidden";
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

/** The same on the home screen, for admins; can be hidden until tomorrow. */
export default function TallyNotice({ className = "" }) {
  const [health, setHealth] = useState(null);
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(HIDDEN) === today(); } catch { return false; } });
  useEffect(() => {
    if (hidden) return undefined;
    let gone = false;
    api.get("/tally/health").then(({ data }) => { if (!gone) setHealth(data?.health || null); }).catch(() => { /* offline: say nothing */ });
    return () => { gone = true; };
  }, [hidden]);
  if (hidden || !health || health.ok) return null;
  const hide = () => { try { localStorage.setItem(HIDDEN, today()); } catch { /* shows again next time */ } setHidden(true); };
  return (
    <div role="status" data-testid="tally-notice" className={`rounded-2xl border border-[#EBCFC7] bg-[#FBEFEC] px-4 py-3 text-sm text-[#B04A3A] flex items-start gap-2.5 ${className}`}>
      <AlertTriangle size={17} className="shrink-0 mt-0.5" />
      <span className="flex-1 min-w-0">
        {health.text} {lastGood(health)}{" "}
        <Link to="/admin/settings" className="underline font-medium whitespace-nowrap">Open Settings</Link>
      </span>
      <button type="button" onClick={hide} aria-label="Hide until tomorrow" title="Hide until tomorrow" data-testid="tally-notice-hide"
        className="shrink-0 p-1.5 -m-1 rounded-full hover:bg-[#F7E3DE]"><X size={16} /></button>
    </div>
  );
}

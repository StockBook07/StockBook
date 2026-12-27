import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, ChevronRight, ListChecks, X } from "lucide-react";
import { api } from "../lib/api";
import { useDaily } from "../lib/daily";

const KEY = "stockbook-setup-hidden";
const installed = () =>
  !!window.StockbookAndroid || window.matchMedia?.("(display-mode: standalone)").matches || window.navigator.standalone === true;

/** First days: a short list of things to set up, ticked by itself as each is done. Hides when all done or closed. */
export default function SetupChecklist({ suppliers = [], className = "" }) {
  const daily = useDaily();
  const [hidden, setHidden] = useState(() => localStorage.getItem(KEY) === "1");
  const [team, setTeam] = useState(null);
  const [contact, setContact] = useState(null);
  useEffect(() => {
    if (hidden) return;
    api.get("/users").then((r) => setTeam(r.data.length)).catch(() => setTeam(99));
    api.get("/app-features").then((r) => setContact(r.data.contact || "")).catch(() => setContact("x"));
  }, [hidden]);
  if (hidden || team === null || contact === null) return null;

  const steps = [
    { id: "shop", done: !!(daily.shop_name || "").trim(), title: "Add your shop name", text: "It goes on your messages and at the top of the app.", to: "/admin/settings?find=shop name" },
    { id: "suppliers", done: suppliers.length > 0, title: "Add your suppliers", text: "So you can split the list and send each one their order.", to: "/admin/settings?find=supplier" },
    { id: "team", done: team > 1, title: "Make a login for your staff", text: "They note items from their own phone.", to: "/admin/settings?find=team" },
    { id: "app", done: installed(), title: "Put Stockbook on your phone", text: "Open it like any app, full screen.", to: "/admin/settings?find=android" },
    { id: "contact", done: !!contact.trim(), title: "Add a help contact", text: "Your name and phone for the Help page and brochure.", to: "/admin/settings?find=features" },
  ];
  const left = steps.filter((s) => !s.done).length;
  if (left === 0) return null;
  const close = () => { try { localStorage.setItem(KEY, "1"); } catch { /* full */ } setHidden(true); };

  return (
    <section className={`rounded-3xl border border-[#D9E6E3] bg-white p-4 sm:p-5 ${className}`} data-testid="setup-checklist">
      <div className="flex items-start gap-3">
        <span className="h-9 w-9 rounded-full bg-[#E6F2F0] text-[#0F766E] grid place-items-center shrink-0"><ListChecks size={18} /></span>
        <div className="flex-1 min-w-0">
          <h2 className="font-medium text-[#1A2E2C]">Get your shop ready</h2>
          <p className="text-xs text-[#5B6F6B]">{steps.length - left} of {steps.length} done</p>
        </div>
        <button type="button" onClick={close} aria-label="Hide setup list" data-testid="setup-hide" className="p-1.5 rounded-full text-[#5B6F6B] hover:bg-[#F5FAF9]"><X size={16} /></button>
      </div>
      <div className="mt-3 h-1.5 rounded-full bg-[#E6F2F0] overflow-hidden">
        <div className="h-full bg-[#0F766E] rounded-full transition-all" style={{ width: `${((steps.length - left) / steps.length) * 100}%` }} />
      </div>
      <ul className="mt-3 divide-y divide-[#EEF4F2]">
        {steps.map((s) => (
          <li key={s.id} data-testid={`setup-${s.id}`}>
            {s.done ? (
              <div className="flex items-center gap-3 py-2.5 text-sm text-[#5B6F6B]">
                <span className="h-6 w-6 rounded-full bg-[#0F766E] text-white grid place-items-center shrink-0"><Check size={14} /></span>
                <span className="line-through">{s.title}</span>
              </div>
            ) : (
              <Link to={s.to} className="flex items-center gap-3 py-2.5 group">
                <span className="h-6 w-6 rounded-full border-2 border-[#C9DAD6] shrink-0" />
                <span className="flex-1 min-w-0">
                  <span className="block text-sm font-medium text-[#1A2E2C]">{s.title}</span>
                  <span className="block text-xs text-[#5B6F6B]">{s.text}</span>
                </span>
                <ChevronRight size={16} className="text-[#5B6F6B] group-hover:translate-x-0.5 transition-transform" />
              </Link>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}

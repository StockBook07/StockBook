import React, { useState } from "react";
import { toast } from "sonner";
import { Heart, Lightbulb, AlertTriangle, Send } from "lucide-react";
import { api, formatApiError } from "../lib/api";
import { useAuth } from "../context/AuthContext";

const KINDS = [
  { id: "review", label: "What I like", icon: Heart, hint: "A line or two about Stockbook, e.g. “We stopped losing slips.”" },
  { id: "idea", label: "An idea", icon: Lightbulb, hint: "Something Stockbook should do for your shop." },
  { id: "problem", label: "A problem", icon: AlertTriangle, hint: "What went wrong, and on which page." },
];

/** A review, an idea or a problem, sent straight to the people who make Stockbook. */
export default function SendFeedback({ className = "" }) {
  const { user } = useAuth();
  const [kind, setKind] = useState("review");
  const [f, setF] = useState({ text: "", name: user?.name || "", city: "", public: false }); // private unless the sender ticks the box
  const [busy, setBusy] = useState(false);
  const [sent, setSent] = useState(false);
  const now = KINDS.find((k) => k.id === kind);
  const box = "px-3 py-2 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";

  const send = async () => {
    if (f.text.trim().length < 3) { toast.error("Please write a few words"); return; }
    setBusy(true);
    try {
      await api.post("/feedback", { kind, text: f.text, name: f.name, city: f.city, public: kind === "review" && f.public });
      setF((x) => ({ ...x, text: "" }));
      setSent(true);
      toast.success("Thank you! It has reached the Stockbook team.");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail) || "Couldn't send. Check the internet."); }
    setBusy(false);
  };

  return (
    <div className={`rounded-2xl border border-[#D9E6E3] p-3.5 ${className}`} data-testid="send-feedback">
      <p className="text-sm font-medium text-[#1A2E2C]">Tell the Stockbook team</p>
      <p className="text-xs text-[#5B6F6B]">What you like, an idea, or a problem. It goes straight to the people who make Stockbook.</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {KINDS.map((k) => (
          <button key={k.id} type="button" onClick={() => { setKind(k.id); setSent(false); }} data-testid={`feedback-kind-${k.id}`}
            className={`pill-btn inline-flex items-center gap-1.5 px-3 py-1.5 text-sm border ${kind === k.id ? "bg-[#0F766E] text-white border-[#0F766E]" : "border-[#D9E6E3] text-[#1A2E2C] hover:bg-[#EAF3F1]"}`}>
            <k.icon size={14} /> {k.label}
          </button>
        ))}
      </div>
      <textarea className={`${box} mt-3 w-full`} rows={3} maxLength={800} placeholder={now.hint} value={f.text}
        onChange={(e) => { setF({ ...f, text: e.target.value }); setSent(false); }} data-testid="feedback-text" />
      {kind === "review" && (
        <>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            <input className={box} placeholder="Your name" value={f.name} maxLength={60} onChange={(e) => setF({ ...f, name: e.target.value })} data-testid="feedback-name" />
            <input className={box} placeholder="Town / city" value={f.city} maxLength={40} onChange={(e) => setF({ ...f, city: e.target.value })} data-testid="feedback-city" />
          </div>
          <label className="mt-2 flex items-start gap-2 text-sm text-[#1A2E2C]">
            <input type="checkbox" checked={f.public} onChange={(e) => setF({ ...f, public: e.target.checked })} className="mt-0.5 w-4 h-4 accent-[#0F766E]" data-testid="feedback-public" />
            Stockbook may show my words, name, shop and town on its public page (leave unticked to keep it private)
          </label>
        </>
      )}
      <div className="mt-3 flex items-center gap-3">
        <button type="button" onClick={send} disabled={busy || f.text.trim().length < 3} data-testid="feedback-send"
          className="pill-btn inline-flex items-center gap-1.5 px-4 py-2 bg-[#0F766E] text-white text-sm disabled:opacity-40">
          <Send size={14} /> {busy ? "Sending…" : "Send"}
        </button>
        {sent && <span className="text-sm text-[#0F766E]" data-testid="feedback-sent">Sent. Thank you!</span>}
      </div>
    </div>
  );
}

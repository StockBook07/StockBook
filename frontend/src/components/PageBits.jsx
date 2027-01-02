import React from "react";
import { saveDownload } from "../lib/device";
import { shopDay } from "../lib/phoneClock";

// Small shared pieces for the pharmacy pages (customers, H1 register, expiry, reports)
export const input = "w-full h-11 px-3 rounded-xl border border-[#D9E6E3] bg-white text-sm text-[#1A2E2C] focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";
export const primaryBtn = "pill-btn inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-[#0F766E] text-white text-sm disabled:opacity-50";
export const lightBtn = "pill-btn inline-flex items-center justify-center gap-1.5 px-3 py-1.5 border border-[#D9E6E3] bg-white text-xs text-[#1A2E2C] disabled:opacity-50";

export function PageHeader({ kicker, title, children }) {
  return (
    <div className="mb-6">
      {kicker && <div className="text-xs uppercase tracking-[0.25em] text-[#5B6F6B]">{kicker}</div>}
      <h1 className="font-serif text-3xl md:text-5xl mt-2 text-[#1A2E2C] leading-tight md:leading-none">{title}</h1>
      {children && <p className="mt-3 text-[#5B6F6B] max-w-3xl hidden sm:block">{children}</p>}
    </div>
  );
}

export function Card({ children, className = "", ...rest }) {
  return <section className={`bg-white rounded-2xl border border-[#D9E6E3] p-4 md:p-5 ${className}`} {...rest}>{children}</section>;
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="inline-flex flex-wrap gap-1 mb-5 p-1 rounded-2xl bg-[#EAF3F1]" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          data-testid={`tab-${t.id}`}
          className={`px-4 py-2 rounded-xl text-sm ${value === t.id ? "bg-[#0F766E] text-white" : "text-[#1A2E2C]"}`}>
          {t.label}{t.count ? <span className="ml-1.5 text-xs opacity-80">{t.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, children, className = "" }) {
  return (
    <label className={`block ${className}`}>
      <span className="block text-xs text-[#5B6F6B] mb-1">{label}</span>
      {children}
    </label>
  );
}

export const shortDate = (s) => {
  if (!s) return "";
  try {
    const d = new Date(s.length === 10 ? s + "T00:00:00" : s);
    return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  } catch { return s; }
};

/** The shop's day in India, by the server's clock where it is known: not the phone's own date, which can be wrong. */
export const todayStr = shopDay;

export const money = (n) => (n == null ? "" : `₹${Math.abs(Number(n)).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`);

/** Save rows as a CSV file (opens in Excel). */
export function downloadCsv(name, rows) {
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const text = rows.map((r) => r.map(esc).join(",")).join("\r\n");
  saveDownload(new Blob(["\ufeff" + text], { type: "text/csv" }), name, "text/csv");
}

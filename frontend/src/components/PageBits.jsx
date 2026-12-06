import React from "react";
import { saveDownload } from "../lib/device";

// Small shared pieces for the pharmacy pages (customers, H1 register, expiry, reports)
export const input = "w-full h-11 px-3 rounded-xl border border-[#E5E1DB] bg-white text-sm text-[#2C312E] focus:outline-none focus:ring-2 focus:ring-[#4A5D4E]/30";
export const primaryBtn = "pill-btn inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-[#4A5D4E] text-white text-sm disabled:opacity-50";
export const lightBtn = "pill-btn inline-flex items-center justify-center gap-1.5 px-3 py-1.5 border border-[#E5E1DB] bg-white text-xs text-[#2C312E] disabled:opacity-50";

export function PageHeader({ kicker, title, children }) {
  return (
    <div className="mb-6">
      {kicker && <div className="text-xs uppercase tracking-[0.25em] text-[#6B726C]">{kicker}</div>}
      <h1 className="font-serif text-4xl md:text-5xl mt-2 text-[#2C312E] leading-none">{title}</h1>
      {children && <p className="mt-3 text-[#6B726C] max-w-3xl">{children}</p>}
    </div>
  );
}

export function Card({ children, className = "", ...rest }) {
  return <section className={`bg-white rounded-2xl border border-[#E5E1DB] p-4 md:p-5 ${className}`} {...rest}>{children}</section>;
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="inline-flex flex-wrap gap-1 mb-5 p-1 rounded-2xl bg-[#F2EFEB]" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          data-testid={`tab-${t.id}`}
          className={`px-4 py-2 rounded-xl text-sm ${value === t.id ? "bg-[#4A5D4E] text-white" : "text-[#2C312E]"}`}>
          {t.label}{t.count ? <span className="ml-1.5 text-xs opacity-80">{t.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Field({ label, children, className = "" }) {
  return (
    <label className={`block ${className}`}>
      <span className="block text-xs text-[#6B726C] mb-1">{label}</span>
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

export const todayStr = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

export const money = (n) => (n == null ? "" : `₹${Math.abs(Number(n)).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`);

/** Save rows as a CSV file (opens in Excel). */
export function downloadCsv(name, rows) {
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const text = rows.map((r) => r.map(esc).join(",")).join("\r\n");
  saveDownload(new Blob(["\ufeff" + text], { type: "text/csv" }), name, "text/csv");
}

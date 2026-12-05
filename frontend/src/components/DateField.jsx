import React from "react";
import { Calendar } from "lucide-react";

/** "2026-12-05" -> "Sat, 5 Dec 2026" */
export function niceDate(v) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(v || "");
  if (!m) return "";
  return new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString("en-IN", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

/**
 * A date box that always shows the whole date ("Sat, 5 Dec 2026"), on any phone and any text size.
 * The phone's own date picker opens on tap (an invisible date input lies on top).
 */
export default function DateField({ value, onChange, testid, className = "", small = false, placeholder = "Pick a date" }) {
  return (
    <label className={`relative inline-flex items-center gap-2 whitespace-nowrap rounded-full border border-[#E5E1DB] bg-white text-[#2C312E] cursor-pointer
      focus-within:ring-2 focus-within:ring-[#4A5D4E]/40 ${small ? "px-3 py-1.5 text-sm" : "px-4 py-2.5 text-sm"} ${className}`}>
      <Calendar size={small ? 14 : 16} className="text-[#6B726C] shrink-0" />
      <span data-testid={testid ? `${testid}-text` : undefined}>{niceDate(value) || placeholder}</span>
      <input
        type="date"
        value={value || ""}
        onChange={(e) => onChange(e.target.value)}
        onClick={(e) => { try { e.currentTarget.showPicker(); } catch { /* older browsers open it themselves */ } }}
        data-testid={testid}
        aria-label={placeholder}
        className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
      />
    </label>
  );
}

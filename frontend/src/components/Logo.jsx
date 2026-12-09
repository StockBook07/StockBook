import React, { useId } from "react";

// Stockbook mark: an open book (the shop's list) with a medical plus, on a teal tile
export function LogoMark({ size = 40, className = "" }) {
  const gid = `sb-logo-${useId().replace(/:/g, "")}`; // own id: a hidden copy elsewhere must not break this one
  return (
    <svg width={size} height={size} viewBox="0 0 512 512" className={`shrink-0 ${className}`} aria-hidden="true">
      <defs>
        <linearGradient id={gid} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#2DBBA8" />
          <stop offset="1" stopColor="#0B5E57" />
        </linearGradient>
      </defs>
      <rect width="512" height="512" rx="116" fill={`url(#${gid})`} />
      <path d="M86 168c62-26 122-22 166 12v222c-44-30-104-34-166-10z" fill="#FFFFFF" />
      <path d="M426 168c-62-26-122-22-166 12v222c44-30 104-34 166-10z" fill="#E6F6F3" />
      <g fill="none" stroke="#8FD3C8" strokeWidth="12" strokeLinecap="round">
        <path d="M124 226c34-10 64-8 92 6" /><path d="M124 270c34-10 64-8 92 6" /><path d="M124 314c34-10 64-8 92 6" />
      </g>
      <path d="M330 222h28v38h38v28h-38v38h-28v-38h-38v-28h38z" fill="#0F766E" />
    </svg>
  );
}

/** Mark + "Stockbook" name. light: for dark (teal) backgrounds. */
export default function Logo({ size = 40, light = false, sub = "Pharmacy Shortbook" }) {
  return (
    <div className="flex items-center gap-3 min-w-0">
      <LogoMark size={size} className="drop-shadow-sm" />
      <div className="min-w-0 leading-none">
        <div className={`font-serif font-bold text-2xl tracking-tight ${light ? "text-white" : "text-[#1A2E2C]"}`}>Stockbook</div>
        {sub && <div className={`mt-1 text-[0.625rem] uppercase tracking-[0.12em] min-[360px]:tracking-[0.22em] ${light ? "text-white/75" : "text-[#5B6F6B]"}`}>{sub}</div>}
      </div>
    </div>
  );
}

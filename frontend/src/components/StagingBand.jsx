import React, { useEffect, useState } from "react";

/** On a test server (staging) every screen says so, so nobody mistakes it for the real shop. */
export default function StagingBand() {
  const [label, setLabel] = useState("");
  useEffect(() => {
    let live = true;
    fetch("/api/health", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((h) => {
        if (!live || !h || !h.staging) return;
        const text = h.label || "STAGING / TEST";
        setLabel(text);
        if (!document.title.startsWith("[TEST]")) document.title = `[TEST] ${document.title}`;
      })
      .catch(() => {});
    return () => { live = false; };
  }, []);
  if (!label) return null;
  return (
    <div
      role="status"
      data-testid="staging-band"
      className="fixed top-0 inset-x-0 z-[100] bg-[#B42318] text-white text-[11px] font-semibold tracking-wide text-center py-0.5 pointer-events-none print:hidden"
    >
      {label}
    </div>
  );
}

import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle } from "lucide-react";

// One Yes/No box for the whole app. askConfirm("…") opens it and answers true (Yes) or false (No).
// other (optional): a third button, answered as "other". Keyboard: Enter = Yes; Esc or Backspace = No.
let openBox = null;

export function askConfirm(message, { title = "Are you sure?", yes = "Yes", no = "No", other } = {}) {
  if (!openBox) return Promise.resolve(window.confirm(message));
  return new Promise((resolve) => openBox({ message, title, yes, no, other, resolve }));
}

/** Return items: warn when QTY and/or MRP were left empty. true = go ahead and save. */
export function confirmQtyMrp(quantity, mrp) {
  const missing = [!String(quantity || "").trim() && "Quantity", !String(mrp || "").trim() && "MRP"].filter(Boolean);
  if (!missing.length) return Promise.resolve(true);
  return askConfirm(`You didn't enter the ${missing.join(" and ")}. Do you still want to proceed?`,
    { title: `${missing.join(" and ")} missing` });
}

export default function ConfirmHost() {
  const [box, setBox] = useState(null);
  const yesRef = useRef(null);
  const backTo = useRef(null); // where the typing cursor was, to put it back afterwards

  useEffect(() => {
    openBox = (b) => { backTo.current = document.activeElement; setBox(b); };
    return () => { openBox = null; };
  }, []);

  const boxRef = useRef(null);
  boxRef.current = box;
  const answer = (ok) => {
    const b = boxRef.current;
    if (!b) return;
    boxRef.current = null;
    setBox(null);
    b.resolve(ok);
    const el = backTo.current;
    if (el?.focus) setTimeout(() => { if (el.isConnected) el.focus(); }, 0);
  };

  useEffect(() => {
    if (!box) return undefined;
    yesRef.current?.focus();
    const onKey = (e) => {
      if (e.repeat) return; // a held-down Enter from the form must not answer straight away
      if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); answer(true); }
      else if (e.key === "Escape" || e.key === "Backspace") { e.preventDefault(); e.stopPropagation(); answer(false); }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [box]);

  if (!box) return null;
  return (
    <div className="fixed inset-0 z-[60] flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 backdrop-blur-sm px-0 sm:px-4"
      data-testid="confirm-dialog" onMouseDown={(e) => { if (e.target === e.currentTarget) answer(false); }}>
      <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-sm w-full p-6 sm:p-7" role="alertdialog" aria-modal="true">
        <div className="flex items-start gap-3">
          <div className="shrink-0 w-10 h-10 rounded-full bg-[#F7E9E4] text-[#B04A3A] flex items-center justify-center"><AlertTriangle size={20} /></div>
          <div className="min-w-0">
            <div className="font-medium text-[#1A2E2C]">{box.title}</div>
            <p className="mt-1 text-sm text-[#5B6F6B]">{box.message}</p>
          </div>
        </div>
        <div className="mt-6 flex flex-wrap justify-end gap-3">
          {box.other && (
            <button type="button" onClick={() => answer("other")} data-testid="confirm-other"
              className="pill-btn px-5 py-2.5 border border-[#D9E6E3] bg-white text-sm">{box.other}</button>
          )}
          <button type="button" onClick={() => answer(false)} data-testid="confirm-no"
            className="pill-btn px-6 py-2.5 border border-[#D9E6E3] bg-white text-sm">{box.no}</button>
          <button type="button" ref={yesRef} onClick={() => answer(true)} data-testid="confirm-yes"
            className="pill-btn px-6 py-2.5 bg-[#0F766E] text-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:ring-offset-2">{box.yes}</button>
        </div>
        <div className="mt-3 text-[0.6875rem] text-right text-[#8BA09B]">Enter = {box.yes} · Esc / Backspace = {box.no}</div>
      </div>
    </div>
  );
}

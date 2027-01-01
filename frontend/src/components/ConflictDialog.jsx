import React, { useEffect, useState } from "react";
import { Users } from "lucide-react";
import { ASK_ADMIN, setConflictBox } from "../lib/conflict";

const shown = (v) => (v === "" || v == null ? "(empty)" : v);

/** Both values, side by side. */
export function BothValues({ fields }) {
  return (
    <ul className="mt-2 space-y-2">
      {fields.map((f) => (
        <li key={f.field} className="rounded-xl border border-[#D9E6E3] p-2.5 text-sm" data-testid={`conflict-field-${f.field}`}>
          <div className="text-xs text-[#5B6F6B]">{f.label}</div>
          <div className="mt-1 grid grid-cols-2 gap-2">
            <div className="min-w-0"><div className="text-[11px] text-[#5B6F6B]">Yours</div><div className="font-medium break-words">{shown(f.yours)}</div></div>
            <div className="min-w-0"><div className="text-[11px] text-[#5B6F6B]">Saved by someone else</div><div className="font-medium break-words">{shown(f.theirs)}</div></div>
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One box for the whole app: someone else changed the same thing meanwhile, the person chooses. */
export default function ConflictHost() {
  const [boxes, setBoxes] = useState([]);
  useEffect(() => { setConflictBox((b) => setBoxes((p) => [...p, b])); return () => setConflictBox(null); }, []);
  const box = boxes[0];
  if (!box) return null;
  const answer = (choice) => { setBoxes((p) => p.slice(1)); box.resolve(choice); };
  return (
    <div className="fixed inset-0 z-[75] flex items-end sm:items-center justify-center bg-[#1A2E2C]/40 px-0 sm:px-4" data-testid="conflict-dialog">
      <div className="bg-white rounded-t-3xl sm:rounded-3xl border border-[#D9E6E3] max-w-md w-full max-h-[85vh] overflow-auto p-5 sm:p-6 text-[#1A2E2C]" role="alertdialog" aria-modal="true" aria-label="Changed by someone else">
        <div className="flex items-start gap-3">
          <div className="shrink-0 w-10 h-10 rounded-full bg-[#E6F2F0] text-[#0F766E] flex items-center justify-center"><Users size={20} /></div>
          <div className="min-w-0">
            <div className="font-medium">Someone else changed this too</div>
            <p className="mt-0.5 text-sm text-[#5B6F6B] break-words">{box.record}. Nothing is overwritten until you choose.</p>
          </div>
        </div>
        <BothValues fields={box.fields} />
        {box.ask_admin && <p className="mt-3 text-sm text-[#7A4B12]" data-testid="conflict-ask-admin">{ASK_ADMIN}</p>}
        <div className="mt-5 flex flex-wrap justify-end gap-3">
          <button type="button" autoFocus onClick={() => answer("theirs")} data-testid="conflict-theirs"
            className="pill-btn px-5 py-2.5 border border-[#D9E6E3] bg-white text-sm">Keep theirs</button>
          {!box.ask_admin && <button type="button" onClick={() => answer("mine")} data-testid="conflict-mine"
            className="pill-btn px-5 py-2.5 bg-[#0F766E] text-white text-sm">Use mine</button>}
        </div>
      </div>
    </div>
  );
}

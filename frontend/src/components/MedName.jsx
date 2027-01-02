import React, { useEffect, useSyncExternalStore } from "react";
import { formText, medParts, medicinesDrawn, partsOf, refreshMedicines, watchMedicines } from "../lib/medIndex";

/** TAB, SYRUP… with the packing, in a small box of its own. */
export function FormBadge({ form, pack, className = "" }) {
  const text = formText({ form, pack });
  if (!text) return null;
  return (
    <span data-testid="med-form" data-no-translate
      className={`inline-block ml-1.5 px-1.5 py-px rounded-md border border-[#BBD6D0] bg-[#EAF3F1] text-[#115E59] text-[0.6875rem] font-semibold leading-snug whitespace-nowrap align-middle no-underline ${className}`}>{text}</span>
  );
}

/** A medicine of the list (or a suggestion): its name, and its form apart. */
export function MedParts({ m }) {
  const p = partsOf(m);
  return <>{p.title}<FormBadge {...p} /></>;
}

/** The medicine of an entry (board, returns, orders…): its name, and its form apart. */
export default function MedName({ name, id }) {
  useSyncExternalStore(watchMedicines, medicinesDrawn);
  useEffect(() => { refreshMedicines(); }, []);
  const p = medParts(name || "", id);
  return <>{p.title}<FormBadge {...p} /></>;
}

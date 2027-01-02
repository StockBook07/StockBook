import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Repeat } from "lucide-react";
import MedName from "./MedName";

/** "Same salt" medicines for one medicine (a substitute to offer the customer), with Tally stock when known.
 *  Shows nothing when the medicine has no salt saved. */
export default function Substitutes({ medicineId, name }) {
  const [res, setRes] = useState(null);
  useEffect(() => {
    if (!medicineId && !name) { setRes(null); return undefined; }
    let alive = true;
    api.get("/substitutes", { params: { medicine_id: medicineId || undefined, name: name || "" } })
      .then((r) => { if (alive) setRes(r.data); }).catch(() => {});
    return () => { alive = false; };
  }, [medicineId, name]);
  if (!res || !res.salt || !res.items.length) return null;
  const inStock = res.items.filter((x) => x.stock > 0);
  const shown = (inStock.length ? inStock : res.items).slice(0, 6);
  return (
    <div className="mt-3 rounded-xl bg-[#F1F8F7] border border-[#D0E6E1] px-3 py-2 text-xs text-[#1A2E2C]" data-testid="substitutes">
      <div className="flex items-center gap-1.5 text-[#0F766E] font-medium"><Repeat size={13} /> Same salt ({res.salt}){inStock.length ? " — in stock:" : ":"}</div>
      <div className="mt-1 leading-relaxed">
        {shown.map((x, i) => (
          <span key={x.id}>{i > 0 && ", "}<b><MedName name={x.name} id={x.id} /></b>{x.stock != null && <span className="text-[#5B6F6B]"> ({+Number(x.stock).toFixed(1)})</span>}</span>
        ))}
        {res.items.length > shown.length && <span className="text-[#5B6F6B]"> and {res.items.length - shown.length} more</span>}
      </div>
    </div>
  );
}

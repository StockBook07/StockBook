import React, { useEffect, useState } from "react";
import { api } from "../lib/api";
import { Repeat } from "lucide-react";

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
    <div className="mt-3 rounded-xl bg-[#F4F7F4] border border-[#DCE5DD] px-3 py-2 text-xs text-[#2C312E]" data-testid="substitutes">
      <div className="flex items-center gap-1.5 text-[#4A5D4E] font-medium"><Repeat size={13} /> Same salt ({res.salt}){inStock.length ? " — in stock:" : ":"}</div>
      <div className="mt-1 leading-relaxed">
        {shown.map((x, i) => (
          <span key={x.id}>{i > 0 && ", "}<b>{x.name}</b>{x.stock != null && <span className="text-[#6B726C]"> ({+Number(x.stock).toFixed(1)})</span>}</span>
        ))}
        {res.items.length > shown.length && <span className="text-[#6B726C]"> and {res.items.length - shown.length} more</span>}
      </div>
    </div>
  );
}

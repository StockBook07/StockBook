import React, { useEffect, useState } from "react";
import { Store } from "lucide-react";
import { toast } from "sonner";
import SettingsSection from "./SettingsSection";
import { api, formatApiError } from "../lib/api";
import { useDaily, setDaily } from "../lib/daily";

/** Admin: the shop's name (on messages and at the top of the app). */
export default function ShopNameCard() {
  const saved = useDaily().shop_name || "";
  const [shop, setShop] = useState(saved);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setShop(saved); }, [saved]);

  const save = async () => {
    setBusy(true);
    try {
      const r = await api.put("/daily", { shop_name: shop });
      setDaily(r.data);
      toast.success("Shop name saved");
    } catch (e) { toast.error(formatApiError(e.response?.data?.detail)); }
    finally { setBusy(false); }
  };

  return (
    <SettingsSection id="shop-name-card" keywords="shop name store medical title" title="Shop name" icon={Store}
      desc="Shown at the top of the app and on your messages to customers and suppliers">
      <div className="mt-3 flex gap-2 max-w-md">
        <input value={shop} onChange={(e) => setShop(e.target.value)} maxLength={80} placeholder="e.g. Shree Medical Store" aria-label="Shop name" data-testid="shop-name"
          className="flex-1 min-w-0 px-4 py-2.5 rounded-full border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30" />
        <button type="button" disabled={busy || shop.trim() === saved} onClick={save} data-testid="shop-name-save"
          className="pill-btn px-4 py-2 bg-[#0F766E] text-white text-sm hover:bg-[#115E59] disabled:opacity-40">Save</button>
      </div>
    </SettingsSection>
  );
}

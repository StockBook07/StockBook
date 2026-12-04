import React, { useState } from "react";
import { api, formatApiError } from "../lib/api";
import { toast } from "sonner";
import { RefreshCw } from "lucide-react";
import { reloadToNewest } from "../lib/reload";

/** Employee menu: get the newest Stockbook.
 *  - A newer version on the server's GitHub: update the server (backup first), then reload.
 *  - Already newest: just reload this screen so it shows the latest pages. */
export default function UpdateAppButton() {
  const [busy, setBusy] = useState("");

  const reload = (msg) => { toast.success(msg); setTimeout(() => reloadToNewest(), 1200); };

  const waitForUpdate = (before) => {
    const started = Date.now();
    const poll = async () => {
      let data = null;
      try { data = (await api.get("/system/version")).data; } catch { /* restarting */ }
      if (data?.update?.error) { setBusy(""); toast.error(`Update failed: ${data.update.error}`, { duration: 15000 }); return; }
      if (data?.commit && data.commit !== before && !data.update?.running) { setBusy(""); reload("Stockbook is updated. Reloading…"); return; }
      setBusy(data?.update?.step ? `${data.update.step}…` : "Restarting…");
      if (Date.now() - started > 10 * 60 * 1000) { setBusy(""); toast.error("The update is taking long. Try again in a few minutes."); return; }
      setTimeout(poll, 3000);
    };
    setTimeout(poll, 2000);
  };

  const run = async () => {
    setBusy("Checking…");
    let v = null;
    try { v = (await api.get("/system/version", { params: { check: true } })).data; } catch { /* reload anyway */ }
    if (v?.update?.running) { waitForUpdate(v.commit); return; }
    if (v?.can_update && v?.update_available) {
      if (!window.confirm("A new version of Stockbook is ready.\n\nUpdate now? A safety backup is made first. Everyone can keep working: the other phones and computers switch to the new version by themselves.")) { setBusy(""); return; }
      try { await api.post("/system/update"); }
      catch (err) { setBusy(""); toast.error(formatApiError(err.response?.data?.detail)); return; }
      setBusy("Starting…");
      waitForUpdate(v.commit);
      return;
    }
    reload("You have the newest version. Refreshing…");
  };

  return (
    <button onClick={run} disabled={!!busy} data-testid="update-app"
      className="w-full flex items-center gap-3 px-4 py-3 rounded-full text-left text-[#2C312E] hover:bg-[#E5E1DB] disabled:opacity-70">
      <RefreshCw size={18} className={busy ? "animate-spin" : ""} />
      <span className="text-sm">{busy || "Update app"}</span>
    </button>
  );
}

import { useEffect } from "react";
import { toast } from "sonner";
import { api } from "../lib/api";
import { beep, notify, setBackgroundAlerts } from "../lib/device";
import { useAuth } from "../context/AuthContext";
import { medText } from "../lib/medIndex";

// For admins, on every page: checks every 20 seconds for items the team just noted.
// URGENT items ring and show a phone/computer notification; others show a small message.
// The board refreshes itself ("stockbook-new-items").
// Kept outside the component: every page has its own AppShell, and moving between pages
// must not forget what was already seen.
const since = { current: null };

export default function AdminAlerts() {
  const { user } = useAuth();
  const myId = user?.id;
  useEffect(() => {
    let stop = false;
    setBackgroundAlerts(true); // Android app: also check when the app is closed
    const check = async () => {
      if (stop || document.hidden) return;
      try {
        const { data } = await api.get("/logs/feed", { params: { since: since.current || undefined } });
        const first = since.current === null;
        since.current = data.now;
        const items = data.items.filter((i) => i.added_by_id !== myId); // not my own notes
        if (first || !items.length) return;
        window.dispatchEvent(new Event("stockbook-new-items"));
        const urgent = items.filter((i) => i.urgent);
        if (urgent.length) {
          const text = urgent.map((i) => `${medText(i.medicine_name, i.medicine_id)} (${i.quantity || "—"}) — ${i.added_by_name}`).join("\n");
          beep();
          notify(urgent.length === 1 ? "URGENT: " + medText(urgent[0].medicine_name) : `${urgent.length} URGENT items`, text);
          toast.error(`URGENT: ${urgent.map((i) => medText(i.medicine_name)).join(", ")}`, { duration: 15000 });
        }
        const normal = items.filter((i) => !i.urgent);
        if (normal.length) {
          toast(`New: ${normal.slice(0, 3).map((i) => medText(i.medicine_name)).join(", ")}${normal.length > 3 ? ` +${normal.length - 3}` : ""}`, { duration: 5000 });
        }
      } catch { /* offline for a moment */ }
    };
    check();
    const t = setInterval(check, 20000);
    const onVisible = () => { if (!document.hidden) check(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => { stop = true; clearInterval(t); document.removeEventListener("visibilitychange", onVisible); };
  }, [myId]);
  return null;
}

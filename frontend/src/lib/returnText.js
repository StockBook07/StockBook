import { medText } from "./medIndex";

const KEY = "stockbook-returns-dates";

/** Should a printed / shared return list show the day each item was noted? Remembered on this device; off at first. */
export const datesShown = () => localStorage.getItem(KEY) === "show";
export const saveDatesShown = (on) => localStorage.setItem(KEY, on ? "show" : "hide");

/** Items of one list by the day they were noted: [["2026-12-04", [items]], …], oldest day first. */
export function byDay(list) {
  const map = new Map();
  [...list].sort((a, b) => (a.created_at || "").localeCompare(b.created_at || "")).forEach((r) => {
    const d = r.created_at ? new Date(r.created_at) : null;
    const k = d ? `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` : "";
    if (!map.has(k)) map.set(k, []);
    map.get(k).push(r);
  });
  return Array.from(map.entries());
}
/** "2026-12-04" -> "4 December 2026" */
export function dayLabel(k) {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(k);
  return m ? new Date(+m[1], +m[2] - 1, +m[3]).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }) : "Date not known";
}

/** The list as a message (Copy, WhatsApp): heading, party in bold, then "qty  item  mrp" per line.
 * showDates: the items under the day they were noted; otherwise only today's date at the top. */
export function returnText(supplier, items, showDates = false, today = new Date()) {
  const line = (r) => [r.quantity, medText(r.medicine_name, r.medicine_id), r.mrp].filter((x) => String(x || "").trim()).join("  ");
  const lines = ["Return List", `*${supplier}*`];
  const days = byDay(items);
  if (showDates) days.forEach(([day, rows]) => lines.push("", `*${dayLabel(day)}*`, ...rows.map(line)));
  else {
    lines.push(today.toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }), "");
    days.forEach(([, rows]) => lines.push(...rows.map(line)));
  }
  return lines.join("\n");
}

import { rupees } from "./money";
import { medText } from "./medIndex";

/** One line for an entry that waits on this phone (or was refused): what it is about. */
export function describeEntry(e) {
  if (e.body) {
    const name = medText(e.body.medicine_name) || "Note";
    if (e.log_id) return `Photo of ${name}`;
    return `${name}${e.body.quantity ? ` · left ${e.body.quantity}` : ""}${e.photo || e.photo_kept ? " · with photo" : ""}`;
  }
  const a = e.action || {};
  const d = a.data || {};
  const url = a.url || "";
  if (url === "/credit/entries") return `${d.kind === "got" ? "Payment" : "Credit"} of ₹${rupees(d.amount)} · ${e.about || "customer"}`;
  if (url === "/credit/customers") return `New credit customer ${d.name}${d.amount ? ` · owes ₹${rupees(d.amount)}` : ""}`;
  if (url === "/customer-orders") return `Customer order · ${medText(d.medicine_name)} for ${d.customer}`;
  if (url === "/returns") return `Return · ${medText(d.medicine_name)}${d.quantity ? ` · ${d.quantity}` : ""}`;
  const name = e.about || medText(d.medicine_name);
  const what = (text) => (name ? `${name} · ${text.toLowerCase()}` : text);
  if (url.startsWith("/customer-orders/") && d.status) return what(`Mark as ${d.status}`);
  if (url.startsWith("/customer-orders/") && d.told) return what("Told the customer");
  if (a.method === "delete") return what("Delete");
  if (/\/urgent$/.test(url)) return what(d.urgent ? "Mark as urgent" : "Unmark urgent");
  if (/order-bulk$/.test(url)) return `${d.ordered ? "Mark as ordered" : "Unmark as ordered"} (${d.log_ids?.length || 0} items)`;
  if (/\/order$/.test(url)) return what(d.supplier_id ? "Mark as ordered" : "Unmark as ordered");
  return what("Change");
}

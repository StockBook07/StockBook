import { api } from "./api";
import { askConfirm } from "../components/ConfirmDialog";
import { medText } from "./medIndex";

/**
 * Before noting an item: if the same medicine is already on today's list (not ordered yet), ask first.
 * Answers "add" (note it), "cancel" (don't), or "updated" (the quantity of the one already there was
 * changed instead — allowed for the person who noted it, and for admins).
 * With `supplier` ("Add item" on a supplier's card; `logs` = the board): "updated" also means the one already there
 * is now in that supplier's list, and the supplier is the medicine's default.
 */
export async function checkAlreadyNoted({ medicineId, name, quantity, isAdmin, orderQty = "", supplier = null, logs = [] }) {
  let found = [];
  try {
    const { data } = await api.get("/logs/same", { params: { medicine_id: medicineId || undefined, medicine_name: name }, timeout: 4000, noRetry: true });
    found = Array.isArray(data) ? data : [];
  } catch { return "add"; } // no internet / old server: note it as usual
  if (!found.length) return "add";
  const qty = (quantity || "").trim();
  if (supplier) return alreadyNotedFor(supplier, found, logs, qty);
  const d = found[0];
  const canChange = (isAdmin || d.mine) && qty && qty !== (d.quantity || "");
  const who = d.mine ? "you" : d.added_by_name || "someone";
  const ans = await askConfirm(
    `${medText(d.medicine_name, d.medicine_id)} is already on today's list (Qty ${d.quantity || "—"}, noted by ${who}).`,
    canChange
      ? { title: "Already noted", yes: `Change Qty to ${qty}`, other: "Note again", no: "Don't add" }
      : { title: "Already noted", yes: "Note again", no: "Don't add" },
  );
  if (ans === true && canChange) {
    await api.put(`/logs/${d.id}`, orderQty.trim() ? { quantity: qty, order_qty: orderQty.trim() } : { quantity: qty }, { seen: { quantity: d.quantity || "", ...("order_qty" in d ? { order_qty: d.order_qty || "" } : {}) } });
    return "updated";
  }
  return ans === true || ans === "other" ? "add" : "cancel";
}

async function alreadyNotedFor(supplier, found, logs, qty) {
  const listsOf = (d) => logs.find((l) => l.id === d.id)?.suppliers || [];
  const isHere = (d) => listsOf(d).some((s) => s.id === supplier.id);
  const d = found.find(isHere) || found[0];
  const here = isHere(d);
  const newQty = qty && qty !== (d.quantity || "") ? qty : "";
  const where = here ? `${supplier.name}'s list` : listsOf(d).length ? `${listsOf(d).map((s) => s.name).join(", ")}'s list` : "today's list";
  const change = here ? newQty && `Change Qty to ${newQty}` : newQty ? `Move it here, Qty ${newQty}` : "Move it here";
  const ans = await askConfirm(
    `${medText(d.medicine_name, d.medicine_id)} is already in ${where} (Qty ${d.quantity || "—"}).`,
    change ? { title: "Already noted", yes: change, other: "Note again", no: "Don't add" }
      : { title: "Already noted", yes: "Note again", no: "Don't add" },
  );
  if (ans === true && change) {
    if (newQty) await api.put(`/logs/${d.id}`, { quantity: newQty }, { seen: { quantity: d.quantity || "", ...("order_qty" in d ? { order_qty: d.order_qty || "" } : {}) } });
    // from_supplier_id: already here, so any other list it is in stays as it is
    await api.put(`/logs/${d.id}/assign`, { supplier_id: supplier.id, remember: true, ...(here ? { from_supplier_id: supplier.id } : {}) });
    return "updated";
  }
  return ans === true || ans === "other" ? "add" : "cancel";
}

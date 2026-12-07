import { api } from "./api";
import { askConfirm } from "../components/ConfirmDialog";

/**
 * Before noting an item: if the same medicine is already on today's list (not ordered yet), ask first.
 * Answers "add" (note it), "cancel" (don't), or "updated" (the quantity of the one already there was
 * changed instead — allowed for the person who noted it, and for admins).
 */
export async function checkAlreadyNoted({ medicineId, name, quantity, isAdmin, orderQty = "" }) {
  let found = [];
  try {
    const { data } = await api.get("/logs/same", { params: { medicine_id: medicineId || undefined, medicine_name: name }, timeout: 4000, noRetry: true });
    found = Array.isArray(data) ? data : [];
  } catch { return "add"; } // no internet / old server: note it as usual
  if (!found.length) return "add";
  const d = found[0];
  const qty = (quantity || "").trim();
  const canChange = (isAdmin || d.mine) && qty && qty !== (d.quantity || "");
  const who = d.mine ? "you" : d.added_by_name || "someone";
  const ans = await askConfirm(
    `${d.medicine_name} is already on today's list (Qty ${d.quantity || "—"}, noted by ${who}).`,
    canChange
      ? { title: "Already noted", yes: `Change Qty to ${qty}`, other: "Note again", no: "Don't add" }
      : { title: "Already noted", yes: "Note again", no: "Don't add" },
  );
  if (ans === true && canChange) {
    await api.put(`/logs/${d.id}`, orderQty.trim() ? { quantity: qty, order_qty: orderQty.trim() } : { quantity: qty });
    return "updated";
  }
  return ans === true || ans === "other" ? "add" : "cancel";
}

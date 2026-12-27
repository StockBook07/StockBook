import { byDay } from "./returnText";

export const NO_SUPPLIER = "No supplier";

/** The items as cards: one card per supplier with that supplier's lists in it, oldest list first.
 * [{ key, title, listNo, items, lists: [{ key, listNo, items, day, returnedAt }] }]
 * Admin: a list without a supplier (an employee's) is a card of its own, until the admin picks the party.
 * Employees: one card per list ("List 1"), no supplier names.
 * tab "returned": what was given back together is one list, so putting it back doesn't bring older ones along. */
export function groupReturns(items, { isAdmin, tab }) {
  const cards = new Map();
  items.forEach((r) => {
    const listId = r.list_id || (isAdmin ? "" : `no-${r.list_no || "?"}`);
    const listKey = tab === "returned" ? `${listId}|${r.supplier_id || r.supplier_name || ""}|${r.returned_at || ""}` : listId || r.supplier_id || r.supplier_name || NO_SUPPLIER;
    const named = isAdmin && (r.supplier_id || r.supplier_name);
    const key = named ? `s-${r.supplier_id || r.supplier_name.toUpperCase()}` : `l-${listKey}`;
    if (!cards.has(key)) cards.set(key, { key, title: isAdmin ? r.supplier_name || NO_SUPPLIER : `List ${r.list_no || "?"}`, lists: new Map() });
    const { lists } = cards.get(key);
    if (!lists.has(listKey)) lists.set(listKey, { key: listKey, listNo: r.list_no || null, items: [], returnedAt: r.returned_at || null });
    lists.get(listKey).items.push(r);
  });
  return Array.from(cards.values())
    .map((c) => {
      const lists = Array.from(c.lists.values())
        .map((l) => ({ ...l, day: byDay(l.items)[0][0] }))
        .sort((a, b) => (tab === "returned" ? (b.returnedAt || "").localeCompare(a.returnedAt || "")
          : (a.listNo || 9999) - (b.listNo || 9999)));
      return { ...c, lists, listNo: lists[0].listNo, items: lists.flatMap((l) => l.items) };
    })
    .sort((a, b) => (a.listNo || 9999) - (b.listNo || 9999) || (a.title === NO_SUPPLIER) - (b.title === NO_SUPPLIER) || a.title.localeCompare(b.title));
}

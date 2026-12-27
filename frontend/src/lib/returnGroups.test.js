/* Return list cards: one per supplier, with that supplier's lists kept apart inside it. */
import { groupReturns } from "./returnGroups";

const item = (id, list_id, list_no, supplier_name, day, extra = {}) => ({
  id, list_id, list_no, supplier_id: supplier_name ? `sup-${supplier_name}` : null, supplier_name, medicine_name: id, quantity: "1", created_at: `2026-12-${day}T06:00:00+00:00`, ...extra });
const shape = (cards) => cards.map((c) => [c.title, c.lists.map((l) => [l.listNo, l.day, l.items.map((r) => r.id)])]);

test("a list put back is in the same supplier's card, apart from the open one", () => {
  const items = [item("new", "L2", 3, "GARG", "27"), item("other", "L9", 2, "GUPTA", "24"), item("old", "L1", 1, "GARG", "22")];
  expect(shape(groupReturns(items, { isAdmin: true, tab: "pending" }))).toEqual([
    ["GARG", [[1, "2026-12-22", ["old"]], [3, "2026-12-27", ["new"]]]],
    ["GUPTA", [[2, "2026-12-24", ["other"]]]]]);
});

test("lists without a supplier stay separate cards", () => {
  const items = [item("a", "L1", 1, "", "22"), item("b", "L2", 2, "", "23")];
  expect(groupReturns(items, { isAdmin: true, tab: "pending" }).map((c) => [c.title, c.lists.length])).toEqual([["No supplier", 1], ["No supplier", 1]]);
});

test("employees see lists by number, never the supplier", () => {
  const items = [item("a", "L1", 1, undefined, "22"), item("b", "L2", 2, undefined, "23")];
  expect(groupReturns(items, { isAdmin: false, tab: "pending" }).map((c) => c.title)).toEqual(["List 1", "List 2"]);
});

test("Returned: each time something was given back is its own list, newest first", () => {
  const items = [item("x", "L1", null, "GARG", "01", { returned_at: "2026-12-05T06:00:00+00:00" }),
    item("y", "L2", null, "GARG", "20", { returned_at: "2026-12-22T06:00:00+00:00" }),
    item("z", "L2", null, "GARG", "21", { returned_at: "2026-12-22T06:00:00+00:00" })];
  expect(shape(groupReturns(items, { isAdmin: true, tab: "returned" }))).toEqual([
    ["GARG", [[null, "2026-12-20", ["y", "z"]], [null, "2026-12-01", ["x"]]]]]);
});

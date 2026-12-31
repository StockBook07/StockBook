import { fillPicked, fillDetails } from "./returnFill";

const EMPTY = { medicine_id: null, medicine_name: "Propy", company: "", quantity: "1pc", mrp: "", pack: "" };
const NAME = "PROPYDERM NF CREAM";
const INSTANT = { id: "m1", name: NAME, company: "H&H" }; // from the list on the device: no MRP or packing
const DB = { last_mrp: "199.00", pack: "10GM" };

test("MRP and packing are filled in after an instant suggestion is chosen", () => {
  const f = fillPicked(EMPTY, INSTANT);
  expect(f).toMatchObject({ medicine_id: "m1", company: "H&H", mrp: "", pack: "" });
  expect(fillDetails(f, NAME, DB, INSTANT)).toMatchObject({ quantity: "1pc", mrp: "199.00", pack: "10GM" });
});
test("an old MRP from the suggestion is replaced by the database's", () => {
  const old = { ...INSTANT, last_mrp: "150.00", pack: "10GM" };
  expect(fillDetails(fillPicked(EMPTY, old), NAME, DB, old).mrp).toBe("199.00");
});
test("what was typed stays", () => {
  const f = fillPicked({ ...EMPTY, mrp: "180" }, INSTANT);
  expect(fillDetails(f, NAME, DB, INSTANT)).toMatchObject({ mrp: "180", pack: "10GM" });
});
test("a late answer never lands on another item or an emptied form", () => {
  const other = { ...EMPTY, medicine_name: "DOLO 650" };
  expect(fillDetails(other, NAME, DB, INSTANT)).toBe(other);
  expect(fillDetails({ ...EMPTY, medicine_name: "" }, NAME, DB, INSTANT).mrp).toBe("");
});
test("nothing known: nothing changes", () => {
  expect(fillDetails(fillPicked({ ...EMPTY, mrp: "" }, INSTANT), NAME, {}, INSTANT)).toMatchObject({ mrp: "", pack: "" });
});

test("quantity and packing: said with a word, they come apart again for editing", () => {
  const { joinQty, splitQty } = require("./returnsQty");
  for (const [q, p] of [["2", "10"], ["2 strips", "10"], ["1 piece", "15"], ["2 boxes", "10"], ["1 bottle", "100 ml"], ["2pc", ""], ["1 strip", ""]]) expect(splitQty(joinQty(q, p))).toEqual([q, p]);
  expect(splitQty("2 box")).toEqual(["2 box", ""]);
});

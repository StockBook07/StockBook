import React, { act, useState } from "react";
import { createRoot } from "react-dom/client";
import PhoneBoard, { UNASSIGNED } from "./PhoneBoard";

jest.mock("../lib/api", () => ({ api: { get: jest.fn(() => Promise.resolve({ data: [] })), post: jest.fn(), interceptors: { response: { use: jest.fn() } } } }));
global.IS_REACT_ACT_ENVIRONMENT = true;

const sup = { id: "s1", name: "GUPTA PHARMA" };
const log = (id, medicine_name, more = {}) => ({ id, medicine_name, quantity: "1", order_qty: "", suppliers: [sup], ...more });
const dolo = log("a", "DOLO 650", { urgent: 1 });
const pan = log("b", "PAN 40", { ordered_supplier_id: "s1" });
const loose = log("c", "COMBIFLAM", { suppliers: [] });
const columns = [
  { id: UNASSIGNED, name: "Unassigned", items: [{ log: loose, sid: null }] },
  { ...sup, items: [{ log: dolo, sid: "s1" }, { log: pan, sid: "s1" }], active: 2 },
];

let box, root, a;
const $ = (id) => box.querySelector(`[data-testid="${id}"]`);
const tap = (id) => act(async () => { $(id).click(); });
function Board() {
  const [open, setOpen] = useState({ [UNASSIGNED]: true });
  return <PhoneBoard columns={columns} suppliers={[sup]} pins={[]} urgentOn canAdd open={open} setOpen={setOpen} a={a} extras={() => null} />;
}
beforeEach(async () => {
  a = Object.fromEntries(["toggleOrdered", "closePickers", "toggleSend", "toggleAdd", "openEdit", "removeFromList", "addItem", "toggleColumnOrdered"].map((k) => [k, jest.fn()]));
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
  await act(async () => { root.render(<Board />); });
});
afterEach(async () => { await act(async () => root.unmount()); box.remove(); });

test("suppliers start closed with their counts; unassigned items show and can be given a supplier", async () => {
  expect($("log-card-a__s1")).toBeNull();
  expect($("column-count-s1").textContent).toBe("1");
  expect($("open-column-s1").textContent).toContain("1 urgent");
  await tap("choose-supplier-c__unassigned");
  expect(a.toggleSend).toHaveBeenCalledWith("c__unassigned");
});

test("tap a supplier, then an item: its buttons show only then; ordered items stay folded", async () => {
  await tap("open-column-s1");
  expect($("log-card-a__s1")).not.toBeNull();
  expect($("log-card-b__s1")).toBeNull();
  expect($("send-to-a__s1")).toBeNull();
  await tap("item-a__s1");
  await tap("send-to-a__s1");
  expect(a.toggleSend).toHaveBeenCalledWith("a__s1");
  await tap("delete-log-a__s1");
  expect(a.removeFromList).toHaveBeenCalledWith(dolo, "s1");
  await tap("order-check-a__s1");
  expect(a.toggleOrdered).toHaveBeenCalledWith(dolo, "s1");
  await tap("ordered-head-s1");
  expect($("log-card-b__s1")).not.toBeNull();
});

test("opening one list closes the one that was open", async () => {
  expect($("log-card-c__unassigned")).not.toBeNull();
  await tap("open-column-s1");
  expect($("log-card-a__s1")).not.toBeNull();
  expect($("log-card-c__unassigned")).toBeNull();
  await tap("open-column-s1");
  expect($("log-card-a__s1")).toBeNull();
});

test("the box beside Add item ticks the whole list; half done shows as half", async () => {
  await tap("open-column-s1");
  expect($("select-all-s1").checked).toBe(false);
  expect($("select-all-s1").indeterminate).toBe(true);
  await tap("select-all-s1");
  expect(a.toggleColumnOrdered).toHaveBeenCalledWith(columns[1]);
});

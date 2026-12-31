/* Add from challan: nothing is saved before Save, and only what the admin left ticked. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

let mockPosts, mockLook;
jest.mock("../lib/challan/readPhoto", () => ({ readChallanPhoto: () => {}, stopReading: () => {} }));
jest.mock("../lib/undo", () => ({ quickUndoToast: () => {} }));
jest.mock("../lib/api", () => ({
  formatApiError: (d) => (d ? String(d) : ""),
  api: { post: (url, body) => { mockPosts.push([url, body]); return Promise.resolve({ data: url.endsWith("/look") ? mockLook(body) : { added: 1, mrp_changed: 1, already: 1 } }); } },
}));
const ChallanDialog = require("./ChallanDialog").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
const OLD = { id: "m1", name: "DOLO 650", company: "Micro", pack: "15", mrp: "30.00" };
const item = (name, mrp, check = []) => ({ name, mrp, pack: "15", company: "", check, strip: "" });
let box, root, saved, closed;
const el = (id) => box.querySelector(`[data-testid="${id}"]`);
const button = (text) => [...box.querySelectorAll("button")].find((b) => b.textContent === text);
const rows = () => [...box.querySelectorAll('[data-testid="challan-row"]')];
const click = (n) => act(async () => { n.click(); });
const type = (n, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(n, v);
  n.dispatchEvent(new Event("input", { bubbles: true }));
});
const saves = () => mockPosts.filter(([u]) => u === "/medicines/challan").map(([, b]) => b);
const open = async (items) => {
  await act(async () => { root.render(<ChallanDialog suppliers={[{ id: "s1", name: "Sample Pharma Agency" }]} onClose={() => { closed++; }} onSaved={() => { saved++; }} readPhoto={async () => ({ supplier: "SAMPLE PHARMA", items, photo: "data:," })} />); });
  const input = el("challan-gallery");
  Object.defineProperty(input, "files", { value: [new File(["x"], "a.jpg")] });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
};
beforeEach(() => {
  mockPosts = []; saved = 0; closed = 0;
  mockLook = (b) => ({ supplier_id: null, companies: b.companies, items: b.names.map((n) => (n === "DOLO 650" ? { match: OLD, near: [], twin: false } : n === "DOLO-650" ? { match: null, near: [OLD], twin: true } : { match: null, near: [], twin: false })) });
  box = document.createElement("div"); document.body.appendChild(box); root = createRoot(box);
});
afterEach(async () => { await act(async () => root.unmount()); box.remove(); });

test("shows old and new MRP, marks doubtful lines, and saves only what is ticked, after Save", async () => {
  await open([item("DOLO 650", "33.50"), item("PAN 40", "155.00", ["name"]), item("WRONG LINE", "10.00")]);
  expect(rows()).toHaveLength(3);
  expect(rows()[0].textContent).toContain("Already in list");
  expect(el("challan-price").textContent).toBe("MRP in list ₹30.00 → ₹33.50");
  expect(rows()[1].textContent).toContain("Not sure of the name");
  expect(rows()[1].className).toContain("bg-[#FFF8E6]");
  expect(saves()).toEqual([]);
  await click(rows()[2].querySelector("input[type=checkbox]"));
  await click(el("challan-save"));
  expect(saves()).toEqual([{ supplier_id: null, supplier_name: "SAMPLE PHARMA", printed_name: "", items: [
    { medicine_id: "m1", name: "DOLO 650", company: "", pack: "15", mrp: "33.50", replace: false, make_default: false },
    { medicine_id: null, name: "PAN 40", company: "", pack: "15", mrp: "155.00", replace: false, make_default: false }] }]);
  expect([saved, closed]).toEqual([1, 1]);
});

test("a nearly same name must be decided first", async () => {
  await open([item("DOLO-650", "30.00")]);
  expect(el("challan-save").disabled).toBe(true);
  await click(button("Same medicine"));
  await click(el("challan-save"));
  expect(saves()[0].items[0].medicine_id).toBe("m1");
});

test("a name corrected to one already in the list stops the save once, so the admin sees it", async () => {
  await open([item("DOL0 650", "30.00")]);
  await type(el("challan-name"), "DOLO 650");
  await click(el("challan-save"));
  expect(saves()).toEqual([]);
  expect(rows()[0].textContent).toContain("Already in list");
  await click(el("challan-save"));
  expect(saves()[0].items[0].medicine_id).toBe("m1");
});

test("an MRP that is not a number can't be saved", async () => {
  await open([item("PAN 40", "155.00")]);
  await type(el("challan-mrp"), "15S");
  expect(el("challan-save").disabled).toBe(true);
});

test("nothing read (handwritten): says so and gives an empty line to type in", async () => {
  await open([]);
  expect(el("challan-unread")).not.toBeNull();
  expect(rows()).toHaveLength(1);
  expect(el("challan-save").disabled).toBe(true);
});

test("a supplier found in the list is used; a nearly same one is asked about first", async () => {
  const plain = mockLook;
  mockLook = (b) => ({ ...plain(b), supplier_id: "s1" });
  await open([item("PAN 40", "155.00")]);
  expect(el("challan-supplier-found").textContent).toContain("SAMPLE PHARMA");
  await click(el("challan-save"));
  expect(saves()[0]).toMatchObject({ supplier_id: "s1", supplier_name: "", printed_name: "" });

  await act(async () => root.unmount()); root = createRoot(box);
  mockLook = (b) => ({ ...plain(b), supplier_near: [{ id: "s1", name: "Sample Pharma Agency" }] });
  await open([item("PAN 40", "155.00")]);
  expect(el("challan-save").disabled).toBe(true);
  await click(button("Sample Pharma Agency"));
  expect(el("challan-supplier-ask")).toBeNull();
  await click(el("challan-save"));
  expect(saves()[1]).toMatchObject({ supplier_id: "s1", supplier_name: "", printed_name: "SAMPLE PHARMA" });
});

test("replace the old one, or only change its default supplier", async () => {
  const mine = { ...OLD, default_supplier_id: "s9", default_supplier_name: "Alpha" };
  mockLook = (b) => ({ supplier_id: "s1", companies: b.companies, items: b.names.map((n) => (n === "DOLO-650" ? { match: null, near: [mine], twin: true } : { match: { ...mine, id: "m2", name: n }, near: [], twin: false })) });
  await open([item("DOLO-650", "30.00"), item("PAN 40", "155.00")]);
  expect(rows()[0].textContent).toContain("Assigned to Alpha");
  await click(button("Replace old with new"));
  expect(el("challan-replace").textContent).toContain("DOLO 650 → DOLO-650");
  expect(rows()[0].textContent).toContain("Default supplier: Alpha → Sample Pharma Agency");
  expect(rows()[1].textContent).toContain("Assigned to Alpha");
  await click(button("Make Sample Pharma Agency default"));
  await click(el("challan-save"));
  expect(saves()[0].items.map((i) => [i.medicine_id, i.replace, i.make_default])).toEqual([["m1", true, false], ["m2", false, true]]);
});

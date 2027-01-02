/* Add from challan: nothing is saved before Save, and only what the admin left ticked. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

let mockPosts, mockLook, mockDrafts, mockThere;
jest.mock("../lib/challan/pending", () => ({
  keepDraft: async (id, draft, supplier) => { mockDrafts.push([id, draft, supplier]); },
  removeChallan: async () => { mockThere = false; }, stillPending: async () => mockThere,
}));
jest.mock("../lib/undo", () => ({ quickUndoToast: () => {} }));
jest.mock("../lib/api", () => ({
  formatApiError: (d) => (d ? String(d) : ""),
  api: { get: async () => ({ data: [] }), interceptors: { response: { use: () => {} } }, post: (url, body) => { mockPosts.push([url, body]); return Promise.resolve({ data: url.endsWith("/look") ? mockLook(body) : { added: 1, mrp_changed: 1, already: 1 } }); } },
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
const open = (items, draft) => act(async () => {
  root.render(<ChallanDialog id="c1" work={{ id: "c1", draft, out: { supplier: "SAMPLE PHARMA", otherNames: [], items, photo: "data:," } }} suppliers={[{ id: "s1", name: "Sample Pharma Agency" }]} onClose={() => { closed++; }} onSaved={() => { saved++; }} />);
});
beforeEach(() => {
  mockPosts = []; mockDrafts = []; mockThere = true; saved = 0; closed = 0;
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
    { medicine_id: "m1", name: "DOLO 650", company: "", printed_company: "", pack: "15", mrp: "33.50", replace: false, make_default: false },
    { medicine_id: null, name: "PAN 40", company: "", printed_company: "", pack: "15", mrp: "155.00", replace: false, make_default: false }] }]);
  expect([saved, closed, mockThere]).toEqual([1, 0, false]); // the page opens the next one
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
  mockThere = true;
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

test("closing keeps the challan and every change; opened again, the changes are there and the list is asked again", async () => {
  await open([item("DOLO 650", "33.50"), item("PAN 4O", "155.00", ["name"])]);
  await click(button("Keep in pending"));
  expect([closed, mockDrafts]).toEqual([1, []]); // only looked at: nothing changed
  await type(rows()[1].querySelector('[data-testid="challan-name"]'), "PAN 40");
  await click(rows()[0].querySelector("input[type=checkbox]"));
  await click(button("Keep in pending"));
  expect(closed).toBe(2);
  expect(saves()).toEqual([]);
  const [[id, draft]] = mockDrafts;
  expect(id).toBe("c1");

  await act(async () => root.unmount()); root = createRoot(box);
  const plain = mockLook;
  // meanwhile PAN 40 was added with another challan, and DOLO's MRP changed
  mockLook = (b) => ({ ...plain(b), items: b.names.map((n) => ({ match: n === "PAN 40" ? { id: "m7", name: "PAN 40", mrp: "150.00" } : { ...OLD, mrp: "31.00" }, near: [], twin: false })) });
  await open([item("DOLO 650", "33.50"), item("PAN 4O", "155.00", ["name"])], JSON.parse(JSON.stringify(draft)));
  expect(rows()[0].querySelector("input[type=checkbox]").checked).toBe(false);
  expect(rows()[0].textContent).toContain("₹31.00");
  await click(el("challan-save"));
  expect(saves()[0].items.map((i) => [i.medicine_id, i.name])).toEqual([["m7", "PAN 40"]]);
});

test("a challan saved meanwhile in another tab is not saved twice", async () => {
  await open([item("PAN 40", "155.00")]);
  mockThere = false;
  await click(el("challan-save"));
  expect(saves()).toEqual([]);
  expect(closed).toBe(1);
});

test("a challan already waiting with the company in the packing box is put right on opening, also half done", async () => {
  const plain = mockLook;
  mockLook = (b) => ({ ...plain(b), companies: b.companies.map((c) => (c === "SUN PH" ? "Sun Pharma" : c)) });
  const glued = { ...item("LEVIPIL 750MG", "207.93", ["pack"]), pack: "SUN PH10 S" };
  const draft = { supplier: "s1", sameAs: "", readName: "", rows: [{ ...glued, line: 0, include: true, match: null, near: [], twin: false, looked: "LEVIPIL 750MG" }] };
  for (const d of [undefined, draft]) {
    await open([glued], d);
    const values = [...rows()[0].querySelectorAll("input")].map((i) => i.value);
    expect(values).toEqual(expect.arrayContaining(["LEVIPIL 750MG", "Sun Pharma", "10", "207.93"]));
    expect(rows()[0].textContent).not.toContain("Not sure of the packing");
    await act(async () => root.unmount()); root = createRoot(box);
  }
});

test("a company cut short: filled in where sure, else chosen once for all its lines; the choice is sent along", async () => {
  const plain = mockLook;
  mockLook = (b) => ({ ...plain(b), companies: b.companies.map((c) => (c === "SUN PH" ? "Sun Pharma" : c)), company_options: b.companies.map((c) => (c === "TAS" ? ["Tasmed", "Taskmate"] : [])) });
  const of = (name, company) => ({ ...item(name, "50.00"), company });
  await open([of("LEVIPIL", "SUN PH"), of("MAGNIRAX", "TAS"), of("PROMOTAZ", "TAS")]);
  const companies = () => rows().map((r) => r.querySelector('[data-testid="challan-company"]').value);
  expect(companies()).toEqual(["Sun Pharma", "TAS", "TAS"]);
  expect(rows()[0].textContent).toContain("Company on the challan: SUN PH");
  await click([...rows()[1].querySelectorAll("button")].find((b) => b.textContent === "Tasmed"));
  expect(companies()).toEqual(["Sun Pharma", "Tasmed", "Tasmed"]);
  expect(box.querySelector('[data-testid="challan-company-options"]')).toBeNull();
  const draft = { supplier: "s1", sameAs: "", readName: "", rows: [{ ...of("LEVIPIL", "Own choice"), line: 0, include: true, match: null, near: [], twin: false, looked: "LEVIPIL", printed: "SUN PH", options: [] }] };
  await click(el("challan-save"));
  expect(saves()[0].items.map((i) => [i.company, i.printed_company])).toEqual([["Sun Pharma", "SUN PH"], ["Tasmed", "TAS"], ["Tasmed", "TAS"]]);
  await act(async () => root.unmount()); root = createRoot(box);
  await open([of("LEVIPIL", "SUN PH")], draft);
  expect(companies()).toEqual(["Own choice"]); // what was typed before stays
});

test("a company still in the packing box moves to the company box on leaving it, and on Save without leaving it", async () => {
  const plain = mockLook;
  mockLook = (b) => ({ ...plain(b), companies: b.companies.map((c) => (c === "TAS" ? "Tasmed" : c)), company_options: b.companies.map((c) => (c === "AB" ? ["Abbott", "Abbvie"] : [])) });
  await open([item("MAGNIRAX", "50.00"), item("PROMOTAZ", "60.00"), item("PLAIN", "70.00"), { ...item("OWN", "80.00"), company: "Cipla" }]);
  const pack = (i) => rows()[i].querySelector('input[placeholder="Packing"]');
  const line = (i) => [rows()[i].querySelector('[data-testid="challan-company"]').value, pack(i).value];
  await type(pack(1), "AB 10'S");
  await act(async () => { pack(1).focus(); pack(1).blur(); });
  expect(line(1)).toEqual(["AB", "10"]);
  expect(button("Abbott")).toBeTruthy();
  await type(pack(0), "TAS 10'S"); await type(pack(2), "SYRUP 100 ML"); await type(pack(3), "TAS 10");
  await click(el("challan-save"));
  await click(button("Leave as AB"));
  expect(saves()[0].items.map((i) => [i.company, i.pack, i.printed_company])).toEqual([["Tasmed", "10", "TAS"], ["AB", "10", "AB"], ["", "SYRUP 100 ML", ""], ["Cipla", "10", "Cipla"]]);
});

test("a short name that several companies share is asked on Save: once for all its lines, or line by line", async () => {
  const plain = mockLook;
  mockLook = (b) => ({ ...plain(b), company_options: b.companies.map((c) => (c === "AB" ? ["Abbott", "Abbvie"] : [])) });
  const of = (name, company) => ({ ...item(name, "50.00"), company });
  const list = [of("ONE", "AB"), of("TWO", "AB"), of("THREE", "Cipla"), of("DOLO 650", "AB")];
  const ask = () => el("challan-company-ask");
  await open(list);
  await click(el("challan-save"));
  expect(saves()).toEqual([]);
  expect(ask().textContent).toContain("Which company is AB?ONE, TWO");
  await click(button("Back to list"));
  expect([ask(), saves().length]).toEqual([null, 0]);
  await click(el("challan-save"));
  await click([...ask().querySelectorAll("button")].find((b) => b.textContent === "Abbott"));
  expect(saves()).toHaveLength(1);
  expect(saves()[0].items.map((i) => i.company)).toEqual(["Abbott", "Abbott", "Cipla", "AB"]); // the last is in the list already: its company stays there
  await act(async () => root.unmount()); root = createRoot(box); mockPosts = []; mockThere = true;
  await open(list);
  await click(el("challan-save"));
  await click(button("Not the same for all"));
  expect(ask().textContent).toContain("?ONE");
  await click([...ask().querySelectorAll("button")].find((b) => b.textContent === "Abbvie"));
  expect([saves().length, ask().textContent.includes("?TWO")]).toEqual([0, true]);
  await type(el("challan-company-other"), "Abaris");
  await click(button("Use this"));
  expect(saves().map((b) => b.items.map((i) => i.company))).toEqual([["Abbvie", "Abaris", "Cipla", "AB"]]);
});

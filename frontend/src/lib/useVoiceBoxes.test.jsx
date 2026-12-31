/* The return list's boxes: a phrase written at once is taken apart; typing by hand is left alone. */
import React, { act, useRef, useState } from "react";
import { createRoot } from "react-dom/client";

const mockMeds = [["b4", "BUDAMATE 400", "Lupin"], ["d", "DOLO", "Micro Labs"], ["d6", "DOLO 650", "Micro Labs"], ["p", "PAN 40", "Alkem"], ["z", "PIOZ 15", "USV"], ["g", "OLD ITEM", "Glenmark"]];
const mockDetails = { b4: {}, d: { pack: "10", last_mrp: "12" }, d6: { pack: "15", last_mrp: "30" }, p: { pack: "15", last_mrp: "155" }, z: { pack: "10", last_mrp: "70" }, g: {} };
jest.mock("./api", () => ({ api: {
  get: async (url) => {
    if (url === "/medicines/names") return { data: { v: "1", items: mockMeds } };
    const id = /^\/medicines\/(.+)\/return-details$/.exec(url);
    return { data: { pack: "", last_mrp: "", ...mockDetails[id[1]] } };
  },
  interceptors: { response: { use: () => {} } },
} }));
const { useVoiceBoxes } = require("./useVoiceBoxes");
const { refreshMedicines } = require("./medIndex");

global.IS_REACT_ACT_ENVIRONMENT = true;
Object.defineProperty(HTMLElement.prototype, "offsetParent", { get() { return this.parentNode; } });
const STEPS = { quantity: 1, medicine_name: 2, company: 3, pack: 4, mrp: 5 };
let box, root, form, choose;
function Form() {
  const [f, setF] = useState({ medicine_id: null, medicine_name: "", company: "", quantity: "", pack: "", mrp: "" });
  const ref = useRef(null);
  const voice = useVoiceBoxes({ formRef: ref, form: f, setForm: setF, steps: STEPS });
  form = f;
  choose = (id, name) => setF((x) => ({ ...x, medicine_id: id, medicine_name: name }));
  return <form ref={ref} {...voice}>{Object.entries(STEPS).map(([k, s]) => (
    <input key={k} id={k} data-step={s} value={f[k]} onChange={(e) => { const v = e.target.value; setF((x) => ({ ...x, [k]: v, ...(k === "medicine_name" ? { medicine_id: null } : {}) })); }} />))}</form>;
}
const put = (el, value) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
const go = (id) => act(async () => document.getElementById(id).focus());
const say = async (text) => { const el = document.activeElement; await put(el, el.value + text); await act(async () => { await new Promise((r) => setTimeout(r, 420)); }); };
const type = async (text) => { for (const c of text) { const el = document.activeElement; await put(el, el.value + c); } await act(async () => { await new Promise((r) => setTimeout(r, 420)); }); };
const row = () => [form.quantity, form.medicine_name, form.company, form.pack, form.mrp, document.activeElement.id];

beforeEach(async () => {
  box = document.createElement("div"); document.body.appendChild(box); root = createRoot(box);
  await refreshMedicines(true);
  await act(async () => root.render(<Form />));
  await go("quantity");
});
afterEach(async () => { await act(async () => root.unmount()); box.remove(); });

test("the whole item in one go", async () => {
  await say("1 piece, Budamate 400, leave, 450.");
  expect(row()).toEqual(["1 piece", "BUDAMATE 400", "Lupin", "", "450", "mrp"]);
});
test("box by box, without Enter", async () => {
  await say("1 piece"); expect(document.activeElement.id).toBe("medicine_name");
  await say("Budamate 400."); expect(document.activeElement.id).toBe("pack");
  await say("company Glenmark"); expect(row()).toEqual(["1 piece", "BUDAMATE 400", "Glenmark", "", "", "pack"]);
  await say("Leave."); expect(document.activeElement.id).toBe("mrp");
  await say("chaar sau pachaas"); expect(row()).toEqual(["1 piece", "BUDAMATE 400", "Glenmark", "", "450", "mrp"]);
});
test("a name that is not exact waits to be chosen, then goes on", async () => {
  await say("2 strips Dollar 650 leave 33");
  expect(row()).toEqual(["2 strips", "Dollar 650", "", "", "33", "medicine_name"]);
  expect(form.medicine_id).toBe(null);
  await act(async () => choose("d6", "DOLO 650"));
  await act(async () => { await new Promise((r) => setTimeout(r, 20)); });
  expect(document.activeElement.id).toBe("mrp");
});
test("another medicine said over the chosen one: its MRP and packing do not stay", async () => {
  await say("1 piece Pan 40");
  expect(row()).toEqual(["1 piece", "PAN 40", "Alkem", "15", "155", "pack"]);
  await go("medicine_name"); await say("Pioz 15");
  expect(row()).toEqual(["1 piece", "PIOZ 15", "USV", "10", "70", "pack"]);
});
test("typing by hand is left alone", async () => {
  await type("2pc"); expect(row()).toEqual(["2pc", "", "", "", "", "quantity"]);
  await go("medicine_name"); await type("Dolo 650"); expect(row()).toEqual(["2pc", "Dolo 650", "", "", "", "medicine_name"]);
  await go("mrp"); await type("450"); expect(row()[4]).toBe("450");
});
test("a phone keyboard's own word suggestions are typing too", async () => {
  await type("2 "); await say("piece "); expect(row()).toEqual(["2 piece ", "", "", "", "", "quantity"]);
  await go("medicine_name"); await type("Dol"); await say("o "); // tapped "Dolo": DOLO 650 may still be meant
  expect(row()).toEqual(["2 piece ", "Dolo ", "", "", "", "medicine_name"]);
  await type("650"); expect(form.medicine_name).toBe("Dolo 650");
  await go("company"); await type("Mi"); await say("cro "); expect(form.company).toBe("Micro ");
});
test("words that are no MRP stay as written", async () => {
  await go("mrp"); await say("hello there"); expect(form.mrp).toBe("hello there");
});

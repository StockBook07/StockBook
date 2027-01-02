/* The Form box beside the medicine name: small letters to capitals, a form typed with the name goes to its box,
   and the right form first in the list. */
import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

let mockItems = [];
jest.mock("../lib/api", () => ({ api: { get: async (url) => ({ data: url === "/medicines/names" ? { v: 1, items: mockItems } : [] }), interceptors: { response: { use: () => {} } } } }));
import MedicineAutocomplete from "./MedicineAutocomplete";
import MedName from "./MedName";
import { medText, refreshMedicines, searchMedicines } from "../lib/medIndex";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
let root, el, last;
function Box({ start = "", onSelect = () => {} }) {
  const [v, setV] = useState(start);
  last = v;
  return <MedicineAutocomplete value={v} onChange={setV} onSelect={(m) => { setV(m.name); onSelect(m); }} testid="m" />;
}
const draw = (x) => act(async () => { root.render(x); });
const at = (id) => el.querySelector(`[data-testid="${id}"]`);
const type = (id, text) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(at(id), text);
  at(id).dispatchEvent(new Event("input", { bubbles: true }));
});
const leave = (id) => act(async () => { at(id).focus(); at(id).blur(); });
beforeEach(async () => {
  mockItems = [["1", "ROSUVAS-10MG (10CAP)", "Sun", null, 1], ["2", "ROSUVAS-10MG (10TAB)", "Sun", null, 1], ["3", "DOLO 650", "Micro"], ["4", "ODD NAME", "", null, ["Odd", "CREAM", "30GM"]]];
  window.dispatchEvent(new Event("stockbook-forget"));
  await refreshMedicines();
  el = document.createElement("div"); document.body.appendChild(el); root = createRoot(el);
});
afterEach(async () => { await act(async () => root.unmount()); el.remove(); });

test("the form typed with the name goes to its own box, in capitals", async () => {
  await draw(<Box />);
  await type("m", "tab zimba 10");
  expect(at("m").value).toBe("Tab zimba 10"); // not while still typing
  await leave("m");
  expect([at("m").value, at("m-form").value, last]).toEqual(["zimba 10", "TAB", "zimba 10 TAB"]);
  await type("m-form", "syrup");
  expect([at("m-form").value, last]).toEqual(["SYRUP", "zimba 10 SYRUP"]);
  await type("m-form", "tablet");
  await leave("m-form");
  expect([at("m-form").value, last]).toEqual(["TAB", "zimba 10 TAB"]);
});

test("letters typed in the middle stay where they are, and an emptied box is empty", async () => {
  await draw(<Box start="ROSUVAS-10MG (10TAB)" />);
  expect([at("m").value, at("m-form").value]).toEqual(["ROSUVAS-10MG", "TAB"]);
  await type("m", "ROSUVAS-20MG ");
  expect([at("m").value, at("m-form").value]).toEqual(["ROSUVAS-20MG ", "TAB"]);
  await type("m", "");
  expect(last).toBe("");
});

test("the right form comes first, and choosing it fills both boxes", async () => {
  const chosen = jest.fn();
  await draw(<Box onSelect={chosen} />);
  await type("m", "rosuvas tab");
  const rows = [...el.querySelectorAll('li[data-testid^="suggestion-"]')].map((x) => x.textContent);
  expect(rows[0]).toContain("TAB 10's");
  await act(async () => { el.querySelector('li[data-testid="suggestion-2"]').dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true })); });
  expect(chosen.mock.calls[0][0]).toMatchObject({ id: "2", name: "ROSUVAS-10MG (10TAB)" });
  expect([at("m").value, at("m-form").value]).toEqual(["ROSUVAS-10MG", "TAB"]);
});

test("names are shown with the form apart, as the list says", async () => {
  await draw(<><p><MedName name="ROSUVAS-10MG (10TAB)" /></p><p><MedName name="ODD NAME" id="4" /></p><p><MedName name="DOLO 650" /></p></>);
  expect([...el.querySelectorAll("p")].map((x) => x.textContent)).toEqual(["ROSUVAS-10MGTAB 10's", "OddCREAM 30GM", "DOLO 650"]);
  expect(medText("ODD NAME", "4")).toBe("Odd CREAM 30GM");
  expect(searchMedicines("odd cream")[0].id).toBe("4");
});

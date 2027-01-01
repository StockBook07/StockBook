/* Choosing Tally companies: nothing until one is listed, the count is shown, and saving starts only after a yes. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

let mockData;
const mockPut = jest.fn();
jest.mock("../lib/api", () => ({ api: { get: () => Promise.resolve({ data: mockData }), put: (...a) => mockPut(...a) } }));
jest.mock("sonner", () => ({ toast: { error: jest.fn() } }));

const TallyCompanies = require("./TallyCompanies").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root;
const co = (more) => ({ name: "ALPHA", state: "seen", approved_at: "", bills: 0, count: null, ...more });
const count = { bills: 711, medicines: 20449, medicines_new: 9130, medicines_deleted: 2036, suppliers: 90, suppliers_new: 4, first_bill: "2026-04-01", last_bill: "2026-12-11" };
const show = async (...companies) => {
  mockData = { companies, old_bills: 814 };
  box = document.createElement("div");
  root = createRoot(box);
  await act(async () => { root.render(<TallyCompanies />); });
};
const button = (text) => [...box.querySelectorAll("button")].find((b) => b.textContent === text);
const press = (text) => act(async () => { button(text).dispatchEvent(new MouseEvent("click", { bubbles: true })); });
beforeEach(() => { document.body.innerHTML = ""; mockPut.mockReset().mockImplementation(() => Promise.resolve({ data: mockData })); });
afterEach(() => act(() => root.unmount()));
const attach = () => document.body.appendChild(box);

test("shows nothing before a connector has listed a company", async () => {
  await show();
  expect(box.textContent).toBe("");
});

test("choosing a company asks for a count only", async () => {
  await show(co()); attach();
  expect(button("Start sync")).toBeUndefined();
  await press("Choose");
  expect(mockPut).toHaveBeenCalledWith("/tally/companies", { name: "ALPHA", action: "choose" });
});

test("the count is shown, and saving starts only after the question", async () => {
  await show(co({ state: "count", count })); attach();
  expect(box.textContent).toContain((20449).toLocaleString());
  expect(box.textContent).toContain("Nothing is saved yet");
  expect(box.textContent).toMatch(/1 Apr 2026 to 11 Dec 2026/);
  window.confirm = jest.fn(() => false);
  await press("Start sync");
  expect(mockPut).not.toHaveBeenCalled();
  window.confirm = jest.fn(() => true);
  await press("Start sync");
  expect(mockPut).toHaveBeenCalledWith("/tally/companies", { name: "ALPHA", action: "approve" });
});

test("a company that was on before can be turned on again", async () => {
  await show(co({ state: "off", approved_at: "2027-01-01", bills: 711 })); attach();
  expect(box.textContent).toContain("711 purchase bills kept");
  expect(button("Turn on")).toBeTruthy();
});

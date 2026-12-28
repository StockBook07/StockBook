/* Paste list: a medicine heard wrong by a voice keyboard gets suggestions while speaking and when checking. */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

const mockMeds = ["INDITEL-H 40", "INDITEL 40", "INDERAL 40 TAB", "DOLO 650", "PAN 40"].map((n, i) => [`m${i}`, n, ""]);
jest.mock("../lib/api", () => ({
  api: {
    get: (url) => (url === "/medicines/names" ? Promise.resolve({ data: { v: "1", items: mockMeds } })
      : url === "/logs" ? Promise.resolve({ data: [] }) : Promise.reject(new Error("no internet"))),
    interceptors: { response: { use: () => {} } },
  },
}));
const mockNoted = jest.fn();
jest.mock("../lib/offlineQueue", () => ({ noteMany: (...a) => mockNoted(...a), keptText: () => "" }));
const PasteListDialog = require("./PasteListDialog").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root;
const $ = (id) => box.querySelector(`[data-testid="${id}"]`);
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const click = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const type = async (el, v) => {
  await act(async () => {
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value").set.call(el, v);
    el.setSelectionRange(v.length, v.length);
    el.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await wait(260);
};
const chips = (el) => [...el.querySelectorAll("button")].map((b) => b.textContent);

beforeEach(async () => {
  mockNoted.mockReset().mockResolvedValue({ sent: 1, kept: 0, refused: [] });
  box = document.createElement("div");
  document.body.appendChild(box);
  root = createRoot(box);
  await act(async () => { root.render(<PasteListDialog onClose={() => {}} />); });
  await wait(20);
});
afterEach(async () => { await act(async () => root.unmount()); box.remove(); });

test("suggestions come while speaking; a tap puts the right name in and keeps the quantity", async () => {
  await type($("paste-list-text"), "Pan 40 - 1\nIn detail 40 - 2");
  const line = $("paste-line-suggestions");
  expect(chips(line)[0]).toBe("INDITEL 40");
  expect(chips(line).length).toBe(3);
  await click(line.querySelector("button"));
  expect($("paste-list-text").value).toBe("Pan 40 - 1\nINDITEL 40 - 2");
  await wait(260);
  expect($("paste-line-suggestions")).toBeNull();
});

test("a chosen name with a dash in it is not cut", async () => {
  await type($("paste-list-text"), "Dolo 650, in detail h 40");
  const h = [...$("paste-line-suggestions").querySelectorAll("button")].find((b) => b.textContent === "INDITEL-H 40");
  await click(h);
  expect($("paste-list-text").value).toBe("Dolo 650, INDITEL-H 40");
  await click($("paste-list-review"));
  expect($("paste-name-1").value).toBe("INDITEL-H 40");
  expect($("paste-row-1").textContent).toContain("In your medicine list");
});

test("checking: up to three choices without internet, and nothing is chosen by itself", async () => {
  await type($("paste-list-text"), "In detail 40, Dolo 650");
  await click($("paste-list-review"));
  await wait(20);
  expect($("paste-name-0").value).toBe("In detail 40");
  expect(chips($("paste-row-0")).filter(Boolean)).toEqual(expect.arrayContaining(["INDITEL 40", "INDERAL 40 TAB"]));
  expect($("paste-row-1").textContent).toContain("In your medicine list");
  await click($("paste-use-0"));
  await click($("paste-list-add"));
  expect(mockNoted.mock.calls[0][0].map((i) => [i.medicine_name, i.medicine_id])).toEqual([["INDITEL 40", "m1"], ["DOLO 650", "m3"]]);
});

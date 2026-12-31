/* An answer asked for by an earlier login (another person, shop or role) is neither shown, chosen nor kept. */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

let mockAnswers;
jest.mock("../lib/api", () => ({
  api: {
    get: (url, opts) => {
      if (url !== "/medicines/suggest") return Promise.reject(new Error("no list on this device"));
      return new Promise((resolve) => { mockAnswers.push({ q: opts.params.q, answer: (names) => resolve({ data: names.map((name) => ({ id: name, name })) }) }); });
    },
    interceptors: { response: { use: () => {} } },
  },
}));

const MedicineAutocomplete = require("./MedicineAutocomplete").default;
const { clearSavedCopies } = require("../lib/savedCopy");

global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root, onSelect, onEnter;
const draw = (value) => act(async () => { root.render(<MedicineAutocomplete value={value} onChange={() => {}} onSelect={onSelect} onEnter={onEnter} />); });
const wait = (ms) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const open = () => { root = createRoot(box); };
const enter = () => act(async () => { box.querySelector("input").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true })); });

beforeEach(() => {
  mockAnswers = [];
  onSelect = jest.fn();
  onEnter = jest.fn();
  box = document.createElement("div");
  document.body.appendChild(box);
  open();
});
afterEach(async () => { await act(async () => root.unmount()); box.remove(); await clearSavedCopies(); });

test("the same login: an answer is shown and kept", async () => {
  await draw("dolo");
  await wait(150);
  await act(async () => mockAnswers[0].answer(["DOLO 650"]));
  expect(box.textContent).toContain("DOLO 650");
  await act(async () => root.unmount());
  open();
  await draw("dolo");
  await wait(150);
  expect(mockAnswers.length).toBe(1);
  expect(box.textContent).toContain("DOLO 650");
});

test.each([["closed at log out", true], ["still open", false]])("suggestions asked for before the login changed are thrown away (screen %s)", async (_, closed) => {
  await draw("dolo");
  await wait(150);
  expect(mockAnswers.length).toBe(1);
  if (closed) await act(async () => root.unmount());
  await act(async () => { await clearSavedCopies(); });
  await act(async () => mockAnswers[0].answer(["SECRET OF SHOP A"]));
  expect(box.textContent).not.toContain("SECRET");
  // the next login types the same: asked afresh, not taken from what the last one saw
  if (!closed) await act(async () => root.unmount());
  open();
  await draw("dolo");
  await wait(150);
  expect(box.textContent).not.toContain("SECRET");
  expect(mockAnswers.length).toBe(2);
  await act(async () => mockAnswers[1].answer(["DOLO OF SHOP B"]));
  expect(box.textContent).toContain("DOLO OF SHOP B");
});

test("a search still waiting to be sent when the login changes is not sent", async () => {
  await draw("dolo");
  await act(async () => { await clearSavedCopies(); });
  await wait(200);
  expect(mockAnswers.length).toBe(0);
});

test("Enter: an answer asked for before the login changed is not chosen and not kept", async () => {
  await draw("dolo");
  await enter();
  expect(mockAnswers.length).toBe(1);
  await act(async () => { await clearSavedCopies(); });
  await act(async () => mockAnswers[0].answer(["SECRET OF SHOP A"]));
  expect(onSelect).not.toHaveBeenCalled();
  expect(onEnter).not.toHaveBeenCalled();
  await enter();
  expect(mockAnswers.length).toBe(2);
  await act(async () => mockAnswers[1].answer(["DOLO OF SHOP B"]));
  expect(onSelect).toHaveBeenCalledTimes(1);
  expect(onSelect.mock.calls[0][0].name).toBe("DOLO OF SHOP B");
});

test("names only sounding or spelt nearly like it: Enter asks first, and keeps what was typed when pressed again", async () => {
  await draw("In detail 40");
  await wait(150);
  await act(async () => mockAnswers[0].answer(["INDERAL 40 TAB"]));
  expect(box.textContent).toContain("Sounds like");
  await enter();
  expect(onSelect).not.toHaveBeenCalled();
  expect(onEnter).not.toHaveBeenCalled();
  expect(box.textContent).toContain("press Enter again");
  await enter();
  expect(onSelect).not.toHaveBeenCalled();
  expect(onEnter).toHaveBeenCalledWith("In detail 40");
});

test("Enter pressed before the answer came does not take a nearly-like name either", async () => {
  await draw("In detail 40");
  await enter();
  await act(async () => mockAnswers[0].answer(["INDERAL 40 TAB"]));
  expect(onSelect).not.toHaveBeenCalled();
  expect(onEnter).not.toHaveBeenCalled();
  expect(box.textContent).toContain("INDERAL 40 TAB");
});

test("a sound-alike is taken with the arrow key and Enter, or a tap", async () => {
  await draw("In detail 40");
  await wait(150);
  await act(async () => mockAnswers[0].answer(["INDERAL 40 TAB"]));
  await act(async () => { box.querySelector("input").dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true })); });
  await enter();
  expect(onSelect.mock.calls).toEqual([[{ id: "INDERAL 40 TAB", name: "INDERAL 40 TAB" }]]);
});

test("a name with the typed words in it is still taken with one Enter", async () => {
  await draw("dolo 650");
  await wait(150);
  await act(async () => mockAnswers[0].answer(["DOLO 650 TAB", "COLO 650"]));
  await enter();
  expect(onSelect.mock.calls[0][0].name).toBe("DOLO 650 TAB");
});

test("a name chosen from Sounds like is remembered for what was heard; an ordinary choice is not", async () => {
  const { heardAs } = require("../lib/heard");
  const tap = (name) => act(async () => { [...box.querySelectorAll("[data-testid^=suggestion-]")].find((e) => e.tagName === "LI" && e.textContent.includes(name)).dispatchEvent(new MouseEvent("mousedown", { bubbles: true })); });
  await draw("Zethrin 500");
  await wait(150);
  await act(async () => mockAnswers[0].answer(["ZATHRIN 500"]));
  await tap("ZATHRIN 500");
  expect(onSelect.mock.calls[0][0]).toEqual({ id: "ZATHRIN 500", name: "ZATHRIN 500" });
  expect(heardAs("Zethrin 250")).toBe("ZATHRIN 500");
  await draw("dolo");
  await wait(150);
  await act(async () => mockAnswers[1].answer(["DOLO 650"]));
  await tap("DOLO 650");
  expect(heardAs("dolo")).toBe(null);
});

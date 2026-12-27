/* The Update Stockbook card shows at once; the look at GitHub (slow, may fail) goes on behind it. */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

let mockCalls;
jest.mock("../lib/api", () => ({
  formatApiError: (d) => String(d),
  api: {
    get: (url, opts) => {
      if (url !== "/system/version") return Promise.resolve({ data: {} });
      return new Promise((resolve, reject) => {
        mockCalls.push({ check: !!opts?.params?.check, answer: (data) => resolve({ data }), fail: () => reject(new Error("no answer")) });
      });
    },
    put: (url, body) => Promise.resolve({ data: { release_pin: body.commit } }),
  },
}));

const UpdateCard = require("./UpdateCard").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
const PIN = "b".repeat(40);
const QUICK = { commit: "aaaaaaa", date: "2026-12-27", can_update: true, release_pin: "", auto_update: true };
let box, root;
const el = (id) => box.querySelector(`[data-testid="${id}"]`);
const text = () => box.textContent;
const click = (node) => act(async () => { node.click(); });
const answer = (call, data) => act(async () => { call.answer(data); });
const fail = (call) => act(async () => { call.fail(); });
const type = (node, value) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(node, value);
  node.dispatchEvent(new Event("input", { bubbles: true }));
});

beforeEach(async () => {
  mockCalls = [];
  box = document.createElement("div");
  document.body.appendChild(box);
  root = createRoot(box);
  await act(async () => { root.render(<UpdateCard />); });
});
afterEach(async () => { await act(async () => root.unmount()); box.remove(); localStorage.clear(); });

test("the card is there before any answer, then shows the version while GitHub is still being asked", async () => {
  expect(el("update-card")).not.toBeNull();
  await answer(mockCalls[0], QUICK);
  expect(mockCalls.map((c) => c.check)).toEqual([false, true]);
  expect(el("version-commit").textContent).toBe("aaaaaaa");
  expect(text()).toContain("Checking for a new version…");
  await answer(mockCalls[1], { ...QUICK, latest: "bbbbbbb", update_available: true });
  expect(text()).toContain("A new version is available");
  expect(text()).not.toContain("Checking");
});

test("a failed check keeps the card and offers Try again", async () => {
  await answer(mockCalls[0], QUICK);
  await fail(mockCalls[1]);
  expect(el("version-commit").textContent).toBe("aaaaaaa");
  expect(text()).toContain("Couldn't check for a new version");
  await click(el("update-retry"));
  expect(mockCalls[2].check).toBe(true);
  expect(el("update-retry")).toBeNull();
  await answer(mockCalls[2], { ...QUICK, latest: "aaaaaaa", update_available: false });
  await click(el("update-card-toggle"));
  expect(text()).toContain("This is the newest version");
});

test("nothing answers: the card stays, with Try again", async () => {
  await fail(mockCalls[0]);
  await fail(mockCalls[1]);
  expect(el("update-card")).not.toBeNull();
  expect(el("update-retry")).not.toBeNull();
});

test("GitHub couldn't be reached by the server: Try again too", async () => {
  await answer(mockCalls[0], QUICK);
  await answer(mockCalls[1], { ...QUICK, latest: "", update_available: false });
  expect(el("update-retry")).not.toBeNull();
});

test("a version that waits is called that; approving it checks again by itself", async () => {
  localStorage.setItem("master_token", "x");
  await answer(mockCalls[0], QUICK);
  await answer(mockCalls[1], { ...QUICK, latest: "bbbbbbb", update_available: false, waits_for_approval: true });
  await click(el("update-card-toggle"));
  expect(el("update-status").textContent).toContain("waiting for your approval");
  expect(text()).not.toContain("This is the newest version");
  await type(el("release-pin-commit"), PIN);
  await type(box.querySelector('input[type="password"]'), "pw");
  await click([...box.querySelectorAll("button")].find((b) => b.textContent === "Approve this version"));
  expect(mockCalls[2].check).toBe(true);
  await answer(mockCalls[2], { ...QUICK, release_pin: PIN, latest: "bbbbbbb", update_available: true, waits_for_approval: false });
  expect(el("update-status").textContent).toContain("A new version is available");
});

test("an older check that answers late doesn't replace the newer one", async () => {
  localStorage.setItem("master_token", "x");
  await answer(mockCalls[0], QUICK);
  await click(el("update-card-toggle"));
  await type(el("release-pin-commit"), PIN);
  await type(box.querySelector('input[type="password"]'), "pw");
  await click([...box.querySelectorAll("button")].find((b) => b.textContent === "Approve this version"));
  await answer(mockCalls[2], { ...QUICK, release_pin: PIN, latest: "bbbbbbb", update_available: true, waits_for_approval: false });
  await answer(mockCalls[1], { ...QUICK, latest: "bbbbbbb", update_available: false, waits_for_approval: true });
  expect(el("update-status").textContent).toContain("A new version is available");
});

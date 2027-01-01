/* The Update Stockbook card shows at once; the look at GitHub (slow, may fail) goes on behind it. */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

let mockCalls, mockPut;
jest.mock("../lib/api", () => ({
  formatApiError: (d) => String(d),
  api: {
    get: (url, opts) => {
      if (url === "/master/security") return Promise.resolve({ data: { two_step: { on: true } } });
      if (url !== "/system/version") return Promise.resolve({ data: {} });
      return new Promise((resolve, reject) => {
        mockCalls.push({ check: !!opts?.params?.check, answer: (data) => resolve({ data }), fail: () => reject(new Error("no answer")) });
      });
    },
    put: (url, body) => mockPut(body),
  },
}));

jest.mock("../lib/quickUnlock", () => ({
  quickUnlockOn: () => !!global.mockTouch,
  quickApprove: (api, commit) => global.mockTouch(commit),
}));

const UpdateCard = require("./UpdateCard").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
const PIN = "b".repeat(40);
const WAITS = { latest: "bbbbbbb", update_available: false, waits_for_approval: true, newest: { commit: PIN, date: "2026-12-31", title: "Speak the item" } };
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
  mockPut = jest.fn((body) => Promise.resolve({ data: { release_pin: body.commit, started: body.update } }));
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

const waiting = async () => {
  localStorage.setItem("master_token", "x");
  await answer(mockCalls[0], { ...QUICK, release_pin: "a".repeat(40) });
  await answer(mockCalls[1], { ...QUICK, release_pin: "a".repeat(40), ...WAITS });
  await click(el("update-card-toggle"));
};

test("a waiting version shows its name; password and one button approve exactly that one and start it", async () => {
  await waiting();
  expect(el("update-status").textContent).toContain("waiting for your approval");
  expect(el("release-waiting").textContent).toBe("Speak the item2026-12-31 · bbbbbbb");
  expect(el("update-now")).toBeNull();
  expect(el("release-approve").disabled).toBe(true); // no password yet
  expect(box.querySelector('[aria-label="2-step code"]')).toBeNull(); // the Master password is enough
  await type(box.querySelector('input[type="password"]'), "pw");
  await click(el("release-approve"));
  expect(mockPut).toHaveBeenCalledWith({ commit: PIN, password: "pw", code: "", update: true });
  expect(el("update-status").textContent).toContain("Updating");
  expect(el("release-approve")).toBeNull();
});

test("Turn off is also there while a version waits, and Cancel goes back to approving", async () => {
  await waiting();
  await click(el("release-open"));
  expect(el("release-approve")).toBeNull();
  expect(box.querySelector('[aria-label="2-step code"]')).not.toBeNull();
  await click([...box.querySelectorAll("button")].find((b) => b.textContent === "Cancel"));
  expect(el("release-approve")).not.toBeNull();
});

test("a newer version came meanwhile: nothing starts, the new one is looked up and shown", async () => {
  await waiting();
  mockPut = jest.fn(() => Promise.reject({ response: { status: 409, data: { detail: "newer" } } }));
  await type(box.querySelector('input[type="password"]'), "pw");
  await click(el("release-approve"));
  expect(el("update-status").textContent).not.toContain("Updating");
  await answer(mockCalls[2], { ...QUICK, release_pin: "a".repeat(40), ...WAITS, newest: { commit: "c".repeat(40), date: "", title: "Even newer" } });
  expect(el("release-waiting").textContent).toContain("Even newer");
});

test("nothing waits: Turn off asks for the password first; an older check that answers late is ignored", async () => {
  localStorage.setItem("master_token", "x");
  await answer(mockCalls[0], { ...QUICK, release_pin: PIN });
  await click(el("update-card-toggle"));
  expect(box.querySelector('input[type="password"]')).toBeNull();
  await click(el("release-open"));
  await type(box.querySelector('input[type="password"]'), "pw");
  expect(el("release-off").disabled).toBe(true); // turning off also needs the 2-step code
  await type(box.querySelector('[aria-label="2-step code"]'), "123456");
  await click(el("release-off"));
  expect(mockPut).toHaveBeenCalledWith({ commit: "", password: "pw", code: "123456", update: false });
  await answer(mockCalls[2], { ...QUICK, latest: "bbbbbbb", update_available: true });
  await answer(mockCalls[1], { ...QUICK, release_pin: PIN, ...WAITS });
  expect(el("update-status").textContent).toContain("A new version is available");
});

describe("on a phone with fingerprint unlock", () => {
  const again = async () => { // drawn again, now on such a phone
    await act(async () => root.unmount());
    root = createRoot(box);
    mockCalls = [];
    await act(async () => { root.render(<UpdateCard />); });
    await answer(mockCalls[0], { ...QUICK, release_pin: "a".repeat(40) });
    await answer(mockCalls[1], { ...QUICK, release_pin: "a".repeat(40), ...WAITS });
    await click(el("update-card-toggle"));
  };
  afterEach(() => { delete global.mockTouch; });

  test("the fingerprint approves exactly the waiting version, without a password", async () => {
    global.mockTouch = jest.fn(() => Promise.resolve({ challenge: "q", signature: "s" }));
    await again();
    await click(el("release-touch"));
    expect(global.mockTouch).toHaveBeenCalledWith(PIN);
    expect(mockPut).toHaveBeenCalledWith({ commit: PIN, phone: { challenge: "q", signature: "s" }, update: true });
  });

  test("cancelling approves nothing and leaves the password", async () => {
    global.mockTouch = jest.fn(() => Promise.reject(Object.assign(new Error(""), { kind: "password" })));
    await again();
    await click(el("release-touch"));
    expect(mockPut).not.toHaveBeenCalled();
    expect(box.querySelector('input[type="password"]')).not.toBeNull();
  });
});

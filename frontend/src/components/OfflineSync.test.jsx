/* The offline note at the bottom steps out of the way after a few seconds; the small sign in the top bar and every
 * warning stay. */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

let mockWaiting, mockFailed, mockSaved;
jest.mock("../lib/offlineQueue", () => ({
  PHONE_FULL: "full", setQueueOwner: () => {}, flush: () => Promise.resolve(0),
  myWaiting: () => mockWaiting, mineWaiting: () => mockWaiting.length, failed: () => mockFailed,
  othersWaiting: () => 0, unknownOwner: () => 0, recentlySent: () => [], reviewUnknown: () => [],
}));
jest.mock("../lib/savedCopy", () => ({ isShowingSaved: () => mockSaved }));
jest.mock("../lib/medIndex", () => ({ medText: (name) => name || "" }));
jest.mock("../lib/keyboard", () => ({ useKeyboardOpen: () => false }));
jest.mock("../context/AuthContext", () => ({ useAuth: () => ({ user: mockUser }) }));
const mockUser = { id: "u1", role: "employee" };

const OfflineSync = require("./OfflineSync").default;
const OfflineSign = require("./OfflineSign").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root;
const el = (id) => box.querySelector(`[data-testid="${id}"]`);
const pass = (ms) => act(async () => { jest.advanceTimersByTime(ms); });
const entry = (key, safe = true) => ({ key, safe, body: { medicine_name: key }, saved_at: "2026-12-28T08:00:00Z" });
const waits = (list) => act(async () => { mockWaiting = list; window.dispatchEvent(new Event("stockbook-queue")); });
const saved = (on) => act(async () => { mockSaved = on; window.dispatchEvent(new CustomEvent("stockbook-saved-copy", { detail: on })); });
const open = async () => {
  box = document.createElement("div");
  document.body.appendChild(box);
  root = createRoot(box);
  await act(async () => { root.render(<><OfflineSign /><OfflineSync /></>); });
};

beforeEach(() => { jest.useFakeTimers(); mockWaiting = []; mockFailed = []; mockSaved = false; });
afterEach(async () => { await act(async () => root.unmount()); box.remove(); jest.useRealTimers(); });

test("online with nothing waiting: no note and no sign", async () => {
  await open();
  expect(el("offline-note")).toBeNull();
  expect(el("offline-sign")).toBeNull();
});

test("offline: the note goes after a few seconds, the sign with the number stays and opens the list", async () => {
  mockSaved = true;
  mockWaiting = [entry("TELISTA")];
  await open();
  expect(el("offline-note").textContent).toContain("1 waiting");
  await pass(4000);
  expect(el("offline-note")).not.toBeNull();
  await pass(1500);
  expect(el("offline-note")).toBeNull();
  await pass(120000);
  expect(el("offline-note")).toBeNull();
  expect(el("offline-sign").textContent).toBe("1");
  await act(async () => { el("offline-sign").click(); });
  expect(el("offline-panel").textContent).toContain("TELISTA");
});

test("one more entry waiting shows the note again for a few seconds; one less doesn't", async () => {
  mockSaved = true;
  await open();
  await pass(6000);
  await waits([entry("A"), entry("B")]);
  expect(el("offline-note").textContent).toContain("2 waiting");
  await pass(6000);
  expect(el("offline-note")).toBeNull();
  await waits([entry("B")]);
  expect(el("offline-note")).toBeNull();
  expect(el("offline-sign").textContent).toBe("1");
});

test("slow internet going on and off doesn't bring the note back every time", async () => {
  await open();
  await saved(true);
  expect(el("offline-note")).not.toBeNull();
  await pass(6000);
  await saved(false);
  expect(el("offline-sign")).toBeNull();
  await saved(true);
  expect(el("offline-note")).toBeNull();
  expect(el("offline-sign")).not.toBeNull();
  await saved(false);
  await pass(61000);
  await saved(true);
  expect(el("offline-note")).not.toBeNull();
});

test("back online with nothing waiting: the note and the sign go at once", async () => {
  mockSaved = true;
  await open();
  await saved(false);
  expect(el("offline-note")).toBeNull();
  expect(el("offline-sign")).toBeNull();
});

test("an entry that isn't safely stored keeps its warning until it is safe", async () => {
  mockSaved = true;
  mockWaiting = [entry("A", false), entry("B")];
  await open();
  await pass(600000);
  expect(el("offline-note")).toBeNull();
  expect(el("offline-unsafe").textContent).toContain("1 not safely stored");
  await waits([entry("A"), entry("B")]);
  expect(el("offline-unsafe")).toBeNull();
});

test("an entry the server refused keeps its warning", async () => {
  mockFailed = [{ ...entry("A"), refused: true, reason: "No such section" }];
  await open();
  await pass(600000);
  expect(el("offline-problems").textContent).toContain("1 couldn't be sent");
});

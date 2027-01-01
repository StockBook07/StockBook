/* The home screen says when Tally data is old; nothing when all is well, and it can be hidden for the day. */
import React from "react";
import { createRoot } from "react-dom/client";
import { act } from "react";

let mockHealth, mockSetUp;
jest.mock("../lib/api", () => ({ api: { get: () => Promise.resolve({ data: { health: mockHealth, set_up: mockSetUp } }) } }));
jest.mock("react-router-dom", () => ({ Link: ({ to, children }) => <a href={to}>{children}</a> }), { virtual: true });

const TallyNotice = require("./TallyNotice").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root;
const notice = () => box.querySelector('[data-testid="tally-notice"]');
const show = async () => {
  box = document.createElement("div");
  root = createRoot(box);
  await act(async () => { root.render(<TallyNotice />); });
};
beforeEach(() => { localStorage.clear(); mockSetUp = true; });
afterEach(() => act(() => root.unmount()));

test("says nothing when Tally is fine or was never connected", async () => {
  mockHealth = { ok: true, code: "ok", text: "Tally is up to date." };
  await show();
  expect(notice()).toBeNull();
  act(() => root.unmount());
  mockHealth = null;
  await show();
  expect(notice()).toBeNull();
});

test("warns, and stays hidden until tomorrow", async () => {
  mockHealth = { ok: false, code: "off", text: "Automatic sync is off.", last_good: "2026-12-13T09:51:00+00:00" };
  await show();
  expect(notice().textContent).toMatch(/Automatic sync is off\. Last full sync: .*2026/);
  await act(async () => { box.querySelector('[data-testid="tally-notice-hide"]').click(); });
  expect(notice()).toBeNull();
  act(() => root.unmount());
  await show();
  expect(notice()).toBeNull();
  act(() => root.unmount());
  localStorage.setItem("stockbook-tally-notice-hidden", new Date(Date.now() - 864e5).toDateString());
  await show();
  expect(notice()).not.toBeNull();
});

test("a shop that never connected Tally sees where to do it, until it is closed for good", async () => {
  mockHealth = null;
  mockSetUp = false;
  await show();
  const hint = () => box.querySelector('[data-testid="tally-hint"]');
  expect(hint().querySelector("a").getAttribute("href")).toBe("/admin/settings?find=tally connection");
  await act(async () => { box.querySelector('[data-testid="tally-hint-close"]').click(); });
  expect(hint()).toBeNull();
  act(() => root.unmount());
  await show();
  expect(hint()).toBeNull();
});

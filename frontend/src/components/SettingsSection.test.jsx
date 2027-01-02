/** An opened Settings card stays open when the app is minimised or another window is used,
 *  and starts closed again the next time Settings is opened. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";
import SettingsSection from "./SettingsSection";

let box, root;
const show = () => { root = createRoot(box); act(() => root.render(<SettingsSection id="tally" title="Tally connection"><p>Inside</p></SettingsSection>)); };
const isOpen = () => !!box.querySelector('[data-testid="tally-body"]');
const hide = (hidden) => act(() => {
  Object.defineProperty(document, "hidden", { value: hidden, configurable: true });
  document.dispatchEvent(new Event("visibilitychange"));
});

beforeEach(() => { global.IS_REACT_ACT_ENVIRONMENT = true; box = document.body.appendChild(document.createElement("div")); show(); });
afterEach(() => { act(() => root.unmount()); box.remove(); delete document.hidden; });

test("minimising and coming back leaves an opened card open, and a closed one closed", () => {
  hide(true); hide(false);
  expect(isOpen()).toBe(false);
  act(() => box.querySelector("button").click());
  hide(true);
  expect(isOpen()).toBe(true);
  hide(false);
  expect(isOpen()).toBe(true);
});

test("leaving Settings and coming back starts with the card closed", () => {
  act(() => box.querySelector("button").click());
  expect(isOpen()).toBe(true);
  act(() => root.unmount());
  show();
  expect(isOpen()).toBe(false);
});

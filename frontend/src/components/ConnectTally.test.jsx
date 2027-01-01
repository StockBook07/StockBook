/* Connect Tally: the file is downloaded only after the password; a connected computer can be disconnected. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockPost = jest.fn();
const mockDelete = jest.fn();
const mockError = jest.fn();
jest.mock("../lib/api", () => ({ api: { post: (...a) => mockPost(...a), delete: (...a) => mockDelete(...a) }, formatApiError: (d) => d || "error" }));
jest.mock("sonner", () => ({ toast: { error: (...a) => mockError(...a) } }));
const ConnectTally = require("./ConnectTally").default;
global.IS_REACT_ACT_ENVIRONMENT = true;

let box, root, clicked;
const show = async (props) => {
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
  await act(async () => { root.render(<ConnectTally {...props} />); });
};
const button = (text) => [...box.querySelectorAll("button")].find((b) => b.textContent.trim() === text);
const press = (text) => act(async () => { button(text).click(); });
const type = (value) => act(async () => {
  const el = box.querySelector("input");
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
});
beforeEach(() => {
  clicked = [];
  [mockPost, mockDelete, mockError].forEach((m) => m.mockReset());
  URL.createObjectURL = () => "blob:x";
  URL.revokeObjectURL = () => {};
  jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function save() { clicked.push(this.download); });
});
afterEach(() => { act(() => root.unmount()); box.remove(); jest.restoreAllMocks(); });

test("the file comes after the password", async () => {
  mockPost.mockResolvedValue({ data: "@echo off" });
  await show({ connected: false });
  await press("Connect Tally");
  expect(button("Download file").disabled).toBe(true);
  await type("pw");
  await press("Download file");
  expect(mockPost).toHaveBeenCalledWith("/tally/setup-file", { admin_password: "pw" });
  expect(clicked).toEqual(["Connect-Tally.bat"]);
  expect(box.textContent).toContain("Double-click it now");
});

test("a wrong password downloads nothing", async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: "Your own password is not right" } } });
  await show({ connected: false });
  await press("Connect Tally");
  await type("no");
  await press("Download file");
  expect(clicked).toEqual([]);
  expect(mockError).toHaveBeenCalledWith("Your own password is not right");
});

test("disconnecting asks first", async () => {
  const ask = jest.spyOn(window, "confirm").mockReturnValue(false);
  await show({ connected: true });
  await press("Disconnect");
  expect(mockDelete).not.toHaveBeenCalled();
  ask.mockReturnValue(true);
  mockDelete.mockResolvedValue({ data: {} });
  await press("Disconnect");
  expect(mockDelete).toHaveBeenCalledWith("/tally/connector");
});

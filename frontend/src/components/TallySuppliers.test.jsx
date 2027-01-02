/* New suppliers from Tally: shown only when there are some; save, rename or merge each one. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

let mockList;
const mockPost = jest.fn();
const mockToast = { success: jest.fn(), error: jest.fn() };
jest.mock("../lib/api", () => ({
  api: { get: (u) => Promise.resolve({ data: u === "/suppliers" ? [{ id: "s1", name: "KIRAN TRADERS" }] : mockList }), post: (...a) => mockPost(...a) },
  formatApiError: (x) => x,
}));
jest.mock("sonner", () => ({ toast: { success: (...a) => mockToast.success(...a), error: (...a) => mockToast.error(...a) } }));

const TallySuppliers = require("./TallySuppliers").default;

global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root;
const show = async (list) => {
  mockList = list;
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
  await act(async () => { root.render(<TallySuppliers />); });
  const o = box.querySelector("[data-testid=tally-suppliers-open]");
  if (o) await act(async () => { o.click(); });
};
const press = (text) => act(async () => { [...box.querySelectorAll("button")].find((b) => b.textContent === text).click(); });
beforeEach(() => { document.body.innerHTML = ""; mockPost.mockReset().mockResolvedValue({ data: [] }); mockToast.success.mockReset(); });
afterEach(() => act(() => root.unmount()));

test("nothing shows when every supplier is known", async () => {
  await show([]);
  expect(box.textContent).toBe("");
});

test("the one it looks like is offered, and a merge before the sync can be undone", async () => {
  await show([{ id: "", party: "KIRAN TRADER", name: "KIRAN TRADER", like: "s1" }]);
  expect(box.textContent).toContain("Probably the same as KIRAN TRADERS");
  await press("Merge with it");
  expect(mockPost).toHaveBeenCalledWith("/tally/new-suppliers", { action: "merge", party: "KIRAN TRADER", id: "", into_id: "s1" });
  await act(async () => { mockToast.success.mock.calls[0][1].action.onClick(); });
  expect(mockPost).toHaveBeenLastCalledWith("/tally/new-suppliers", { action: "undo", party: "KIRAN TRADER" });
});

test("save as it is, or under another name", async () => {
  const x = { id: "n1", party: "ZED", name: "ZED", like: "" };
  await show([x]);
  mockPost.mockResolvedValue({ data: [x] });
  await press("Save as new");
  expect(mockPost).toHaveBeenLastCalledWith("/tally/new-suppliers", { action: "save", party: "ZED", id: "n1", name: "ZED" });
  await press("Edit name");
  const input = box.querySelector("input");
  await act(async () => {
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(input, "ZED LTD");
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  await press("Save name");
  expect(mockPost).toHaveBeenLastCalledWith("/tally/new-suppliers", { action: "save", party: "ZED", id: "n1", name: "ZED LTD" });
});

test("merging one that a sync already added asks first", async () => {
  await show([{ id: "n1", party: "KIRAN TRADER", name: "KIRAN TRADER", like: "s1" }]);
  window.confirm = jest.fn(() => false);
  await press("Merge with it");
  expect(window.confirm).toHaveBeenCalled();
  expect(mockPost).not.toHaveBeenCalled();
});

test("delete asks first, and a deleted one can be brought back", async () => {
  await show([{ id: "", party: "ZED", name: "ZED", like: "" }, { id: "", party: "OLD ONE", name: "OLD ONE", like: "", deleted: true }]);
  expect(box.textContent).toContain("New suppliers from Tally (1)");
  window.confirm = jest.fn(() => false);
  await press(" Delete");
  expect(mockPost).not.toHaveBeenCalled();
  window.confirm = jest.fn(() => true);
  mockPost.mockResolvedValue({ data: [{ id: "", party: "ZED", name: "ZED", like: "", deleted: true }] });
  await press(" Delete");
  expect(mockPost).toHaveBeenLastCalledWith("/tally/new-suppliers", { action: "delete", party: "ZED", id: "" });
  await press("Bring back");
  expect(mockPost).toHaveBeenLastCalledWith("/tally/new-suppliers", { action: "undo", party: "ZED" });
});

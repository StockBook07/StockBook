/* Export your data: without phone numbers by itself; with them only after the warning and the password. */
import React, { act } from "react";
import { createRoot } from "react-dom/client";

const mockPost = jest.fn();
const mockSave = jest.fn();
const mockError = jest.fn();
jest.mock("../lib/api", () => ({ api: { post: (...a) => mockPost(...a) }, formatApiError: (d) => d }));
jest.mock("../lib/device", () => ({ saveDownload: (...a) => mockSave(...a) }));
jest.mock("sonner", () => ({ toast: { error: (...a) => mockError(...a) } }));

const DataExportCard = require("./DataExportCard").default;
global.IS_REACT_ACT_ENVIRONMENT = true;
let box, root;
const at = (id) => box.querySelector(`[data-testid="${id}"]`);
const click = (id) => act(async () => { at(id).click(); });
const type = (id, v) => act(async () => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(at(id), v);
  at(id).dispatchEvent(new Event("input", { bubbles: true }));
});
beforeEach(async () => {
  [mockPost, mockSave, mockError].forEach((m) => m.mockReset());
  mockPost.mockResolvedValue({ data: "zip", headers: { "content-disposition": "attachment; filename=stockbook-data-2027-01-02_1200.zip" } });
  box = document.body.appendChild(document.createElement("div"));
  root = createRoot(box);
  await act(async () => { root.render(<DataExportCard />); });
  if (!at("export-make")) await click("data-export-card-toggle");
});
afterEach(() => { act(() => root.unmount()); box.remove(); });

test("the usual export leaves phone numbers out", async () => {
  expect(at("export-warning")).toBeNull();
  await click("export-make");
  expect(mockPost.mock.calls[0].slice(0, 2)).toEqual(["/export/data", { customer_phones: false, admin_password: "" }]);
  expect(mockSave).toHaveBeenCalledWith("zip", "stockbook-data-2027-01-02_1200.zip", "application/zip");
});

test("phone numbers need the warning and the password, and only for this one export", async () => {
  await click("export-phones");
  expect(at("export-warning").textContent).toMatch(/private information/);
  expect(at("export-make").disabled).toBe(true);
  await type("export-password", "mine");
  await click("export-make");
  expect(mockPost.mock.calls[0][1]).toEqual({ customer_phones: true, admin_password: "mine" });
  expect(at("export-phones").checked).toBe(false);
  expect(at("export-warning")).toBeNull();
});

test("an error inside the file answer is shown", async () => {
  mockPost.mockRejectedValue({ response: { data: { text: async () => '{"detail":"Your own password is not right"}' } } });
  await click("export-make");
  expect(mockError).toHaveBeenCalledWith("Your own password is not right");
  expect(mockSave).not.toHaveBeenCalled();
});

/* The medicine chosen for a wrongly heard name comes first the next time. */
let mockGet;
jest.mock("./api", () => ({ api: { get: (...a) => mockGet(...a) } }));
const { refreshMedicines } = require("./medIndex");
const { suggestHere } = require("./suggest");
const { rememberHeard, heardAs, forgetHeard } = require("./heard");
const names = (q) => suggestHere(q, 6).map((m) => m.name);

beforeAll(async () => {
  mockGet = async () => ({ data: { v: "1", items: ["CORBIS 5", "CORBIS 2.5", "KEPPRA 500", "ZATHRIN 500", "ZATHRIN 250", "CETZINE", "PAN 40"].map((n, i) => [`m${i}`, n, ""]) } });
  await refreshMedicines(true);
});
beforeEach(() => forgetHeard());

test("even a name written quite differently is found once it was chosen", () => {
  expect(names("Keeps 5")[0]).not.toBe("CORBIS 5");
  rememberHeard("Keeps 5", "CORBIS 5");
  expect(names("Keeps 5")[0]).toBe("CORBIS 5");
  expect(names("keeps 2.5")[0]).toBe("CORBIS 2.5"); // the strength said now counts
  expect(suggestHere("Keeps 5").every((m) => m.near)).toBe(true); // still only offered, never taken by Enter
});
test("the latest choice counts", () => {
  rememberHeard("Zethrin 500", "CETZINE");
  expect(names("Zethrin 500")[0]).toBe("CETZINE");
  rememberHeard("Zethrin 500", "ZATHRIN 500");
  expect(names("Zethrin 500")[0]).toBe("ZATHRIN 500");
  expect(names("Zethrin 250")[0]).toBe("ZATHRIN 250");
});
test("a medicine no longer in the list is not shown", () => {
  rememberHeard("Keeps 5", "DELETED 5");
  expect(names("Keeps 5")).not.toContain("DELETED 5");
});
test("kept on the device, and forgotten on log out", () => {
  rememberHeard("Keeps 5", "CORBIS 5");
  expect(localStorage.getItem("sb-heard")).toContain("CORBIS 5");
  window.dispatchEvent(new CustomEvent("stockbook-forget"));
  expect(heardAs("Keeps 5")).toBe(null);
  expect(localStorage.getItem("sb-heard")).toBe(null);
});

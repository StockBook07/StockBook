/* Suggestions: names with the typed words first, then sound-alikes, then the server's nearly-spelt names. */
let mockGet;
jest.mock("./api", () => ({ api: { get: (...a) => mockGet(...a) } }));
const { refreshMedicines } = require("./medIndex");
const { withNear, suggestHere } = require("./suggest");
const names = (l) => l.map((m) => `${m.near ? "~" : ""}${m.name}`);

beforeAll(async () => {
  mockGet = async () => ({ data: { v: "1", items: ["INDITEL 40", "INDERAL 40 TAB", "DOLO 650", "PAN 40"].map((n, i) => [`m${i}`, n, ""]) } });
  await refreshMedicines(true);
});

test("the server only knew INDERAL: INDITEL comes first, and its MRP is kept", () => {
  const got = withNear("In detail 40", [{ id: "m1", name: "INDERAL 40 TAB", company: "", last_mrp: "50" }]);
  expect(names(got)).toEqual(["~INDITEL 40", "~INDERAL 40 TAB"]);
  expect(got[1].last_mrp).toBe("50");
});
test("a name with the typed words is not marked", () => {
  expect(names(suggestHere("dolo 650"))[0]).toBe("DOLO 650");
});
test("names in Hindi letters and number words", () => {
  expect(names(suggestHere("इन डिटेल 40"))[0]).toBe("~INDITEL 40");
  expect(names(suggestHere("Pan forty"))[0]).toBe("~PAN 40");
});
test("three letters are not enough", () => expect(suggestHere("ind").every((m) => !m.near)).toBe(true));

/* The medicine list kept on the device for instant search: gone when the login changes. */
let mockGet;
jest.mock("./api", () => ({ api: { get: (...a) => mockGet(...a) } }));

const list = (v, ...names) => ({ data: { v, items: names.map((n, i) => [`${v}${i}`, n, ""]) } });
const flush = () => new Promise((r) => setTimeout(r, 0));
let med, clearSavedCopies;
beforeEach(() => {
  jest.resetModules();
  localStorage.clear();
  med = require("./medIndex");
  ({ clearSavedCopies } = require("./savedCopy"));
});

test("log out empties the list in memory and on the phone", async () => {
  mockGet = async () => list("a", "DOLO 650");
  await med.refreshMedicines();
  expect(med.searchMedicines("dolo").map((m) => m.name)).toEqual(["DOLO 650"]);
  expect(localStorage.getItem("sb-meds")).toBeTruthy();
  await clearSavedCopies();
  expect(localStorage.getItem("sb-meds")).toBeNull();
  expect(med.searchMedicines("dolo")).toBeNull();
});

test("an answer asked for before the log out is thrown away", async () => {
  let answer;
  mockGet = () => new Promise((r) => { answer = r; });
  const first = med.refreshMedicines();
  await clearSavedCopies();
  mockGet = async (_, { params }) => { expect(params.v).toBeUndefined(); return list("b", "CROCIN"); };
  await med.refreshMedicines();
  answer(list("a", "SECRET OF SHOP A"));
  await first;
  await flush();
  expect(med.searchMedicines("secret")).toEqual([]);
  expect(med.searchMedicines("crocin").map((m) => m.name)).toEqual(["CROCIN"]);
  expect(localStorage.getItem("sb-meds")).not.toContain("SECRET");
});

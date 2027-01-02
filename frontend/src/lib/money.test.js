import { addMoney, paise, rupees } from "./money";

test("money is exact to the paisa, and half a paisa goes up", () => {
  expect([0.29, 1.005, 2.675, -1.005, "12.5", null, "x"].map(paise)).toEqual([29, 101, 268, -101, 1250, 0, 0]);
  expect(addMoney(Array(41).fill(0.1))).toBe(4.1);
  expect(addMoney([0.1, 0.2])).toBe(0.3);
  expect([rupees(1.005), rupees(500), rupees(1234567.5)]).toEqual(["1.01", "500", "12,34,567.50"]);
});

// The server's test reads the same file: the same text must mean the same number on both sides
const TYPED = JSON.parse(require("fs").readFileSync(require("path").join(__dirname, "../../../backend/tests/typed_numbers.json"), "utf8"));
test("typed numbers mean the same here and on the server", () => {
  const { typedPrice, typedCount, linePaise } = require("./money");
  const num = (x) => (x === null ? null : Number(x));
  for (const [read, kind] of [[typedPrice, "price"], [typedCount, "count"]])
    expect(TYPED[kind].map(([t]) => [t, num(read(t))])).toEqual(TYPED[kind].map(([t, n]) => [t, num(n)]));
  expect(TYPED.line.map(([p, q]) => [p, q, linePaise(p, q)])).toEqual(TYPED.line);
});

test("a list says what it could not count, and a comma never makes an amount smaller", () => {
  const { lineTotal, lineProblem, typedAmount } = require("./money");
  expect(lineTotal([{ mrp: "33.33", quantity: ".5" }, { mrp: ".", quantity: "2" }, { mrp: "", quantity: "2" }, { mrp: "20", quantity: "10+1" }])).toEqual({ amount: 16.67, notCounted: 3 });
  expect([{ mrp: ".", quantity: "2" }, { mrp: "" }, { mrp: "20", quantity: "10+1" }, { mrp: "20" }].map(lineProblem)).toEqual(["Check MRP", "No MRP", "Check quantity", ""]);
  expect(["1,250", ".5", "0", "", "12abc", "1,5"].map(typedAmount)).toEqual([1250, 0.5, null, null, null, null]);
});

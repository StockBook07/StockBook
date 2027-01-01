import { addMoney, paise, rupees } from "./money";

test("money is exact to the paisa, and half a paisa goes up", () => {
  expect([0.29, 1.005, 2.675, -1.005, "12.5", null, "x"].map(paise)).toEqual([29, 101, 268, -101, 1250, 0, 0]);
  expect(addMoney(Array(41).fill(0.1))).toBe(4.1);
  expect(addMoney([0.1, 0.2])).toBe(0.3);
  expect([rupees(1.005), rupees(500), rupees(1234567.5)]).toEqual(["1.01", "500", "12,34,567.50"]);
});

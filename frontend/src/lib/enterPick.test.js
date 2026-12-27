import { enterPick } from "./enterPick";

const LIST = ["Alkem", "Alkem Labs", "Cipla", "Intermed", "Sun  Pharma"];

test("takes the first name starting with the typed letters", () => {
  expect(enterPick(LIST, "Alk")).toBe(0);
  expect(enterPick(LIST, "alkem l")).toBe(1);
  expect(enterPick(LIST, " sun ph")).toBe(4);
});
test("needs 2 letters", () => {
  expect(enterPick(LIST, "")).toBe(-1);
  expect(enterPick(LIST, "  ")).toBe(-1);
  expect(enterPick(LIST, "A")).toBe(-1);
});
test("a name that only contains the letters is not taken", () => {
  expect(enterPick(LIST, "med")).toBe(-1);
});
test("a full name already in the list stays, even when a longer one follows", () => {
  expect(enterPick(LIST, "alkem")).toBe(-1);
  expect(enterPick(["Alkem Labs"], "ALKEM", LIST)).toBe(-1); // the box hides the exact name from its lines
});

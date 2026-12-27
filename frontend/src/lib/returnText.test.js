/* The return list as a message: with each day's date, or only today's date. */
import { returnText, datesShown, saveDatesShown } from "./returnText";

jest.mock("./daily", () => ({ withShloka: (t) => t }));

const items = [
  { quantity: "3", medicine_name: "CROCIN", mrp: "40.00", created_at: "2026-12-09T06:00:00+00:00" },
  { quantity: "2*15", medicine_name: "REJOINT-T", mrp: "120.00", created_at: "2026-12-04T06:00:00+00:00" },
];
const today = new Date(2026, 11, 27);

test("dates hidden: only today's date, items oldest first", () => {
  expect(returnText("Garg Pharma", items, false, today)).toBe(
    "Return List\n*Garg Pharma*\n27 December 2026\n\n2*15  REJOINT-T  120.00\n3  CROCIN  40.00");
});

test("dates shown: each day above its items, as before", () => {
  expect(returnText("Garg Pharma", items, true, today)).toBe(
    "Return List\n*Garg Pharma*\n\n*4 December 2026*\n2*15  REJOINT-T  120.00\n\n*9 December 2026*\n3  CROCIN  40.00");
});

test("hidden at first, then the choice is remembered on this device", () => {
  localStorage.clear();
  expect(datesShown()).toBe(false);
  saveDatesShown(true);
  expect(datesShown()).toBe(true);
  saveDatesShown(false);
  expect(datesShown()).toBe(false);
});

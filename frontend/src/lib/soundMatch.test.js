/* Names a voice keyboard writes as ordinary words are found by their sound. */
import { numbersInWords, soundMatches } from "./soundMatch";
const NAMES = ["INDITEL 40", "INDITEL 80", "INDERAL 40 TAB", "INDERAL LA 40", "DOLO 650", "PAN 40", "PAN D", "ZERODOL SP", "LASIX 40",
  "TELMA 40", "AUGMENTIN 625 DUO", "MONTEK LC", "MONTAIR LC", "ECOSPRIN 75", "THYRONORM 50", "STAMLO 5", "CROCIN 500"];
const found = (q, names = NAMES) => soundMatches(q, names.map((name) => ({ name }))).map((r) => r.name);

test.each([
  ["In detail 40", "INDITEL 40"], ["In detail 40.", "INDITEL 40"], ["INDITIL 40", "INDITEL 40"], ["Inditel forty", "INDITEL 40"],
  ["In detail eighty", "INDITEL 80"], ["इन डिटेल 40", "INDITEL 40"], ["Dollar 650", "DOLO 650"], ["Dolo six fifty", "DOLO 650"],
  ["Dolo 6 50", "DOLO 650"], ["डोलो 650", "DOLO 650"], ["Pan forty", "PAN 40"], ["Zero doll SP", "ZERODOL SP"], ["Lay six 40", "LASIX 40"],
  ["Tell my 40", "TELMA 40"], ["Augment in six twenty five", "AUGMENTIN 625 DUO"], ["Mon take LC", "MONTEK LC"], ["Croissant 500", "CROCIN 500"],
])("%s -> %s first", (said, name) => expect(found(said)[0]).toBe(name));

test("a look-alike name stays in the list, lower down", () => {
  expect(found("In detail 40")).toEqual(expect.arrayContaining(["INDITEL 40", "INDERAL 40 TAB"]));
});
test("words like TAB and MG in the name change nothing", () => {
  for (const n of ["INDITEL TAB 40MG", "TAB INDITEL 40", "INDITEL-40 TABLETS"]) expect(found("In detail 40", ["INDERAL LA 40", n])[0]).toBe(n);
});
test("nothing for words that are no medicine here", () => {
  for (const q of ["Good morning", "xyzq", "40", "", "ab"]) expect(found(q)).toEqual([]);
});
test("numbers in words", () => {
  const n = (t) => numbersInWords(t.split(" ")).join(" ");
  expect(n("dolo six fifty")).toBe("dolo 650");
  expect(n("x six twenty five")).toBe("x 625");
  expect(n("x five hundred")).toBe("x 500");
  expect(n("x one hundred and twenty five")).toBe("x 125");
  expect(n("x twenty five")).toBe("x 25");
  expect(n("x one thousand")).toBe("x 1000");
  expect(n("salt and pepper")).toBe("salt and pepper");
});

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

// Written by sound alone, as a voice keyboard may do it, in a list with many names close to each other
const SHOP = ["PIOZ 15", "PIOZ 30", "PIOGLAR 15", "PIOGLIT 30", "PAUSE 500", "ZIFI 200", "ZENTEL", "JARDIANCE 10", "JALRA M", "GELUSIL", "GEMER 1", "XYLOCAINE", "XARELTO 10",
  "MAHACEF 200", "TOPCEF 200", "MONOCEF 1GM", "CEFIX", "ADVENT 625", "BACTRIM DS", "SIZODON", "DEFCORT 6", "IBUGESIC PLUS", "WIKORYL", "CHYMORAL FORTE", "CHESTON COLD",
  "CARDACE 5", "ESOZ 40", "DUPHASTON", "RIVOTRIL", "ECONORM", "NOVELON", "SOLVIN COLD", "PENEGRA", "AZITHRAL 500", "PACITANE", "PHEXIN 500", "GLYCIPHAGE 500", "WYSOLONE 10", ...NAMES];
test.each([
  ["PYOJ", "PIOZ 15"], ["Pyoj 30", "PIOZ 30"], ["Payoj 15", "PIOZ 15"], ["Payoge 15", "PIOZ 15"], ["पायोज 15", "PIOZ 15"], ["पियोज़ 30", "PIOZ 30"],
  ["Jifi 200", "ZIFI 200"], ["Jental", "ZENTEL"], ["Zardiance 10", "JARDIANCE 10"], ["Jelusil", "GELUSIL"], ["Zylo cane", "XYLOCAINE"], ["Kymoral forte", "CHYMORAL FORTE"],
  ["my house of 200", "MAHACEF 200"], ["my know safe 1 GM", "MONOCEF 1GM"], ["odd went 625", "ADVENT 625"], ["backed rhyme DS", "BACTRIM DS"], ["edges 40", "ESOZ 40"],
  ["do fast in", "DUPHASTON"], ["abuse sick plus", "IBUGESIC PLUS"], ["pen agree", "PENEGRA"], ["fexin 500", "PHEXIN 500"], ["glycifage 500", "GLYCIPHAGE 500"],
])("by pronunciation: %s -> %s first", (said, name) => expect(found(said, SHOP)[0]).toBe(name));

test.each([["GF 200", "ZIFI 200"], ["G F 200", "ZIFI 200"], ["G.F. 200", "ZIFI 200"], ["ZF 200", "ZIFI 200"], ["GF", "ZIFI 200"], ["gf 200", "ZIFI 200"], ["Giphi 200", "ZIFI 200"], ["Gfi 200", "ZIFI 200"]])(
  "a name written as letters: %s -> %s first", (said, name) => expect(found(said, SHOP)[0]).toBe(name));
test("the same when the medicine itself is spelt GIFI or GIPHY", () => {
  for (const n of ["GIFI 200", "GIPHY 200"]) expect(found("GF 200", [n, ...NAMES])[0]).toBe(n);
});

test("names made of letters, names beginning with X, and very short names with their strength", () => {
  const list = [...NAMES, "HCQS 200", "XTOR 10", "TAYO 60", "TAYO 90", "ZATHRIN 500", "ZATHRIN 250", "CETZINE"];
  for (const [said, name] of [["Each seek yes 200", "HCQS 200"], ["X tor 10", "XTOR 10"], ["To 60", "TAYO 60"], ["Zethrin 500", "ZATHRIN 500"], ["Zethrin 250", "ZATHRIN 250"]]) {
    expect([said, found(said, list)[0]]).toEqual([said, name]);
  }
  expect(found("To", list)).toEqual([]);
});

test("strict: a match filled in without asking is never a far one", () => {
  const rows = ["CLOBEN G", "ZOVIRAX", "CYPON"].map((name) => ({ name }));
  expect(soundMatches("So bring", rows, 1)).toHaveLength(1);
  expect(soundMatches("So bring", rows, 1, { strict: true })).toEqual([]);
});

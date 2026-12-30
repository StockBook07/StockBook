/* The Paste list box: written lists as before, and lists said in one go into a voice keyboard. */
import { parsePastedList, splitItems } from "./pasteList";
const read = (t, known) => parsePastedList(t, known).map((r) => [r.name, r.qty]);

test.each([
  ["Dolo 650 - 2\nPan 40 - 1 strip", [["Dolo 650", "2"], ["Pan 40", "1 strip"]]],
  ["Liv 52 (Himalaya) - 1", [["Liv 52", "1"]]],
  ["Telvas AM —", [["Telvas AM", "Nil"]]],
  ["Acizap D - 1LB", [["Acizap D", "1"]]],
  ["| 1 | Dolo 650 | 2 |", [["Dolo 650", "2"]]],
  ["Dolo 650\t2", [["Dolo 650", "2"]]],
  ["3. Liv 52 – 1", [["Liv 52", "1"]]],
  ["Crocin x2", [["Crocin", "2"]]],
  ["Dolo 650, 2", [["Dolo 650", "2"]]],
  ["Dolo 650, 2 strips", [["Dolo 650", "2 strips"]]],
  ["Syp. Ascoril - 1", [["Syp. Ascoril", "1"]]],
  ["Liv 52 (Himalaya, India) - 1", [["Liv 52", "1"]]],
  ["Volini 30 tube", [["Volini", "30 tube"]]],
])("written: %j", (text, items) => expect(read(text)).toEqual(items));

test.each([
  ["In detail 40, Dolo 650, Pan 40", [["In detail 40", ""], ["Dolo 650", ""], ["Pan 40", ""]]],
  ["In detail 40. Dolo 650. Pan 40.", [["In detail 40", ""], ["Dolo 650", ""], ["Pan 40", ""]]],
  ["In detail 40 2 strips. Dolo 650 one strip.", [["In detail 40", "2 strips"], ["Dolo 650", "1 strip"]]],
  ["Dolo 650, 2 strips, Pan 40, 1 strip", [["Dolo 650", "2 strips"], ["Pan 40", "1 strip"]]],
  ["Dolo 650 - 2, Pan 40 - 1", [["Dolo 650", "2"], ["Pan 40", "1"]]],
  ["Dolo 650 do patta", [["Dolo 650", "2 strips"]]],
  ["Pan 40 khatam", [["Pan 40", "Nil"]]],
  ["इन डिटेल 40, डोलो 650", [["इन डिटेल 40", ""], ["डोलो 650", ""]]],
])("said in one go: %j", (text, items) => expect(read(text)).toEqual(items));

test("a name chosen from the suggestions is taken whole", () => {
  expect(read("INDITEL-H 40", ["INDITEL-H 40"])).toEqual([["INDITEL-H 40", ""]]);
  expect(read("INDITEL-H 40 - 2, Dolo 650", ["INDITEL-H 40"])).toEqual([["INDITEL-H 40", "2"], ["Dolo 650", ""]]);
  expect(read("INDITEL-H 40 two strips", ["INDITEL-H 40"])).toEqual([["INDITEL-H 40", "2 strips"]]);
  expect(read("GEL, COOL 5 —", ["GEL, COOL 5"])).toEqual([["GEL, COOL 5", "Nil"]]);
});

test("the pieces are exactly as written", () => {
  expect(splitItems("In detail 40, Dolo  650 - 2")).toEqual(["In detail 40", "Dolo  650 - 2"]);
});

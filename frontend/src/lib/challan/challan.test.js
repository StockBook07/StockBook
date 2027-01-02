import { companyAndPack, packOf, parseChallan } from "./challanParse";
import { boxesFromMap, lettersOf, resize, smallestBox, turn } from "./textReader";

// A made-up challan: every cell where a printer would put it, then the paper is tilted and bent
const COLS = { SN: 40, "ITEM NAME": 120, PACK: 620, MFD: 760, QTY: 900, BATCH: 1000, EXPIRY: 1200, RATE: 1350, "M.R.P.": 1480, AMOUNT: 1640 };
const cell = (text, x, y, extra = {}) => ({ text, sure: 0.98, low: 0.95, gap: 1.5, l: x, y, h: 34, w: text.length * 17, ...extra });
const bend = (cells, slope = 0.03, curl = 0.00002) => cells.map(({ l, y, w, h, ...c }) => {
  const x = l + w / 2, s = slope + 2 * curl * x, n = Math.hypot(1, s);
  return { ...c, box: { cx: x, cy: y + slope * x + curl * x * x, w, h, ux: 1 / n, uy: s / n } };
});
const top = [cell("CHALLAN", 800, 20), cell("SAMPLE PHARMA", 700, 70, { h: 60, w: 520 }), cell("M/S : SOME SHOP", 60, 130), ...Object.entries(COLS).map(([t, x]) => cell(t, x, 300))];
const line = (y, v, extra = {}) => Object.entries(v).map(([k, t]) => cell(t, COLS[k], y, extra[k]));
const ITEMS = [
  ...line(360, { SN: "1", "ITEM NAME": "SACUTAN 50", PACK: "1X14 TAB", MFD: "GLEN", QTY: "2.00", BATCH: "6RG15B", EXPIRY: "08/28", RATE: "171.00", "M.R.P.": "225.70", AMOUNT: "342.00" }),
  ...line(420, { SN: "2", PACK: "IX15", MFD: "NOVARTI", QTY: "4.00", BATCH: "26S3G", EXPIRY: "08/28", RATE: "330.58", "M.R.P.": "433.89", AMOUNT: "1322.32" }),
  cell("GALVUSMET 50/1000", 120, 405), cell("MG TAB", 120, 440),
];
const names = (r) => r.items.map((i) => i.name);

test("reads the columns of a tilted, bent paper; a name on two lines is one name", () => {
  for (const [slope, curl] of [[0, 0], [0.03, 0.00002], [-0.04, 0.00001]]) {
    const r = parseChallan(bend([...top, ...ITEMS, cell("TOTAL", 1300, 520), cell("3468.37", 1640, 520)], slope, curl));
    expect(r.supplier).toBe("SAMPLE PHARMA");
    expect(r.items.map((i) => [i.name, i.pack, i.mrp, i.company, i.check])).toEqual([
      ["SACUTAN 50", "14", "225.70", "GLEN", []], ["GALVUSMET 50/1000 MG TAB", "15", "433.89", "NOVARTI", []]]);
  }
});

test("a line whose MRP was not read is still shown, marked for checking", () => {
  const r = parseChallan(bend([...top, ...ITEMS.filter((c) => c.text !== "225.70")]));
  expect(names(r)).toEqual(["SACUTAN 50", "GALVUSMET 50/1000 MG TAB"]);
  expect(r.items[0].mrp).toBe("");
  expect(r.items[0].check).toContain("mrp");
});

test("what may be misread is marked", () => {
  const one = (name, extra = {}, v = {}, more = {}) => parseChallan(bend([...top, ...ITEMS, ...line(480, { SN: "3", "ITEM NAME": name, EXPIRY: "08/28", RATE: "10.00", "M.R.P.": "20.00", ...v }, { "ITEM NAME": extra, ...more })])).items[2].check;
  expect(one("S-CITONAZ 10MG TAB")).toEqual([]);
  expect(one("S-CITONAZ IOMG TAB")).toEqual(["name"]);         // letters where a number belongs
  expect(one("HYPONAT 0 15 TAB")).toEqual(["name"]);
  expect(one("HYPONAT 15 TAB", { gap: 4 })).toEqual(["name"]); // something between the words was not read
  expect(one("DOLO 650", { low: 0.3 })).toEqual(["name"]);
  expect(one("DOLO 650", {}, { RATE: "25.00" })).toEqual(["mrp"]); // costs more than its MRP
  expect(one("DOLO 650", {}, {}, { "M.R.P.": { low: 0.5 } })).toEqual(["mrp"]);
});

test("the old MRP column is not taken for the MRP; cells printed together are taken apart", () => {
  const heads = [cell("Qty.", 40, 300), cell("Pack", 140, 300), cell("Product Name", 300, 300), cell("HSN", 700, 300), cell("Mfr", 840, 300), cell("Exp", 1000, 300), cell("M.R.P", 1150, 300), cell("OLD MRP", 1400, 300)];
  const r = parseChallan(bend([...top.slice(0, 3), ...heads, cell("10+11*10", 40, 360), cell("NIFTAS TAB", 300, 360), cell("30049GERMAN", 700, 360), cell("9/29", 1000, 360), cell("122.01", 1150, 360), cell("118.00", 1400, 360),
    cell("8 1*10", 40, 420, { w: 170 }), cell("DOLO 650", 300, 420), cell("300490", 700, 420), cell("9/29", 1000, 420), cell("30.00", 1150, 420), cell("29.00", 1400, 420)]));
  expect(r.items.map((i) => [i.name, i.pack, i.mrp, i.company])).toEqual([["NIFTAS TAB", "10", "122.01", "GERMAN"], ["DOLO 650", "10", "30.00", ""]]);
});

test("a paper without printed headings (handwritten) gives no medicines", () => {
  expect(parseChallan([]).items).toEqual([]);
  const r = parseChallan(bend([...top.slice(0, 3), cell("4x15 V.1dOun", 60, 360), cell("2x10 Itzone", 60, 420), cell("187.2", 1480, 360)]));
  expect(r).toMatchObject({ supplier: "SAMPLE PHARMA", items: [], found: false });
});

test("packing as Stockbook keeps it", () => {
  expect(["1X15", "IX15", "1*14", "1X14 TAB", "10TAB", "15ML", "10", "6 IN15", "1X100 ML", ""].map(packOf)).toEqual(["15", "15", "14", "14", "10", "15ML", "10", "15", "100 ML", ""]);
});

test("pictures: turned by quarters, made smaller", () => {
  const img = { width: 3, height: 2, data: new Uint8ClampedArray(24).map((_, i) => (i % 4 === 3 ? 255 : Math.floor(i / 4) * 10)) };
  const reds = (p) => Array.from({ length: p.width * p.height }, (_, i) => p.data[i * 4]);
  expect(reds(turn(img, 1))).toEqual([30, 0, 40, 10, 50, 20]);
  expect(reds(turn(turn(img, 1), 3))).toEqual(reds(img));
  expect(reds(turn(img, 2))).toEqual([50, 40, 30, 20, 10, 0]);
  expect(resize(img, 1, 1).data[0]).toBe(25);
});

test("text pieces: tilted box, and letters from the model's answer", () => {
  const b = smallestBox([[0, 0], [100, 10], [99, 20], [-1, 10]]);
  expect(b.w).toBeCloseTo(100.5, 0); expect(b.uy / b.ux).toBeCloseTo(0.1, 2);
  const W = 60, map = new Float32Array(W * 30);
  for (let y = 10; y < 18; y++) for (let x = 5; x < 45; x++) map[y * W + x] = 0.9;
  const [box, ...rest] = boxesFromMap(map, W, 30);
  expect(rest).toEqual([]); expect(box.cx).toBeCloseTo(25); expect(box.cy).toBeCloseTo(14); expect(box.w).toBeGreaterThan(40);
  const abc = ["", "A", "B"], says = [1, 1, 0, 1, 2], data = new Float32Array(15);
  says.forEach((k, t) => { data[t * 3 + k] = t === 4 ? 0.5 : 0.9; });
  const r = lettersOf(data, 5, 3, abc);
  expect(r.text).toBe("AAB"); expect(r.low).toBeCloseTo(0.5);
});

test("the supplier is not the address, even when it is printed as big; other lines are kept to compare with the list", () => {
  const r = parseChallan(bend([...top, cell("SOME STREET, OLD GATE", 60, 230, { h: 62, w: 600 }), cell("SECOND NAME", 60, 180), ...ITEMS]));
  expect(r.supplier).toBe("SAMPLE PHARMA");
  expect(r.otherNames).toEqual(["SECOND NAME"]);
});

test("marks printed around an item are not part of its name, company, packing or MRP", () => {
  const r = parseChallan(bend([...top,
    ...line(360, { SN: "1", "ITEM NAME": "##LASIX TAB", PACK: "*1X15", MFD: "#SANOFI", RATE: "11.61", "M.R.P.": "*14.51", AMOUNT: "348.30" }),
    ...line(420, { SN: "2", "ITEM NAME": "* LIV.52 D/S (NEW)*", PACK: "1x100M", MFD: "G S K", RATE: "72.84", "M.R.P.": "91.78", AMOUNT: "437.04" }),
    ...line(480, { SN: "3", "ITEM NAME": "~CIPLOX-D+ 0.3%", PACK: "1X10", MFD: "DR. REDDY'S", RATE: "20.00", "M.R.P.": "30.00", AMOUNT: "20.00" })]));
  expect(r.items.map((i) => [i.name, i.company, i.pack, i.mrp])).toEqual([
    ["LASIX TAB", "SANOFI", "15", "14.51"], ["LIV.52 D/S (NEW)", "GSK", "100 ML", "91.78"], ["CIPLOX-D+ 0.3%", "DR. REDDYS", "10", "30.00"]]);
});

test("tax and amount columns are not taken for more medicines; pack, HSN and company in one piece are taken apart", () => {
  // Words above the headings that look like headings themselves ("GST NO") must not hide the real ones
  const r = parseChallan(bend([cell("GST NO.:", 60, 250), ...top, cell("TAX%", 1590, 300, { w: 40 }),
    ...line(360, { SN: "1", "ITEM NAME": "GASEX SYRUP", RATE: "114.28", AMOUNT: "114.28" }), cell("1x200M3004901HIMALAY", 620, 360, { w: 220 }), cell("150.00", 1480, 360), cell("5.0", 1590, 360, { w: 40 })]));
  expect(r.items.map((i) => [i.name, i.company, i.pack, i.mrp])).toEqual([["GASEX SYRUP", "HIMALAY", "200 ML", "150.00"]]);
});

test("another bill peeping out from behind does not give the supplier", () => {
  const behind = [cell("OTHER TRADERS & SONS", 60, -120, { h: 61, w: 520 }), cell("OLD TOWN", 60, -60)];
  const paper = [...behind, ...top.map((c) => (c.text === "CHALLAN" ? { ...c, text: "TAX INVOICE" } : c)), ...ITEMS];
  const r = parseChallan(bend(paper));
  expect(r.supplier).toBe("SAMPLE PHARMA");
  expect(r.otherNames).not.toContain("OTHER TRADERS & SONS");
  expect(r.items.length).toBe(2);
});

test("company and packing printed so close that they were read as one", () => {
  const read = (t) => { const r = companyAndPack(t); return r && [r.company, r.pack, r.sure]; };
  for (const [t, company, pack] of [["SUN PH10 S", "SUN PH", "10"], ["TASMED10'S", "TASMED", "10"], ["CIPLA 1X15 TAB", "CIPLA", "15"], ["ABBOTT 100ML", "ABBOTT", "100ML"],
    ["SUN PH10 5", "SUN PH", "10"], ["SUN PHI0 S", "SUN PH", "10"], ["SUN PH1O'S", "SUN PH", "10"], ["SUN PH.10'S.", "SUN PH", "10"], ["TASMED*10\"S", "TASMED", "10"],
    ["TASMED10 TA", "TASMED", "10"], ["J&J10 S", "J&J", "10"], ["Sun Ph15 s", "Sun Ph", "15"], ["INTAS-10X10", "INTAS", "10"], ["10 S SUN PH", "SUN PH", "10"], ["1X15 TAB CIPLA", "CIPLA", "15"], ["TORRENT15'S TAB", "TORRENT", "15"]]) {
    expect([t, ...read(t)]).toEqual([t, company, pack, true]);
  }
  expect(read("SUN PH105")).toEqual(["SUN PH", "105", false]); // 10'S or 105: to be looked at
  expect(read("SUN PHIO S")).toEqual(["SUN PH", "10", false]);
  expect(read("SUN PH")).toEqual(["SUN PH", "", false]);       // the packing was not read
  for (const t of ["", "10 S", "IX15", "STRIP10", "TAB 10", "TABLETS 10", "100 ML", "VIAL", "6 IN15", "1X15 TAB", "SYRUP 100 ML", "DROPS 15ML", "CREAM 20GM", "PEN 3ML", "COMBI PACK", "1 DOZEN", "INHALER 200MD"]) expect(companyAndPack(t)).toBeNull();
  expect(packOf("10'S")).toBe("10");
  for (const col of ["PACK", "MFD"]) {
    const r = parseChallan(bend([...top, ...ITEMS, ...line(480, { SN: "3", "ITEM NAME": "MAGNIRAX FORTE", [col]: "TASMED10 S", EXPIRY: "08/28", RATE: "150.00", "M.R.P.": "196.88" })]));
    expect(r.items[2]).toMatchObject({ name: "MAGNIRAX FORTE", company: "TASMED", pack: "10", mrp: "196.88", check: [] });
  }
});

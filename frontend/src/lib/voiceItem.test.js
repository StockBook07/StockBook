import { readItem } from "./voiceItem";
import { numberAt } from "./spokenNumber";
const num = (t) => { const w = t.split(" "); const n = numberAt(w); return n && n.used === w.length ? n.value : n; };
const row = (t, from, has) => { const r = readItem(t, from, has); return r && [r.quantity ?? "", r.medicine_name ?? "", r.skipPack ? "skip" : r.pack ?? "", r.mrp ?? "", r.next]; };
const strengths = (n, v) => ({ dolo: { 650: true }, budamate: { 400: true, 200: true }, becosules: {}, "pan": { 40: true } }[n.toLowerCase()] || null) && (({ dolo: ["650"], budamate: ["400", "200"], becosules: [], pan: ["40"] })[n.toLowerCase()].includes(v));

test.each([["450", 450], ["33.50", 33.5], ["four fifty", 450], ["four hundred and fifty", 450], ["four hundred fifty five", 455], ["forty five", 45], ["one twenty", 120],
  ["chaar sau pachaas", 450], ["char so pachas", 450], ["चार सौ पचास", 450], ["ਚਾਰ ਸੌ ਪੰਜਾਹ", 450], ["char sau panjah", 450], ["पैंतालीस", 45], ["ਪੰਤਾਲੀ", 45],
  ["saadhe teen sau", 350], ["dhai sau", 250], ["डेढ़ सौ", 150], ["sava sau", 125], ["paune do sau", 175], ["ek hazaar do sau", 1200], ["sau", 100],
  ["ਦੋ ਸੌ ਪੱਚੀ", 225], ["निन्यानवे", 99], ["33 rupees 50 paise", 33.5], ["thirty three point five", 33.5], ["4 sau 50", null]])("number: %s", (t, v) => {
  if (v === null) expect(num(t).value).toBe(400); else expect(num(t)).toBe(v);
});

test.each([
  ["1 piece, Budamate 400, leave, 450.", ["1 piece", "Budamate 400", "skip", "450", null]],
  ["1 piece Budamate 400 leave 450", ["1 piece", "Budamate 400", "skip", "450", null]],
  ["1 Piece. Budamate 400. Leave. 450.", ["1 piece", "Budamate 400", "skip", "450", null]],
  ["1 piece Budamate 400 live 450", ["1 piece", "Budamate 400", "skip", "450", null]],
  ["Ek piece Budamate 400 chhodo chaar sau pachaas", ["1 piece", "Budamate 400", "skip", "450", null]],
  ["एक पीस बुडामेट 400 छोड़ो चार सौ पचास", ["1 piece", "Budamet 400", "skip", "450", null]],
  ["एक पीस, बुडामेट 400, छोड़ दो, चार सौ पचास।", ["1 piece", "Budamet 400", "skip", "450", null]],
  ["ਇੱਕ ਪੀਸ ਬੁਡਾਮੇਟ 400 ਛੱਡੋ ਚਾਰ ਸੌ ਪੰਜਾਹ", ["1 piece", "Budamet 400", "skip", "450", null]],
  ["2 strips, Dolo 650, 15, 33.50", ["2 strips", "Dolo 650", "15", "33.50", null]],
  ["2 strips Dolo 650 15 33.50", ["2 strips", "Dolo 650", "15", "33.50", null]],
  ["2 patte Dolo chhe sau pachaas, pandrah, tees", ["2 strips", "Dolo 650", "15", "30", null]],
  ["2 strips Dolo 650 MRP 33", ["2 strips", "Dolo 650", "", "33", null]],
  ["2 strips Dolo 650 packing 15 MRP Rs. 33", ["2 strips", "Dolo 650", "15", "33", null]],
  ["1 bottle Ascoril, 100 ml, ₹1,250", ["1 bottle", "Ascoril", "100 ml", "1250", null]],
  ["3 strips Becosules 20 45", ["3 strips", "Becosules", "20", "45", null]],
  ["1 piece Budamate 400", ["1 piece", "Budamate 400", "", "", "pack"]],
  ["1 piece Budamate 400, 450", ["1 piece", "Budamate 400", "", "450", null]],
  ["1 piece", ["1 piece", "", "", "", "medicine_name"]],
  ["1pc", ["1 piece", "", "", "", "medicine_name"]],
  ["2", ["2", "", "", "", "medicine_name"]],
  ["2 Dolo 650", ["2", "Dolo 650", "", "", "pack"]],
  ["1 piece Himalaya Liv 52 leave 160", ["1 piece", "Himalaya Liv 52", "skip", "160", null]],
  ["1 piece Liv 52", ["1 piece", "Liv 52", "", "", "pack"]],
])("whole item: %s", (t, want) => expect(row(t, "quantity", strengths)).toEqual(want));

test.each([
  ["Budamate 400.", "medicine_name", ["", "Budamate 400", "", "", "pack"]],
  ["Pan forty", "medicine_name", ["", "Pan 40", "", "", "pack"]],
  ["Budamate 400 leave 450", "medicine_name", ["", "Budamate 400", "skip", "450", null]],
  ["1 piece Budamate 400", "medicine_name", ["1 piece", "Budamate 400", "", "", "pack"]],
  ["Leave.", "pack", ["", "", "skip", "", "mrp"]],
  ["Leave it", "pack", ["", "", "skip", "", "mrp"]],
  ["छोड़ दो", "pack", ["", "", "skip", "", "mrp"]],
  ["ਛੱਡੋ", "pack", ["", "", "skip", "", "mrp"]],
  ["leave 450", "pack", ["", "", "skip", "450", null]],
  ["10 tablets", "pack", ["", "", "10", "", "mrp"]],
  ["200 ml", "pack", ["", "", "200 ml", "", "mrp"]],
  ["das", "pack", ["", "", "10", "", "mrp"]],
  ["10, 450", "pack", ["", "", "10", "450", null]],
  ["450", "pack", ["", "", "", "450", null]],
  ["450.", "mrp", ["", "", "", "450", null]],
  ["45", "mrp", ["", "", "", "45", null]],
  ["ਚਾਰ ਸੌ ਪੰਜਾਹ ਰੁਪਏ", "mrp", ["", "", "", "450", null]],
  ["MRP hai chaar sau pachaas rupaye", "mrp", ["", "", "", "450", null]],
  ["leave", "mrp", ["", "", "skip", "", "mrp"]],
  ["hello there", "mrp", null],
  ["something else", "pack", null],
])("one box: %s (%s)", (t, from, want) => expect(row(t, from, strengths)).toEqual(want));

// Item Return List by voice: what was dictated -> which box each part goes in.
//   "1 piece, Budamate 400, leave, 450" -> QTY "1 piece", name "Budamate 400", packing skipped, MRP "450"
// The order is QTY, name, company, packing, MRP; the company may be left out, or be said later ("company Glenmark"). It may be said in one go or box by box: `from` is the box the
// cursor was in. Nothing is guessed silently: what could not be read stays where it was written.
import { toLatin } from "./voiceParse";
import { isRupee, numberAt, plainWord } from "./spokenNumber";

const map = (o) => new Map(Object.entries(o).flatMap(([to, words]) => words.split(" ").map((w) => [plainWord(w), to])));
const UNIT = map({
  piece: "piece pieces pc pcs pees pis peace peece पीस पिस ਪੀਸ nag नग",
  strip: "strip strips stripe stripes patta patte patti स्ट्रिप पत्ता पत्ते पत्ती ਪੱਤਾ ਪੱਤੇ ਸਟ੍ਰਿਪ",
  box: "box boxes dabba dabbe dabbi dibba dibbi डब्बा डिब्बा डब्बे डिब्बे डिब्बी बॉक्स ਡੱਬਾ ਡੱਬੇ ਡੱਬੀ ਬਾਕਸ",
  bottle: "bottle bottles botal sheeshi shishi बोतल शीशी बॉटल ਬੋਤਲ ਸ਼ੀਸ਼ੀ",
  tab: "tab tabs tablet tablets goli goliyan टैबलेट गोली गोलियां ਗੋਲੀ ਗੋਲੀਆਂ ਟੈਬਲੇਟ",
  cap: "cap caps capsule capsules कैप्सूल ਕੈਪਸੂਲ",
  tube: "tube tubes ट्यूब ਟਿਊਬ", pack: "pack packs packet packets पैकेट पैक ਪੈਕੇਟ", vial: "vial vials", inj: "inj injection injections इंजेक्शन ਟੀਕਾ ਟੀਕੇ teeka",
});
const SIZE = map({ ml: "ml एमएल", gm: "gm gms gram grams g ग्राम ਗ੍ਰਾਮ" });
const words = (t) => new Set(t.split(" ").map(plainWord));
const SKIP = words("leave leaves leaf live skip chhodo chhod chodo chod chhoro छोड़ो छोड़ लीव स्किप ਛੱਡੋ ਛੱਡ ਲੀਵ chhaddo chhadd chaddo");
const MRP = words("mrp emrp rate price daam keemat kimat mul एमआरपी रेट दाम कीमत ਐਮਆਰਪੀ ਰੇਟ ਮੁੱਲ ਕੀਮਤ");
const PACKING = words("packing paking पैकिंग ਪੈਕਿੰਗ");
const FILL = words("it hai है ਹੈ ka ki ke का की के ਦਾ ਦੀ ਦੇ of only"); // carries nothing next to a number
const COMPANY = words("company compny kampani kampni companee कंपनी कम्पनी ਕੰਪਨੀ");
const TALK = words("theek thik ठीक ਠੀਕ hai है ਹੈ ok okay uski uska iski iska उसकी उसका इसकी इसका ਉਸਦੀ ਇਸਦੀ ਉਹਦੀ ਇਹਦੀ ki ka ke की का के ਦੀ ਦਾ ਦੇ is the name naam नाम ਨਾਮ ਨਾਂ wali wala वाली वाला");
const BOXES = ["quantity", "medicine_name", "pack", "mrp"];

/** -> [[word, …], …]: the words between pauses (commas, full stops), as they were written. */
function pieces(text) {
  return String(text || "").replace(/₹\s*/g, " rs ").replace(/\bm\s*\.\s*r\s*\.\s*p\b\.?/gi, "MRP").replace(/\brs\s*\.\s*/gi, "rs ")
    .replace(/एम\s*आर\s*पी/g, "MRP").replace(/ਐਮ\s*ਆਰ\s*ਪੀ/g, "MRP").replace(/\/-/g, " ").replace(/(\d),(?=\d{3}\b)/g, "$1")
    .replace(/(\d)\s*(pieces?|pcs?|strips?|tabs?|tablets?|caps?|capsules?|ml|gms?|box|boxes)\b/gi, "$1 $2") // "1pc", "200ml"
    .split(/[,;।|\n]+|\.(?!\d)/).map((s) => s.trim().split(/\s+/).filter((w) => /[\p{L}\p{N}]/u.test(w))).filter((s) => s.length);
}
const isTalk = (w) => TALK.has(plainWord(w));
const money = (n) => (Number.isInteger(n) ? String(n) : n.toFixed(2));
const isSkip = (w) => SKIP.has(plainWord(w)) && !/^liv$/i.test(w); // LIV 52 is a medicine
const trimFill = (ws) => { let a = 0, b = ws.length; while (a < b && FILL.has(plainWord(ws[a]))) a++; while (b > a && FILL.has(plainWord(ws[b - 1]))) b--; return ws.slice(a, b); };

/** All words -> their numbers, with what each one was said to be; null when a word is not a number. */
function numbers(ws) {
  const out = [];
  let say = null;
  for (let i = 0; i < ws.length;) {
    const p = plainWord(ws[i]);
    if (MRP.has(p) || isRupee(ws[i])) {
      const last = out[out.length - 1];
      if (isRupee(ws[i]) && last && !last.as) last.as = "mrp"; else say = "mrp";
      i++; continue;
    }
    if (PACKING.has(p)) { say = "pack"; i++; continue; }
    if (FILL.has(p)) { i++; continue; }
    const n = numberAt(ws, i);
    if (!n) return null;
    i += n.used;
    const u = plainWord(ws[i] || "");
    const one = { value: n.value, as: say, size: "" };
    say = null;
    if (SIZE.has(u)) { one.size = SIZE.get(u); one.as = "pack"; i++; }
    else if (UNIT.has(u)) { one.as = "pack"; i++; }
    if (!Number.isInteger(n.value) && !one.as) { one.as = "mrp"; one.guess = true; } // packing is never 33.50
    out.push(one);
  }
  return out;
}

/** Numbers after the name -> packing and MRP. One number alone is packing, unless it can't be. */
function place(list, out, from) {
  const free = list.filter((n) => !n.as);
  list.forEach((n) => { if (n.as === "mrp") out.mrp = money(n.value); else if (n.as === "pack") out.pack = `${money(n.value)}${n.size && ` ${n.size}`}`; });
  for (const n of free) {
    const packOpen = from !== "mrp" && out.pack === undefined && !out.skipPack;
    const more = free.length > 1 && n === free[0];
    if (packOpen && out.mrp === undefined && (more || n.value <= 100)) out.pack = money(n.value);
    else if (packOpen && out.mrp !== undefined) out.pack = money(n.value);
    else if (out.mrp === undefined) out.mrp = money(n.value);
    else return false;
  }
  return true;
}

const latin = (text) => (/[\u0900-\u097F\u0A00-\u0A7F]/.test(text) ? toLatin(text).replace(/(^|\s)([a-z])/g, (m, s, c) => s + c.toUpperCase()) : text);

/**
 * Takes the company out of what was said -> { parts, company }. "company" was said with it ("company uski hai Glenmark",
 * "Glenmark company"), or it is a company the shop knows, after a pause or right after the name.
 */
function takeCompany(parts, findCompany, isName, taken) {
  const stop = (ws, i) => isSkip(ws[i]) || MRP.has(plainWord(ws[i])) || PACKING.has(plainWord(ws[i])) || isRupee(ws[i]) || !!numberAt(ws, i);
  const upTo = (ws, from) => { let i = from; while (i < ws.length && !stop(ws, i)) i++; return i; };
  const tidy = (ws) => { let a = 0, b = ws.length; while (a < b && isTalk(ws[a])) a++; while (b > a && isTalk(ws[b - 1])) b--; return ws.slice(a, b); };
  const result = (company, p, left) => ({ company, parts: [...parts.slice(0, p), ...left, ...parts.slice(p + 1)].filter((x) => x.length) });
  for (let p = 0; p < parts.length; p++) {
    const ws = parts[p], i = ws.findIndex((w) => COMPANY.has(plainWord(w)));
    if (i < 0 || (isName && p === 0 && i === 0)) continue;
    const end = upTo(ws, i + 1), after = tidy(ws.slice(i + 1, end));
    if (after.length) return result(findCompany(after.join(" ")) || latin(after.join(" ")), p, [tidy(ws.slice(0, i)), ws.slice(end)]);
    // "Glenmark company": the words just before it
    let from = i;
    while (from > 0 && !stop(ws, from - 1)) from--;
    const words = tidy(ws.slice(from, i));
    if (words.length && (from > 0 || p > 0 || !isName)) return result(findCompany(words.join(" ")) || latin(words.join(" ")), p, [ws.slice(0, from), ws.slice(end)]);
    if (words.length > 1) { // no number before it: only its last word can be the company
      const last = words[words.length - 1];
      return result(findCompany(last) || latin(last), p, [words.slice(0, -1), ws.slice(end)]);
    }
    const next = parts[p + 1]; // "company, Glenmark"
    if (next && !stop(next, 0)) {
      const to = upTo(next, 0), name = tidy(next.slice(0, to));
      if (name.length) { parts = [...parts.slice(0, p), ws.slice(0, from), next.slice(to), ...parts.slice(p + 2)].filter((x) => x.length); return { company: findCompany(name.join(" ")) || latin(name.join(" ")), parts }; }
    }
    return { parts: result("", p, [ws.slice(0, i), ws.slice(end)]).parts };
  }
  for (let p = isName ? 1 : 0; p < parts.length; p++) { // after a pause
    const ws = parts[p], to = upTo(ws, 0), name = tidy(ws.slice(0, to));
    const company = name.length ? findCompany(name.join(" ")) : null;
    if (company) return result(company, p, [ws.slice(to)]);
  }
  if (isName) { // "Budamate 100 Glenmark": only when written just like a known company
    const ws = parts[0];
    for (let i = 1; i < ws.length; i++) {
      if (stop(ws, i)) continue;
      for (let to = Math.min(upTo(ws, i), i + 3); to > i; to--) {
        const rest = ws.slice(to);
        if (rest.length && !stop(ws, to)) continue;
        const company = findCompany(ws.slice(i, to).join(" "), true);
        if (company && taken(ws.slice(0, i).join(" "), ws.slice(i, to).join(" ")) !== true) return result(company, 0, [ws.slice(0, i), rest]);
      }
    }
  }
  return { parts };
}

/** The name as written, with strengths said in words turned into digits ("Dolo chhe sau pachaas" -> "Dolo 650"). */
function nameOf(ws) {
  const out = [];
  for (let i = 0; i < ws.length;) {
    const n = i > 0 ? numberAt(ws, i) : null;
    if (n && n.value >= 10 && !/^\d/.test(ws[i])) { out.push(money(n.value)); i += n.used; } else out.push(ws[i++]);
  }
  const text = out.join(" ");
  return latin(text);
}

/**
 * from: the box it was dictated in ("quantity" | "medicine_name" | "company" | "pack" | "mrp").
 * hasStrength(name, number): does the medicine list know this name with this number? true / false, or null when it can't say.
 * findCompany(text, exact): the shop's own company with that name (or, unless exact, one that sounds like it), or null.
 * -> { quantity, medicine_name, company, pack, mrp, skipPack, next }: only the boxes that were said; next = the box to go on with
 *    (null: everything is in). Returns null when nothing could be read: leave the box as it is.
 */
export function readItem(text, from = "quantity", hasStrength = () => null, findCompany = () => null) {
  let parts = pieces(text);
  parts = parts.filter((p) => !p.every(isTalk)); // "theek hai"
  if (!parts.length) return null;
  const out = {};

  if (from === "company" || from === "pack" || from === "mrp") {
    if (from === "company" && isSkip(parts[0][0])) { // no company: go on
      const rest = parts.flat().slice(1);
      return rest.length ? readItem(rest.join(" "), "pack", hasStrength, findCompany) : { next: "pack" };
    }
    if (from === "company" && !parts.flat().some((w) => COMPANY.has(plainWord(w)))) parts = [["company", ...parts[0]], ...parts.slice(1)];
    if (from === "company" || !isSkip(parts[0][0])) {
      const c = takeCompany(parts, findCompany, false, hasStrength);
      if (c.company) out.company = c.company;
      parts = c.parts;
    }
    if (!parts.length) return out.company ? finish(out, from) : null;
    let all = parts.flat();
    if (isSkip(all[0])) { out.skipPack = true; all = all.slice(1); while (all.length && (FILL.has(plainWord(all[0])) || plainWord(all[0]) === "do")) all = all.slice(1); }
    const list = numbers(all);
    if (!list || (!list.length && !out.skipPack)) return null;
    if (!place(list, out, from)) return null;
    return finish(out, from);
  }

  // QTY: a number at the very start ("1 piece", "do patte", "2 Dolo"). In the name box only with its unit.
  const first = parts[0], n = numberAt(first, 0);
  if (n && Number.isInteger(n.value)) {
    const unit = UNIT.get(plainWord(first[n.used] || ""));
    if (unit || (from === "quantity")) {
      const many = unit && n.value !== 1 && !["inj"].includes(unit) ? (unit === "box" ? "boxes" : `${unit}s`) : unit;
      out.quantity = unit ? `${n.value} ${many}` : String(n.value);
      parts = [first.slice(n.used + (unit ? 1 : 0)), ...parts.slice(1)].filter((p) => p.length);
    }
  }
  if (!parts.length) return finish(out, from);
  const c = takeCompany(parts, findCompany, true, hasStrength);
  if (c.company) out.company = c.company;
  parts = c.parts;
  if (!parts.length) return finish(out, from);

  // The skip word, somewhere after the name began: everything after it is the MRP
  let seen = 0, tail = null;
  for (let p = 0; p < parts.length && !tail; p++) {
    for (let i = 0; i < parts[p].length; i++, seen++) {
      const after = [...parts[p].slice(i + 1), ...parts.slice(p + 1).flat()];
      if (!isSkip(parts[p][i])) continue;
      while (after.length && (FILL.has(plainWord(after[0])) || (plainWord(after[0]) === "do" && after.length > 1 && !["sau", "hajar"].includes(plainWord(after[1]))))) after.shift();
      const list = numbers(after);
      if (seen === 0) continue; // the first word is the name's own
      if (!list && !after.length) continue;
      tail = list || []; // an MRP that could not be read stays empty, to be said again
      parts = [...parts.slice(0, p), parts[p].slice(0, i)].filter((x) => x.length);
      break;
    }
  }
  if (tail) { out.skipPack = true; if (!place(tail, out, from)) return null; }
  else {
    // Pieces at the end that are only numbers ("…, 10, 450")
    let cut = parts.length;
    while (cut > 1 && numbers(parts[cut - 1])) cut--;
    let list = parts.slice(cut).flatMap((p) => numbers(p));
    parts = parts.slice(0, cut);
    // Said without a pause: numbers at the end of the name's own piece. The first one may be its strength.
    const ws = parts[parts.length - 1];
    let at = ws.length;
    while (at > 1 && numbers(ws.slice(at - 1))) at--;
    while (at < ws.length && !numbers(ws.slice(at))) at++;
    const own = at < ws.length ? numbers(ws.slice(at)) : [];
    if (own.length) {
      let keep = 0;
      const lead = numberAt(ws, at);
      if (lead && (!own[0].as || own[0].guess)) {
        const known = hasStrength(nameOf([...parts.slice(0, -1).flat(), ...ws.slice(0, at)]), String(lead.value));
        // "Clonotril 0.5" is a strength, "Becosules 33.50" an MRP. A new name: a strength when it is under 1, or more numbers follow
        const maybe = known === null && !/\d/.test(ws[at - 1]) && (!own[0].guess || lead.value < 1 || own.length + list.length > 1);
        if ((known || maybe) && own.length + list.length <= 3) keep = lead.used;
      }
      list = [...(numbers(ws.slice(at + keep)) || []), ...list];
      parts = [...parts.slice(0, -1), ws.slice(0, at + keep)];
    }
    if (!place(list, out, from)) return null;
  }
  const name = nameOf(trimFill(parts.flat()));
  if (name) out.medicine_name = name;
  return finish(out, from);
}

function finish(out, from) {
  const said = BOXES.map((b) => out[b] !== undefined || (b === "pack" && !!out.skipPack));
  if (out.mrp !== undefined && out.pack === undefined) said[2] = true; // the MRP was said: packing was left out
  const last = said.lastIndexOf(true);
  if (last < 0) return out.company ? { ...out, next: from === "company" ? "pack" : from } : null;
  const start = from === "company" ? 2 : BOXES.indexOf(from);
  let next = null;
  for (let i = start; i < 4 && !next; i++) if (!said[i] && !(i < last && i === 0)) next = BOXES[i];
  return { ...out, next };
}

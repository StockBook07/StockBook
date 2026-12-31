// What was spoken into the mic → medicine name + quantity.
// "Dolo 650 do patta" → { name: "Dolo 650", qty: "2 strip" }; "Pan 40 khatam" → qty "Nil".
// Hindi voice gives Devanagari ("डोलो ६५० दो पत्ता"): it is turned into English letters first so the
// medicine list (which forgives spelling) can find the name.

// ---- Devanagari → English letters (rough, enough for medicine names and numbers) ----
const VOWELS = { "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o" };
const MATRAS = { "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e" };
const CONS = {
  "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
  "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
  "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
  "ष": "sh", "स": "s", "ह": "h", "ळ": "l", "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "rh", "फ़": "f",
};
// Punjabi (Gurmukhi) letters, the same way
Object.assign(VOWELS, { "ਅ": "a", "ਆ": "aa", "ਇ": "i", "ਈ": "ee", "ਉ": "u", "ਊ": "oo", "ਏ": "e", "ਐ": "ai", "ਓ": "o", "ਔ": "au" });
Object.assign(MATRAS, { "ਾ": "a", "ਿ": "i", "ੀ": "ee", "ੁ": "u", "ੂ": "oo", "ੇ": "e", "ੈ": "ai", "ੋ": "o", "ੌ": "au" });
Object.assign(CONS, {
  "ਕ": "k", "ਖ": "kh", "ਗ": "g", "ਘ": "gh", "ਙ": "n", "ਚ": "ch", "ਛ": "chh", "ਜ": "j", "ਝ": "jh", "ਞ": "n",
  "ਟ": "t", "ਠ": "th", "ਡ": "d", "ਢ": "dh", "ਣ": "n", "ਤ": "t", "ਥ": "th", "ਦ": "d", "ਧ": "dh", "ਨ": "n",
  "ਪ": "p", "ਫ": "f", "ਬ": "b", "ਭ": "bh", "ਮ": "m", "ਯ": "y", "ਰ": "r", "ਲ": "l", "ਵ": "v", "ੜ": "d", "ਸ": "s", "ਹ": "h",
});
const NASAL = new Set(["ं", "ँ", "ਂ", "ੰ"]);
const HALF = new Set(["्", "੍"]);
const SILENT = new Set(["़", "्", "਼", "੍", "ੱ"]); // ੱ only doubles the next letter
const DIGITS = { "०": "0", "१": "1", "२": "2", "३": "3", "४": "4", "५": "5", "६": "6", "७": "7", "८": "8", "९": "9",
  "੦": "0", "੧": "1", "੨": "2", "੩": "3", "੪": "4", "੫": "5", "੬": "6", "੭": "7", "੮": "8", "੯": "9" };

export function toLatin(text) {
  const chars = Array.from(String(text || "").normalize("NFC"));
  let out = "";
  for (let i = 0; i < chars.length; i++) {
    const c = chars[i], next = chars[i + 1];
    if (CONS[c] !== undefined) {
      out += CONS[c];
      if (HALF.has(next)) { i++; continue; }          // half letter: no vowel
      if (MATRAS[next] !== undefined) { out += MATRAS[next]; i++; continue; }
      const after = next;
      const wordEnd = !after || !(CONS[after] !== undefined || MATRAS[after] !== undefined || NASAL.has(after) || after === "ੱ");
      if (!wordEnd) out += "a";                       // inherent vowel, dropped at the end of a word
    } else if (VOWELS[c] !== undefined) out += VOWELS[c];
    else if (MATRAS[c] !== undefined) out += MATRAS[c];
    else if (NASAL.has(c)) out += "n";
    else if (c === "ः") out += "h";
    else if (SILENT.has(c)) continue;
    else if (DIGITS[c] !== undefined) out += DIGITS[c];
    else if (c === "।") out += ".";
    else out += c;
  }
  return out;
}

// ---- Quantity words ----
const NUMBERS = {
  ek: "1", one: "1", do: "2", two: "2", to: "2", teen: "3", tin: "3", three: "3", char: "4", chaar: "4", four: "4",
  paanch: "5", panch: "5", five: "5", chhe: "6", chhah: "6", che: "6", six: "6", saat: "7", sat: "7", seven: "7",
  aath: "8", ath: "8", eight: "8", nau: "9", nine: "9", das: "10", ten: "10", aadha: "half", adha: "half", half: "half",
};
const UNITS = {
  patta: "strip", patte: "strip", patti: "strip", pate: "strip", pata: "strip", strip: "strip", strips: "strip",
  dabba: "box", dabbe: "box", dibba: "box", dibbi: "box", box: "box", boxes: "box",
  shishi: "bottle", sheeshi: "bottle", botal: "bottle", bottle: "bottle", bottles: "bottle",
  goli: "tab", golee: "tab", tablet: "tab", tablets: "tab", tab: "tab", tabs: "tab",
  tube: "tube", tubes: "tube", packet: "pack", pack: "pack", injection: "inj", inj: "inj",
};
const NIL = /^(khatam|khatm|khtm|khaatam|nil|none|zero|nahi|nahin|nhi|khatam ho gaya|khatam hai)$/;

/** -> { name, qty }  (qty "" when nothing was said about how many) */
export function parseSpoken(spoken) {
  const hindi = /[\u0900-\u097F]/.test(spoken || "");
  let latin = toLatin(spoken);
  if (hindi) latin = latin.replace(/(^|\s)([a-z])/g, (m, sp, c) => sp + c.toUpperCase()); // "dolo 650" -> "Dolo 650"
  const words = latin.replace(/[.,!?।]/g, " ").split(/\s+/).filter(Boolean);
  if (!words.length) return { name: "", qty: "" };
  const low = words.map((w) => w.toLowerCase());
  // Where does the quantity start? A number word, a "khatam", or a number followed by a unit word.
  let at = -1;
  for (let i = 1; i < low.length; i++) {
    const w = low[i], next = low[i + 1];
    if (NIL.test(w) || NIL.test(`${w} ${next || ""}`.trim())) { at = i; break; }
    if (NUMBERS[w] && (i === low.length - 1 || UNITS[next] || NIL.test(next || "") || ["bacha", "bache", "hai", "left", "baki", "baaki"].includes(next))) { at = i; break; }
    if (/^\d+(\.\d+)?$/.test(w) && UNITS[next]) { at = i; break; }
    if (UNITS[w] && i === low.length - 1 && /^\d+$/.test(low[i - 1] || "") && i - 1 >= 1) { at = i - 1; break; }
  }
  if (at < 0) return { name: words.join(" "), qty: "" };
  const name = words.slice(0, at).join(" ");
  const rest = low.slice(at);
  if (rest.some((w, i) => NIL.test(w) || NIL.test(`${w} ${rest[i + 1] || ""}`))) return { name, qty: "Nil" };
  const num = NUMBERS[rest[0]] || rest[0];
  const unit = rest.slice(1).map((w) => UNITS[w]).find(Boolean);
  const plural = unit && num !== "1" && num !== "half" ? `${unit}s` : unit;
  return { name, qty: unit ? `${num} ${plural}` : num };
}

// The quantity just spoken waits here for the Quantity box that opens next (for up to a minute).
let spoken = null;
export function rememberSpokenQty(qty) { spoken = qty ? { qty, at: Date.now() } : null; }
export function takeSpokenQty() {
  const q = spoken && Date.now() - spoken.at < 60000 ? spoken.qty : "";
  spoken = null;
  return q;
}

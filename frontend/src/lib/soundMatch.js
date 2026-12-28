// Medicine names by how they SOUND. A voice keyboard writes ordinary words that sound like the name:
// "In detail 40" for INDITEL 40, "Dollar 650" for DOLO 650, "Pan forty", or the name in Hindi letters.
// Works on the names kept on this device: no internet needed, nothing is sent anywhere.
// What it finds is only ever offered to the person, never chosen by itself.
import { toLatin } from "./voiceParse";

const SMALL = { zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7, eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12,
  thirteen: 13, fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18, nineteen: 19 };
const TENS = { twenty: 20, thirty: 30, forty: 40, fourty: 40, fifty: 50, sixty: 60, seventy: 70, eighty: 80, ninety: 90 };
// Say nothing about which medicine it is
const NOISE = new Set("tab tabs tablet tablets cap caps capsule capsules mg ml gm mcg inj injection syp syrup".split(" "));

/** Number words as people say a strength: "forty" 40, "six fifty" 650, "six twenty five" 625, "five hundred" 500. */
export function numbersInWords(words) {
  const out = [];
  for (let i = 0; i < words.length;) {
    let n = null;
    const at = i;
    if (SMALL[words[i]] !== undefined) {
      n = SMALL[words[i++]];
      if (n > 0 && n < 10 && words[i] === "hundred") {
        n *= 100; i++;
        if (words[i] === "and" && (TENS[words[i + 1]] || SMALL[words[i + 1]])) i++;
        if (TENS[words[i]]) { n += TENS[words[i++]]; if (SMALL[words[i]] > 0 && SMALL[words[i]] < 10) n += SMALL[words[i++]]; }
        else if (SMALL[words[i]]) n += SMALL[words[i++]];
      } else if (n > 0 && n < 10 && words[i] === "thousand") { n *= 1000; i++; }
      else if (n > 0 && n < 10 && TENS[words[i]]) { // "six fifty"
        n = n * 100 + TENS[words[i++]];
        if (SMALL[words[i]] > 0 && SMALL[words[i]] < 10) n += SMALL[words[i++]];
      }
    } else if (TENS[words[i]]) {
      n = TENS[words[i++]];
      if (SMALL[words[i]] > 0 && SMALL[words[i]] < 10) n += SMALL[words[i++]];
    }
    if (n === null) { out.push(words[i]); i = at + 1; } else out.push(String(n));
  }
  return out;
}

// Spellings that sound the same are written the same way
const SAME = [[/ph/g, "f"], [/th/g, "t"], [/[sc]h/g, "s"], [/ck/g, "k"], [/x/g, "ks"], [/q/g, "k"], [/z/g, "s"], [/w/g, "v"], [/y/g, "i"],
  [/ee/g, "i"], [/oo/g, "u"], [/c(?=[ei])/g, "s"], [/c/g, "k"], [/j/g, "g"], [/(.)\1+/g, "$1"]];
const sound = (letters) => SAME.reduce((s, [from, to]) => s.replace(from, to), letters);

/** A name (or what was typed) -> { s: its sound, n: the numbers in it } */
export function soundOf(text, wordsAsNumbers = true) {
  const words = toLatin(text).toLowerCase().match(/\d+(?:\.\d+)?|[a-z]+/g) || [];
  const all = (wordsAsNumbers ? numbersInWords(words) : words).filter((w) => !NOISE.has(w));
  return { s: sound(all.filter((w) => !/^\d/.test(w)).join("")), n: all.filter((w) => /^\d/.test(w)) };
}

// How different two sounds are (0 = the same). Vowels are heard wrong most easily, then pairs like t/d.
const VOWEL = new Set("aeiou");
const PAIRS = ["td", "pb", "kg", "fv", "mn", "lr", "sk"];
const code = (c) => c.charCodeAt(0) - 97;
const CHANGE = Array.from({ length: 676 }, (_, i) => {
  const a = String.fromCharCode(97 + Math.floor(i / 26)), b = String.fromCharCode(97 + (i % 26));
  if (a === b) return 0;
  if (VOWEL.has(a) && VOWEL.has(b)) return 0.35;
  return PAIRS.some((p) => p.includes(a) && p.includes(b)) ? 0.5 : 1;
});
const SKIP = Array.from({ length: 26 }, (_, i) => (VOWEL.has(String.fromCharCode(97 + i)) || i === 7 ? 0.4 : 0.8)); // 7 = h
const codes = (s) => Array.from(s, code);

/** Distance from `a` to the start of `b` (the name may go on: a little is added for that), or Infinity above `max`. */
function distance(a, b, max) {
  const m = Math.min(b.length, a.length + 6);
  let prev = new Array(m + 1), cur = new Array(m + 1);
  prev[0] = 0;
  for (let j = 1; j <= m; j++) prev[j] = prev[j - 1] + SKIP[b[j - 1]];
  for (let i = 0; i < a.length; i++) {
    const x = a[i];
    let low = cur[0] = prev[0] + SKIP[x];
    for (let j = 1; j <= m; j++) {
      const y = b[j - 1];
      const v = Math.min(prev[j] + SKIP[x], cur[j - 1] + SKIP[y], prev[j - 1] + CHANGE[x * 26 + y]);
      cur[j] = v;
      if (v < low) low = v;
    }
    if (low > max) return Infinity;
    [prev, cur] = [cur, prev];
  }
  let best = Infinity;
  for (let j = 0; j <= m; j++) best = Math.min(best, prev[j] + Math.min(0.12 * (b.length - j), 0.6));
  return best;
}

const LIMIT = 0.3; // how different it may be, for each letter's sound

/** The rows ({ name, … }) whose name sounds like `q`, the closest first. The sound of a name is worked out once and kept in the row. */
export function soundMatches(q, rows, limit = 5) {
  // A number word may also be part of the name itself: "Zero doll" is ZERODOL, "Lay six" is LASIX
  const asked = [soundOf(q)], plain = soundOf(q, false);
  if (plain.s !== asked[0].s) asked.push(plain);
  const best = new Map();
  for (const { s, n } of asked) {
    if (s.length < 3) continue;
    const joined = n.length > 1 ? n.join("") : null; // "6 50" is often how 650 is written down
    const a = codes(s), max = LIMIT * a.length;
    for (const r of rows) {
      if (!r.snd) { const o = soundOf(r.name); r.snd = { c: codes(o.s), n: o.n }; }
      const { c, n: has } = r.snd;
      if (!c.length) continue;
      let d = distance(a, c, max);
      if (d > max) continue;
      if (CHANGE[a[0] * 26 + c[0]] === 1) d += 0.4; // begins with quite another sound
      if (n.length && !(has.includes(joined) || n.every((x) => has.includes(x)))) d += (has.length ? 0.12 : 0.05) * a.length; // another strength: lower down
      d /= a.length;
      if (d <= LIMIT && !(best.get(r) <= d)) best.set(r, d);
    }
  }
  return [...best].sort((x, y) => x[1] - y[1]).slice(0, limit).map(([r]) => r); // equally close: as in the list (number-wise A to Z)
}

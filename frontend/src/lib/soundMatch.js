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

// ---- Letters -> sounds. One sign for each sound; vowels a e i o u. ----
// Capital signs: S = sh, C = ch, J = j, and two spellings that are read in more than one way:
// G = g before e, i, y ("Gelusil", "Gemer"), X = ch in a name ("Chymoral", "Cheston").
const RULES = [
  // English spellings a voice keyboard uses for its words ("my know safe", "edges", "sight")
  [/^x(?=[^aeiouy]|$)/, "eks"], [/^x/, "z"], [/^kn/, "n"], [/^wr/, "r"], [/^ps/, "s"], [/^wh/, "v"], [/igh/g, "ai"], [/gh(?=t|$)/g, ""], [/dge?/g, "J"], [/ge$/, "J"],
  [/tch/g, "C"], [/[ts]ion/g, "San"], [/[tc]ia/g, "Sa"], [/ould/g, "ud"], [/ture$/, "Car"], [/mb$/, "m"], [/que$/, "k"], [/ck/g, "k"],
  [/([^aeiouy])e(s?)$/, "$1$2"], // silent e: "fine", "clone"
  [/sch/g, "sk"], [/sh/g, "S"], [/ch/g, "X"], [/ph/g, "f"], [/th/g, "t"], [/gh/g, "g"], [/bh/g, "b"], [/dh/g, "d"], [/kh/g, "k"], [/jh/g, "J"],
  [/x/g, "ks"], [/qu/g, "kv"], [/q/g, "k"], [/c(?=[eiy])/g, "s"], [/c/g, "k"], [/g(?=[eiy])/g, "G"], [/j/g, "J"], [/w(?=[aeiouy])/g, "v"],
  [/ee|ea|ie(?=.)|ey$/g, "i"], [/oo|ou|ew/g, "u"], [/a[iy]|ei/g, "e"], [/au|aw|oa|ow/g, "o"], [/aa/g, "a"], [/w/g, "v"], [/y/g, "i"],
];
const sound = (word) => RULES.reduce((s, [from, to]) => s.replace(from, to), word).replace(/(.)\1+/g, "$1");

// A voice keyboard may write a short name as letters: "GF 200" (jee-eff) for ZIFI 200, "CT" (see-tee).
const LETTER = { a: "e", b: "bi", c: "si", d: "di", e: "i", f: "ef", g: "Ji", h: "eC", i: "ai", j: "Je", k: "ke", l: "el", m: "em", n: "en", o: "o", p: "pi",
  q: "kiu", r: "ar", s: "es", t: "ti", u: "iu", v: "vi", w: "dabliu", x: "eks", y: "vai", z: "Jed" };
const lettersOnly = (raw) => raw.length > 1 && raw.length <= 5 && (raw === raw.toUpperCase() || !/[aeiouy]/i.test(raw));

/**
 * What was typed, with a first word that looks like letters read out one by one; none ([]) when it does not.
 * Only the first word: what comes after the name ("… SR", "… DSR") is written as letters in the name too.
 */
function spelledOut(text) {
  const words = toLatin(text).match(/\d+(?:\.\d+)?|[A-Za-z]+/g) || [];
  // letters written apart: "G F 200", "G.F. 200"
  while (words.length > 1 && /^[A-Za-z]{1,4}$/.test(words[0]) && /^[A-Za-z]$/.test(words[1]) && lettersOnly(words[0] + words[1])) words.splice(0, 2, words[0] + words[1]);
  if (!words.length || !lettersOnly(words[0])) return [];
  const { w, n } = soundOf(words.slice(1).join(" "));
  const said = Array.from(words[0].toLowerCase(), (c) => LETTER[c]).join("");
  // Z is "zed" here, but many voice keyboards write it for "zee": "ZF" (zee-eff), "AZ" (a-zee)
  return [...new Set([said, said.replace(/Jed/g, "zi")])].map((x) => ({ w: [x, ...w], n }));
}

/** A name that is itself letters ("HCQS", "CCM") may be written down as heard: "each seek yes". */
const spelledName = (name) => {
  const m = /^\s*([A-Za-z]{3,5})(?![A-Za-z])/.exec(name);
  return m && !/[aeiouy]/i.test(m[1]) ? spelledOut(name) : [];
};

/** A name (or what was typed) -> { w: the sound of each word, n: the numbers in it } */
export function soundOf(text, wordsAsNumbers = true) {
  const words = toLatin(text).toLowerCase().match(/\d+(?:\.\d+)?|[a-z]+/g) || [];
  const all = (wordsAsNumbers ? numbersInWords(words) : words).filter((w) => !NOISE.has(w));
  return { w: all.filter((w) => !/^\d/.test(w)).map(sound), n: all.filter((w) => /^\d/.test(w)) };
}

// ---- How easily one sound is heard or written as another (0 = the same, 1 = never) ----
const SIGNS = "aeioubdfghjklmnpqrstvzSCJGX";
const at = Object.fromEntries(Array.from(SIGNS, (c, i) => [c, i])), N = SIGNS.length;
const VOWEL = new Set("aeiou");
const NEAR = { "ae": 0.2, "ao": 0.15, "au": 0.25, "ei": 0.15, "ou": 0.15, "ai": 0.25, "eo": 0.3, "eu": 0.3, "io": 0.35, "iu": 0.35,
  "sz": 0.15, "zJ": 0.2, "sJ": 0.35, "sS": 0.2, "zS": 0.35, "SC": 0.3, "CJ": 0.3, "sC": 0.35, "zC": 0.4, "SJ": 0.35, "gJ": 0.5, "gz": 0.6,
  "Gg": 0, "GJ": 0, "Gz": 0.2, "Gs": 0.35, "GC": 0.3, "GS": 0.35, "Gk": 0.35, "XC": 0, "Xk": 0.1, "XS": 0.1, "Xs": 0.3, "XJ": 0.3, "XG": 0.3, "Xz": 0.4, "Xg": 0.4,
  "pb": 0.3, "td": 0.25, "kg": 0.3, "fv": 0.3, "pf": 0.35, "bv": 0.35, "mn": 0.3, "lr": 0.5, "nl": 0.6, "dr": 0.6, "ts": 0.6, "tC": 0.5, "dJ": 0.5, "ks": 0.7 };
const CHANGE = new Float64Array(N * N).fill(1);
for (let i = 0; i < N; i++) CHANGE[i * N + i] = 0;
for (const [p, v] of Object.entries(NEAR)) CHANGE[at[p[0]] * N + at[p[1]]] = CHANGE[at[p[1]] * N + at[p[0]]] = v;
// A sound left out or put in: vowels easily, then h, r ("defcaut" for DEFCORT) and n
const SKIP = Float64Array.from(SIGNS, (c) => (VOWEL.has(c) ? 0.3 : c === "h" ? 0.3 : c === "r" ? 0.5 : c === "n" || c === "l" ? 0.65 : 0.8));

const codes = (s) => Array.from(s, (c) => at[c]).filter((c) => c !== undefined);

/** What a name needs for comparing: its sounds in one row (words run together: "In detail"), and what it costs to stop after each. */
function prepare({ w, n }) {
  const c = codes(w.join("")), end = new Float64Array(c.length + 1);
  const stops = new Set();
  let len = 0;
  for (const x of w) { len += codes(x).length; stops.add(len); }
  // words of the name that were not said ("… PLUS", "… DSR") count little; half a word counts more
  for (let j = c.length - 1, cost = 0; j >= 0; j--) {
    cost += stops.has(j + 1) ? 0.15 : 0;
    end[j] = stops.has(j) ? cost : Math.min(end[j + 1] + (VOWEL.has(SIGNS[c[j]]) ? 0.12 : 0.3), 1.6);
  }
  return { c, end, n };
}

/** How differently `a` sounds from the name `b`, or Infinity above `max`. */
function distance(a, b, max) {
  const m = Math.min(b.c.length, a.length + 6), bc = b.c;
  let prev = new Float64Array(m + 1), cur = new Float64Array(m + 1);
  for (let j = 1; j <= m; j++) prev[j] = prev[j - 1] + SKIP[bc[j - 1]];
  for (let i = 0; i < a.length; i++) {
    const x = a[i];
    let low = cur[0] = prev[0] + SKIP[x];
    for (let j = 1; j <= m; j++) {
      const y = bc[j - 1];
      let v = prev[j - 1] + CHANGE[x * N + y];
      if (prev[j] + SKIP[x] < v) v = prev[j] + SKIP[x];
      if (cur[j - 1] + SKIP[y] < v) v = cur[j - 1] + SKIP[y];
      cur[j] = v;
      if (v < low) low = v;
    }
    if (low > max) return Infinity;
    [prev, cur] = [cur, prev];
  }
  let best = Infinity;
  for (let j = 0; j <= m; j++) if (prev[j] + b.end[j] < best) best = prev[j] + b.end[j];
  return best;
}

const LIMIT = 0.27; // how different it may be, for each sound
const FAR = 0.34;   // …when little else was found: the first few of these are better than an empty list
const FEW = 3;
const OTHER_STRENGTH = 0.18, NO_STRENGTH = 0.12; // a strength was said, and the name has another one / none

/**
 * The rows ({ name, … }) whose name sounds like `q`, the closest first. The sound of a name is worked out once and kept in the row.
 * known: the name the person chose the last time they were heard like this (lib/heard.js); it comes first, in the strength said now.
 * strict: only what is really close, for a match that is filled in without asking (a company).
 */
export function soundMatches(q, rows, limit = 5, { known = null, strict = false } = {}) {
  // A number word may also be part of the name itself: "Zero doll" is ZERODOL, "Lay six" is LASIX
  const asked = [soundOf(q)], plain = soundOf(q, false);
  if (plain.w.join() !== asked[0].w.join()) asked.push(plain);
  asked.push(...spelledOut(q));
  if (known) asked.push({ w: soundOf(known).w, n: asked[0].n, known: true });
  const best = new Map();
  for (const { w, n, known: sure } of asked) {
    const a = codes(w.join(""));
    const tiny = a.length < 3 && !sure; // "to 60" for TAYO 60: enough only together with the right strength
    if (tiny && (strict || a.length < 2 || !n.length)) continue;
    const joined = n.length > 1 ? n.join("") : null; // "6 50" is often how 650 is written down
    const size = Math.max(a.length, 4), max = (sure ? 0.1 : strict ? LIMIT : FAR) * size;
    for (const r of rows) {
      if (!r.snd) r.snd = [soundOf(r.name), ...spelledName(r.name)].map(prepare);
      const has = r.snd[0].n;
      let d = Infinity;
      for (const s of r.snd) {
        if (!s.c.length) continue;
        const x = distance(a, s, max) + (CHANGE[a[0] * N + s.c[0]] === 1 ? 0.2 : 0); // begins with quite another sound
        if (x < d) d = x;
      }
      if (d > max) continue;
      const other = n.length && !(has.includes(joined) || n.every((x) => has.includes(x))); // another strength: lower down
      if (other && tiny) continue;
      if (other) d += (has.length ? OTHER_STRENGTH : NO_STRENGTH) * size;
      d /= size;
      if (sure) d -= r.name === known ? 1.01 : 1; // chosen before: ahead of everything else
      if (!(best.get(r) <= d)) best.set(r, d);
    }
  }
  const found = [...best].sort((x, y) => x[1] - y[1]); // equally close: as in the list (number-wise A to Z)
  const close = found.filter(([, d]) => d <= LIMIT + OTHER_STRENGTH).length;
  return found.slice(0, Math.min(limit, Math.max(close, FEW))).map(([r]) => r);
}

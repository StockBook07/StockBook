// Numbers as they are said, in English, Hindi or Punjabi, whichever letters the voice keyboard writes:
// "chaar sau pachaas", "चार सौ पचास", "ਚਾਰ ਸੌ ਪੰਜਾਹ", "four fifty" and "450" are all 450.
import { toLatin } from "./voiceParse";

/** One word -> its plain spelling: "Chaar" and "char", "pachees" and "pachis" become the same. */
export const plainWord = (w) => toLatin(w).toLowerCase().replace(/[^a-z0-9.]/g, "")
  .replace(/chh/g, "ch").replace(/ee/g, "i").replace(/oo/g, "u").replace(/ph/g, "f").replace(/w/g, "v").replace(/([a-z])\1+/g, "$1")
  .replace(/thth/g, "th").replace(/n(a?)be$/, "n$1ve");

const WORDS = `
0 zero शून्य ਸਿਫ਼ਰ sifar
1 one ek एक ਇੱਕ ikk
2 two do दो ਦੋ
3 three teen तीन ਤਿੰਨ tinn tin
4 four chaar चार ਚਾਰ
5 five paanch पांच पाँच ਪੰਜ panj panch
6 six chhe chhah छह छः छे छ ਛੇ cheh
7 seven saat सात ਸੱਤ satt
8 eight aath आठ ਅੱਠ atth
9 nine nau नौ ਨੌਂ ਨੌ naun
10 ten das दस ਦਸ dus
11 eleven gyarah gyara ग्यारह ਗਿਆਰਾਂ giaran gyaran
12 twelve barah bara बारह ਬਾਰਾਂ baran
13 thirteen terah tera तेरह ਤੇਰਾਂ teran
14 fourteen chaudah chauda चौदह ਚੌਦਾਂ chaudan
15 fifteen pandrah pandra पंद्रह पन्द्रह ਪੰਦਰਾਂ pandran
16 sixteen solah sola सोलह ਸੋਲਾਂ solan
17 seventeen satrah satra सत्रह ਸਤਾਰਾਂ sataran
18 eighteen atharah athara अठारह अट्ठारह ਅਠਾਰਾਂ atharan
19 nineteen unnis उन्नीस ਉਨੀ ਉੱਨੀ unni
20 twenty bees बीस ਵੀਹ veeh vih
21 ikkis इक्कीस ਇੱਕੀ ikki
22 bais baees बाईस बाइस ਬਾਈ bai
23 teis teees तेईस तेइस ਤੇਈ tei
24 chaubis चौबीस ਚੌਵੀ ਚੌਬੀ chauvi
25 pachees pacchis पच्चीस ਪੱਚੀ ਪੰਝੀ pachchi pacchi panjhi
26 chhabbis छब्बीस ਛੱਬੀ chhabbi
27 sattais सत्ताईस सत्ताइस ਸਤਾਈ sattai
28 atthais अट्ठाईस अठ्ठाईस अट्ठाइस ਅਠਾਈ atthai athais
29 untis unattis उनतीस उन्तीस ਉਨੱਤੀ unatti
30 thirty tees तीस ਤੀਹ teeh tih
31 ikattis iktis इकतीस इकत्तीस ਇਕੱਤੀ ikatti
32 battis बत्तीस ਬੱਤੀ batti
33 taintis tentis तैंतीस तेंतीस ਤੇਤੀ ਤੇਂਤੀ teti तैतीस taitis
34 chauntis चौंतीस ਚੌਂਤੀ ਚੌਤੀ chaunti chautis
35 paintis pentis पैंतीस ਪੈਂਤੀ painti पैतीस paitis
36 chhattis छत्तीस ਛੱਤੀ chhatti
37 saintis sentis सैंतीस ਸੈਂਤੀ sainti सैतीस saitis
38 adtis artis अड़तीस ਅਠੱਤੀ athatti
39 untalis unchalis उनतालीस उन्तालीस ਉਨਤਾਲੀ untali
40 forty fourty chalis चालीस ਚਾਲੀ chali
41 iktalis इकतालीस ਇਕਤਾਲੀ iktali
42 bayalis byalis बयालीस ब्यालीस ਬਿਆਲੀ ਬਤਾਲੀ biali batali
43 taintalis tentalis तैंतालीस तिरालीस ਤਰਤਾਲੀ ਤਿਰਤਾਲੀ tirtali तैतालिस taitalis
44 chavalis chauvalis चवालीस चौवालीस ਚੁਤਾਲੀ ਚੌਤਾਲੀ chutali chautali
45 paintalis pentalis पैंतालीस ਪੰਤਾਲੀ ਪੈਂਤਾਲੀ paintali पैतालिस ਪੰਜਤਾਲੀ paitalis
46 chhiyalis छियालीस ਛਿਆਲੀ ਛਿਤਾਲੀ chhiali
47 saintalis sentalis सैंतालीस ਸੰਤਾਲੀ ਸੈਂਤਾਲੀ saintali सैतालिस saitalis
48 adtalis artalis अड़तालीस ਅਠਤਾਲੀ athtali
49 unchas उनचास उन्चास ਉਨੰਜਾ unanja ਉਣਿੰਜਾ
50 fifty pachas पचास ਪੰਜਾਹ panjah panja
51 ikyavan ikyawan इक्यावन ਇਕਵੰਜਾ ikvanja ਇਕਵਿੰਜਾ ikvinja
52 bavan बावन ਬਵੰਜਾ bavanja ਬਵਿੰਜਾ
53 tirpan तिरपन तिरेपन ਤਰਵੰਜਾ ਤਿਰਵੰਜਾ tirvanja ਤਰਵਿੰਜਾ
54 chauvan chavan चौवन चव्वन ਚੁਰੰਜਾ ਚੌਰੰਜਾ churanja ਚਰਿੰਜਾ
55 pachpan पचपन ਪਚਵੰਜਾ ਪਚਪਨ pachvanja ਪਚਵਿੰਜਾ
56 chhappan छप्पन ਛਪੰਜਾ ਛਵੰਜਾ chhapanja ਛਪਿੰਜਾ
57 sattavan सत्तावन ਸਤਵੰਜਾ satvanja ਸਤਵਿੰਜਾ
58 atthavan athavan अट्ठावन अठावन ਅਠਵੰਜਾ athvanja ਅੱਠਵਿੰਜਾ
59 unsath उनसठ ਉਨਾਹਠ unahath ਉਣਾਠ
60 sixty saath sath साठ ਸੱਠ
61 iksath इकसठ ਇਕਾਹਠ ikahath ਇਕਾਠ
62 basath बासठ ਬਾਹਠ bahath ਬਾਠ੍ਹ
63 tirsath तिरसठ तिरेसठ ਤਰੇਹਠ ਤਿਰੇਹਠ trehath ਤਰੇਠ੍ਹ
64 chaunsath चौंसठ चौसठ ਚੌਂਹਠ chaunhath ਚੌਠ੍ਹ
65 painsath पैंसठ ਪੈਂਹਠ painhath पैसठ ਪੈਂਠ paisath
66 chhiyasath छियासठ ਛਿਆਹਠ chhiahath ਛਿਆਠ
67 sadsath sarsath सड़सठ ਸਤਾਹਠ satahath
68 adsath arsath अड़सठ ਅਠਾਹਠ athahath ਅੱਠਾਠ
69 unhattar उनहत्तर उनहतर ਉਨੱਤਰ ਉਨਹੱਤਰ unattar
70 seventy sattar सत्तर ਸੱਤਰ
71 ikhattar इकहत्तर ਇਕਹੱਤਰ ikahattar
72 bahattar बहत्तर ਬਹੱਤਰ
73 tihattar तिहत्तर ਤਿਹੱਤਰ ਤਹੱਤਰ
74 chauhattar चौहत्तर ਚੁਹੱਤਰ ਚੌਹੱਤਰ chuhattar
75 pachhattar pichhattar पचहत्तर पिचहत्तर ਪੰਝੱਤਰ ਪਚੱਤਰ ਪਝੱਤਰ panjhattar pachattar ਪੰਜੱਤਰ
76 chhihattar छिहत्तर छियत्तर ਛਿਹੱਤਰ
77 satattar satahattar सतहत्तर सतत्तर ਸਤੱਤਰ ਸਤਹੱਤਰ सत्हत्तर
78 atthattar athhattar अठहत्तर अठत्तर ਅਠੱਤਰ ਅਠਹੱਤਰ
79 unnasi unasi उन्नासी उनासी ਉਨਾਸੀ उन्यासी unyasi
80 eighty assi अस्सी ਅੱਸੀ
81 ikyasi इक्यासी ਇਕਾਸੀ ikasi
82 bayasi byasi बयासी ਬਿਆਸੀ biasi
83 tirasi तिरासी ਤਿਰਾਸੀ ਤਰਾਸੀ
84 chaurasi चौरासी ਚੌਰਾਸੀ ਚਰਾਸੀ
85 pachasi पचासी ਪਚਾਸੀ ਪੰਜਾਸੀ
86 chhiyasi छियासी ਛਿਆਸੀ chhiasi
87 satasi sattasi सत्तासी सतासी ਸਤਾਸੀ
88 atthasi athasi अट्ठासी अठासी ਅਠਾਸੀ अठ्ठासी
89 navasi नवासी ਨਵਾਸੀ ਉਨਾਨਵੇਂ
90 ninety nabbe नब्बे ਨੱਬੇ navve
91 ikyanve ikyanave इक्यानवे ਇਕਾਨਵੇਂ ikanven इक्यानबे
92 banve banave बानवे ਬਾਨਵੇਂ banven बानबे ਬਿਆਨਵੇਂ
93 tiranve tiranave तिरानवे ਤਿਰਾਨਵੇਂ tiranven तिरान्बे ਤਰਾਨਵੇਂ
94 chauranve chauranave चौरानवे ਚੌਰਾਨਵੇਂ chauranven चौरान्बे ਚਰਾਨਵੇਂ
95 pachanve panchanve pachanave पचानवे पंचानवे ਪਚਾਨਵੇਂ ਪੰਚਾਨਵੇਂ pachanven पन्चान्बे pachyanve
96 chhiyanve chhiyanave छियानवे ਛਿਆਨਵੇਂ chhianven छियान्बे
97 sattanve satanve sattanave सत्तानवे सतानवे ਸਤਾਨਵੇਂ satanven सत्तान्बे
98 atthanve athanve atthanave अट्ठानवे अठानवे ਅਠਾਨਵੇਂ athanven अट्ठान्बे
99 ninyanve ninyanave निन्यानवे ਨਿੜਾਨਵੇਂ ਨੜਿੰਨਵੇਂ narinven निन्यान्बे`;
const VALUE = new Map();
WORDS.trim().split("\n").forEach((l) => {
  const [n, ...forms] = l.split(" ");
  forms.forEach((f) => { const k = plainWord(f); if (!VALUE.has(k)) VALUE.set(k, Number(n)); });
});
const set = (text) => new Set(text.split(" ").map(plainWord));
const HUNDRED = set("hundred sau सौ ਸੌ sao so");
const THOUSAND = set("thousand hazaar hazar हजार हज़ार ਹਜ਼ਾਰ ਹਜਾਰ hajar");
const HALF_MORE = set("saadhe sadhe साढ़े साढे ਸਾਢੇ sadhey"); // saadhe teen sau = 350
const QUARTER_MORE = set("sava सवा ਸਵਾ");                      // sava do sau = 225, sava sau = 125
const QUARTER_LESS = set("paune पौने ਪੌਣੇ");                    // paune do sau = 175
const FIXED = new Map([...[..."dhai ढाई ਢਾਈ dhaai adhai".split(" ")].map((w) => [plainWord(w), 2.5]),
  ...[..."dedh डेढ़ डेढ ਡੇਢ derh ded".split(" ")].map((w) => [plainWord(w), 1.5])]);
const POINT = set("point dashamlav पॉइंट पॉइन्ट ਪੁਆਇੰਟ");
const RUPEE = set("rupees rupee rupaye rupaya rupay rupe rupiye rs रुपये रुपए रुपया रूपए रूपये ਰੁਪਏ ਰੁਪਈਏ rupaiye");
const PAISE = set("paise paisa paisey पैसे पैसा ਪੈਸੇ");

const isDigits = (w) => /^\d+(\.\d+)?$/.test(w);
export const isRupee = (w) => RUPEE.has(plainWord(w));

/** The number that begins at words[at] -> { value, used } (how many words it took), or null. */
export function numberAt(words, at = 0) {
  const w = words.map((x) => (/\d[/-]\d/.test(x) ? "" : plainWord(x))); // "50/500" is a strength, not a number
  let i = at;
  if (i >= w.length) return null;
  const unit = () => (VALUE.has(w[i]) ? VALUE.get(w[i]) : null);
  const done = (value) => ({ value: Math.round(value * 100) / 100, used: i - at });
  // "33 rupees 50 paise", "33 point 5"
  const withPaise = (value) => {
    const after = i;
    if (POINT.has(w[i])) {
      let digits = "";
      i++;
      if (isDigits(w[i] || "")) digits = w[i++];
      else {
        const n = unit();
        if (n !== null) { digits = String(n); i++; if (n < 10 && unit() !== null && unit() < 10) digits += String(VALUE.get(w[i++])); }
      }
      if (/^\d{1,2}$/.test(digits)) return done(Number(`${value}.${digits}`));
      i = after;
    }
    if (RUPEE.has(w[i])) {
      let j = i + 1, p = null;
      if (["and", "aur", "te"].includes(w[j])) j++;
      if (isDigits(w[j] || "")) p = Number(w[j]); else if (VALUE.has(w[j])) p = VALUE.get(w[j]);
      if (p !== null && p < 100 && PAISE.has(w[j + 1])) { i = j + 2; return done(value + p / 100); }
    }
    return done(value);
  };
  if (isDigits(w[i])) {
    let v = Number(w[i++]);
    if (THOUSAND.has(w[i]) && v < 100) { v *= 1000; i++; } else if (HUNDRED.has(w[i]) && v < 100) { v *= 100; i++; }
    return withPaise(v);
  }
  // Halves and quarters are of the hundred (or thousand) that follows
  const scale = (k) => (HUNDRED.has(w[k]) ? 100 : THOUSAND.has(w[k]) ? 1000 : 0);
  if (FIXED.has(w[i])) {
    const s = scale(i + 1), v = FIXED.get(w[i]);
    i += s ? 2 : 1;
    return done(v * (s || 1));
  }
  const part = HALF_MORE.has(w[i]) ? 0.5 : QUARTER_MORE.has(w[i]) ? 0.25 : QUARTER_LESS.has(w[i]) ? -0.25 : 0;
  if (part) {
    if (part === 0.25 && scale(i + 1)) { const s = scale(i + 1); i += 2; return done(1.25 * s); }
    if (!VALUE.has(w[i + 1])) return null;
    const v = VALUE.get(w[i + 1]) + part, s = scale(i + 2);
    i += s ? 3 : 2;
    return done(v * (s || 1));
  }
  const small = () => { // up to 99: "pachaas", "forty five"
    const n = unit();
    if (n === null) return null;
    i++;
    if (n >= 20 && n % 10 === 0 && /ty$/.test(w[i - 1]) && unit() > 0 && unit() < 10) return n + VALUE.get(w[i++]);
    return n;
  };
  const start = i;
  let n = HUNDRED.has(w[i]) && ["hundred", "sau"].includes(w[i]) ? 1 : small(); // "sau" by itself: 100
  if (n === null) return null;
  let total = 0;
  if (THOUSAND.has(w[i])) { total = n * 1000; i++; n = small(); if (n === null) return withPaise(total); }
  if (HUNDRED.has(w[i])) {
    total += n * 100; i++;
    if (w[i] === "and" && VALUE.has(w[i + 1])) i++;
    const rest = small();
    return withPaise(total + (rest || 0));
  }
  if (!total && n > 0 && n < 10 && i === start + 1 && unit() >= 10) { total = n * 100; n = small(); } // "four fifty"
  return withPaise(total + n);
}

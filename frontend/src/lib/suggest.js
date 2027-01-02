// The suggestions under a medicine box: names with what was typed in them first, then names that
// only sound or are spelt nearly like it. Those carry `near: true`: the wrong medicine may be among them,
// so Enter never takes one by itself.
import { searchKey, searchWords } from "./search";
import { searchMedicines, soundsLike } from "./medIndex";
import { toLatin } from "./voiceParse";
import { heardAs } from "./heard";
import { splitName } from "./medForm";

const NEAR_MAX = 6;

/** Enough typed to look for names that are only nearly like it (a Hindi letter counts as it sounds). */
export const enoughForNear = (q) => searchKey(toLatin(q)).length >= 4 || /^\s*[A-Z]\.?\s?[A-Z][A-Z.]*\s*$/.test(q) // "GF": a name written as letters
  || !!heardAs(q); // chosen for this before

/** Is every typed word in the name, or every one in the company? (the search on the phone and the server) */
function hasWords(m, words) {
  const nk = searchKey(m.name), ck = searchKey(m.company);
  return words.every((w) => nk.includes(w)) || words.every((w) => ck.includes(w));
}

/**
 * found: what the phone's own search or the server answered. The server puts nearly-spelt names in the same
 * list; here they are told apart. Sounds-alike names from this device come before them.
 */
export function withNear(q, found) {
  const words = searchWords(splitName(q).title); // the form ("Tab") only says which come first
  const sure = [], nearly = [];
  for (const m of found || []) (hasWords(m, words) ? sure : nearly).push(m);
  if (sure.length >= 8 || !enoughForNear(q)) return [...sure, ...nearly.map((m) => ({ ...m, near: true }))];
  const have = new Set(sure.map((m) => m.id));
  const known = new Map(nearly.map((m) => [m.id, m])); // the server's copy also has the MRP and packing
  const near = [];
  for (const m of [...soundsLike(q, NEAR_MAX), ...nearly]) {
    if (have.has(m.id)) continue;
    have.add(m.id);
    near.push({ ...(known.get(m.id) || m), near: true });
  }
  return [...sure, ...near.slice(0, NEAR_MAX)];
}

/** Suggestions from this device alone (works without internet). */
export const suggestHere = (q, limit = 5) => withNear(q, searchMedicines(q, limit)).slice(0, limit);

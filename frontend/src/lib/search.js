// Finding names however they are typed: spaces, dashes, brackets and capitals don't matter,
// and every typed word must be somewhere in the name ("Arip Mt 2" finds "ARIP-MT 2 (TAB)").
// The server searches medicines the same way.
export const searchKey = (text) => (text || "").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
export const searchWords = (q) => (q || "").split(/[^\p{L}\p{N}]+/u).map(searchKey).filter(Boolean);
export function smartMatch(text, q) {
  const words = searchWords(q);
  if (!words.length) return true;
  const key = searchKey(text);
  return words.every((w) => key.includes(w));
}

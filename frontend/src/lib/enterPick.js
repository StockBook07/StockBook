// Which suggestion Enter should take when nobody has touched the arrow keys.
const tidy = (text) => (text || "").trim().replace(/\s+/g, " ").toLowerCase();

/**
 * The first suggestion that starts with what was typed ("Alk" -> "Alkem"), or -1 for none:
 * under 2 letters, or when the typed name is itself in the list (`known`; default: the suggestions).
 */
export function enterPick(names, typed, known = names) {
  const t = tidy(typed);
  if (t.length < 2 || known.some((n) => tidy(n) === t)) return -1;
  return names.findIndex((n) => tidy(n).startsWith(t));
}

// Lists in "number-wise" alphabetical order: numbers first and by their value (2 before 10),
// then A to Z; capitals don't matter.
const collator = new Intl.Collator("en", { numeric: true, sensitivity: "base" });
export const naturalCompare = (a, b) => collator.compare(a || "", b || "");
export const byName = (a, b) => naturalCompare(a.name, b.name);
export const sortNatural = (list) => [...list].sort(naturalCompare);
export const sortByName = (list) => [...list].sort(byName);

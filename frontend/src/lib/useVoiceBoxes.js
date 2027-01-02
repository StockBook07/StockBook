// Item Return List boxes filled by a voice keyboard (Wispr Flow and others). It writes a whole phrase at once
// into the box the cursor is in; fingers write one letter at a time and are left alone.
import { useEffect, useRef } from "react";
import { readItem } from "./voiceItem";
import { companyLike, searchMedicines } from "./medIndex";
import { searchKey } from "./search";
import { focusStep } from "./tally";
import { fillDetails, fillPicked } from "./returnFill";
import { api } from "./api";
import { loginNumber } from "./savedCopy";

const SETTLE_MS = 350; // the phrase may arrive in a few parts
const FIELDS = ["quantity", "medicine_name", "company", "pack", "mrp"];

/** Does the medicine list have this name with this number? null when it doesn't know the name at all. */
export function hasStrength(name, number) {
  const has = (m) => (m.name.match(/\d+(?:\.\d+)?/g) || []).some((n) => Number(n) === Number(number));
  if (searchMedicines(`${name} ${number}`)?.some(has)) return true;
  return searchMedicines(name, 1)?.length ? false : null;
}
/** The medicine with exactly this name (spaces, dashes and capitals don't matter), when there is only one. */
export function exactMedicine(name) {
  const same = (searchMedicines(name, 20) || []).filter((m) => searchKey(m.name) === searchKey(name));
  return same.length === 1 ? same[0] : null;
}

/** What was just written into `before`, wherever the cursor stood in it. */
export function writtenIn(before, after) {
  let a = 0, b = 0;
  while (a < before.length && before[a] === after[a]) a++;
  while (b < before.length - a && before[before.length - 1 - b] === after[after.length - 1 - b]) b++;
  return after.slice(a, after.length - b);
}

/**
 * steps: { quantity, medicine_name, company, pack, mrp } = each box's data-step. Spread the result on the <form>.
 * onPick(medicine): an exact match was said (as if chosen from the list). onHeard({ text, item }): for the test page.
 */
export function useVoiceBoxes({ formRef, form, setForm, steps, onPick, onHeard }) {
  const now = useRef(form);
  now.current = form;
  const cb = useRef({});
  cb.current = { onPick, onHeard };
  const burst = useRef(null);   // { field, before, timer }
  const waiting = useRef(null); // the name needs choosing by hand: { next } = the box to go to afterwards
  const byHand = useRef(new Set()); // boxes last written letter by letter
  const theirs = useRef(new Set()); // boxes the person said or typed; the rest came with the chosen medicine
  const empty = !["medicine_name", "company", "quantity", "pack", "mrp"].some((x) => form[x]);
  useEffect(() => { if (empty) { theirs.current = new Set(); byHand.current = new Set(); } }, [empty]);
  useEffect(() => () => clearTimeout(burst.current?.timer), []);

  // After the name was chosen from the list, go on where the voice left off
  useEffect(() => {
    if (!waiting.current || !form.medicine_id) return;
    const { next } = waiting.current;
    waiting.current = null;
    focusStep(formRef, steps[next || "mrp"]);
  }, [form.medicine_id]); // eslint-disable-line react-hooks/exhaustive-deps

  const settle = () => {
    const b = burst.current;
    burst.current = null;
    const value = now.current[b.field] || "";
    // Said into a box that already had something: the new part counts. A name being written is read whole ("Dolo" + "650").
    const whole = b.field === "medicine_name" && !b.chosen;
    const text = whole ? value : writtenIn(b.before, value);
    // A phone keyboard also writes a word at once (its suggestions, swiping). In a box being typed in by hand
    // that is part of the typing, not something said: left alone.
    if (b.field !== "medicine_name" && b.before && byHand.current.has(b.field) && text !== value) return;
    byHand.current.delete(b.field);
    const item = readItem(text, b.field, hasStrength, companyLike);
    cb.current.onHeard?.({ text, field: b.field, item });
    if (!item) return;
    if (item[b.field] === undefined && !b.before) theirs.current.delete(b.field);
    const { next, skipPack, ...said } = item;
    let exact = said.medicine_name ? exactMedicine(said.medicine_name) : null;
    if (b.field === "medicine_name" && Object.keys(said).length === 1 && !skipPack) {
      // Only a name: "Dolo" may still become "Dolo 650", so it is taken by itself only when no other name goes on from it
      const key = searchKey(said.medicine_name);
      if (exact && (searchMedicines(said.medicine_name, 20) || []).some((m) => m.id !== exact.id && searchKey(m.name).startsWith(key))) exact = null;
      if (!exact && said.medicine_name === value.trim()) { waiting.current = { next }; return; } // as written, its space too
    }
    waiting.current = null;
    Object.keys(said).forEach((x) => theirs.current.add(x));
    const kept = new Set(theirs.current);
    setForm((f) => {
      const filled = { ...f, ...said };
      if (said.medicine_name) {
        filled.medicine_id = null;
        // Another medicine instead of the one chosen before: that one's company, packing and MRP must not stay
        if (b.chosen) ["company", "pack", "mrp"].forEach((x) => { if (!kept.has(x)) filled[x] = ""; });
      }
      if (b.field === "quantity" && said.quantity === undefined) filled.quantity = b.before; // it was no quantity
      if (b.field === "company" && said.company === undefined) filled.company = b.before;
      if (b.field === "pack" && said.pack === undefined) filled.pack = b.before;              // "leave", or only the MRP
      if (b.field === "mrp" && said.mrp === undefined) filled.mrp = b.before;
      return exact ? fillPicked(filled, exact) : filled;
    });
    if (exact) {
      cb.current.onPick?.(exact);
      const mine = loginNumber(); // the database's MRP and packing, a moment later, as after choosing from the list
      api.get(`/medicines/${exact.id}/return-details`, { timeout: 8000 })
        .then(({ data }) => { if (mine === loginNumber()) setForm((f) => fillDetails(f, exact.name, data, exact)); })
        .catch(() => { /* the boxes stay as they were said */ });
    }
    if (said.medicine_name && !exact) { waiting.current = { next }; focusStep(formRef, steps.medicine_name); return; }
    focusStep(formRef, steps[next || "mrp"]);
  };

  return {
    onInputCapture: (e) => {
      const box = Object.keys(steps).find((x) => String(steps[x]) === e.target?.dataset?.step);
      if (box) theirs.current.add(box);
      const field = FIELDS.find((x) => String(steps[x]) === e.target?.dataset?.step);
      if (!field) return;
      const before = (field === "medicine_name" ? e.target.dataset.shown : null) ?? (now.current[field] || ""), value = e.target.value; // the form stands in a box of its own
      const whole = value.length - before.length >= 2 || e.nativeEvent?.inputType === "insertFromPaste"
        || (value.length > 1 && !!value && !value.startsWith(before) && !before.startsWith(value) && Math.abs(value.length - before.length) !== 1);
      if (burst.current && burst.current.field === field) clearTimeout(burst.current.timer);
      else if (whole) burst.current = { field, before, chosen: !!now.current.medicine_id };
      else { byHand.current.add(field); return; }
      burst.current.timer = setTimeout(settle, SETTLE_MS);
    },
  };
}

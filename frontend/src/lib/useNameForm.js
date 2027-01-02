import { useRef, useState } from "react";
import { compose, splitName } from "./medForm";
import { medParts } from "./medIndex";

/** A full name for the two boxes. The packing in a name ("(10TAB)") has its own box elsewhere. */
function apart(value) {
  const p = medParts(value || "");
  const { title, form } = p.form ? p : splitName(value);
  return form ? { title, form } : { title: value || "", form: "" };
}

/**
 * One full name ("ROSUVAS-10MG (10TAB)", or "Rosuvas 10 TAB" when typed: what everything recognises a medicine by)
 * shown as two boxes, Name and Form. put(title, form): a box was typed in. moveForm(): done with the name box, so a
 * form typed in it ("Tab Rosuvas 10") goes to its own; answers the full name.
 */
export function useNameForm(value, onChange) {
  const [box, setBox] = useState(() => apart(value));
  const [given, setGiven] = useState(value); // the full name these two boxes stand for
  const latest = useRef(null);
  let now = box;
  if (given !== value) { // chosen, said or cleared from outside (what put() itself sent is already in the boxes)
    if (latest.current !== value) { now = apart(value); setBox(now); }
    latest.current = null;
    setGiven(value);
  }
  const put = (title, form) => {
    setBox({ title, form });
    const full = title.trim() ? compose(title, form.trim()) : "";
    latest.current = full;
    if (full !== value) onChange(full); else latest.current = null;
    return full;
  };
  const moveForm = () => {
    const s = splitName(now.title);
    if (!s.form || s.pack || (now.form && now.form !== s.form)) return (value || "").trim();
    return put(s.title, s.form);
  };
  return { box: now, put, moveForm };
}

import React, { useId } from "react";
import { FORM_NAMES, oneForm } from "../lib/medForm";

/** The Form box: TAB, SYRUP, CREAM… Small letters turn into capitals, "tablet" into TAB. */
export default function FormInput({ value, onChange, className = "", ...rest }) {
  const list = useId();
  return (
    <>
      <input value={value} list={list} placeholder="Form" aria-label="Form" title="Form: TAB, CAP, SYRUP, CREAM…" autoComplete="off" autoCapitalize="characters" maxLength={20}
        onChange={(e) => onChange(e.target.value.toUpperCase().replace(/^\s+/, ""))}
        onBlur={() => { const v = oneForm(value); if (v !== value) onChange(v); }}
        className={`min-w-0 [&::-webkit-calendar-picker-indicator]:!hidden bg-white border border-[#D9E6E3] text-[#115E59] font-semibold placeholder:font-normal focus:outline-none focus:ring-2 focus:ring-[#0F766E]/40 focus:border-[#0F766E] ${className}`} {...rest} />
      <datalist id={list}>{FORM_NAMES.map((f) => <option key={f} value={f} />)}</datalist>
    </>
  );
}

import React from "react";
import { capFirst } from "../lib/text";
import { useNameForm } from "../lib/useNameForm";
import FormInput from "./FormInput";

/** A plain name box with the Form box beside it (no suggestions). value / onChange: the full name. */
export default function NameForm({ value, onChange, onDone, className = "", wrapClassName = "", formClassName = "", testid, ...rest }) {
  const { box, put, moveForm } = useNameForm(value, onChange);
  return (
    <div className={`flex gap-1.5 min-w-0 ${wrapClassName}`} onBlur={(e) => { if (onDone && !e.currentTarget.contains(e.relatedTarget)) onDone(); }}>
      <input value={box.title} onChange={(e) => put(capFirst(e.target.value), box.form)} onBlur={moveForm} data-testid={testid} className={`flex-1 min-w-0 ${className}`} {...rest} />
      <FormInput value={box.form} onChange={(f) => put(box.title, f)} data-testid={testid && `${testid}-form`} className={`w-[5.25rem] shrink-0 px-2 text-[0.8125rem] ${formClassName}`} />
    </div>
  );
}

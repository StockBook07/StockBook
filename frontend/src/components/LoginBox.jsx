import React, { useId, useState } from "react";
import PasswordInput from "./PasswordInput";
import { typed, wrong } from "../lib/loginBoxes";

const HOW = {
  person: { autoComplete: "name" },
  shop: { autoComplete: "organization" },
  mobile: { type: "tel", inputMode: "numeric", autoComplete: "tel-national" },
  email: { type: "email", inputMode: "email", autoComplete: "email", autoCapitalize: "none" },
  username: { autoComplete: "username", autoCapitalize: "none", autoCorrect: "off", spellCheck: false },
};
const LABEL = "block text-xs text-[#5B6F6B] mb-1";
const INPUT = "w-full px-4 py-2.5 rounded-xl border border-[#D9E6E3] bg-white text-sm focus:outline-none focus:ring-2 focus:ring-[#0F766E]/30";

/** One box of a login that takes only its own kind (lib/loginBoxes.js). What is wrong shows right under it: after
 *  leaving the box, or on every box once `check` is set (someone tapped the button). */
export default function LoginBox({ kind, label, value, onChange, testid, check, optional, hint, labelClass = LABEL, inputClass = INPUT, ...props }) {
  const id = useId();
  const [left, setLeft] = useState(false);
  const bad = (check || (left && value)) && !(optional && !value) ? wrong(kind, value) : "";
  return (
    <div onBlur={() => setLeft(true)}>
      <label className={labelClass} htmlFor={kind === "password" ? undefined : id}>{label}</label>
      {kind === "password" ? (
        <PasswordInput testid={testid} value={value} onChange={onChange} className={inputClass} {...props} />
      ) : (
        <input id={id} type="text" {...HOW[kind]} value={value} onChange={(e) => onChange(typed(kind, e.target.value))} data-testid={testid}
          aria-invalid={!!bad} aria-describedby={bad ? `${id}-bad` : undefined} className={inputClass} {...props} />
      )}
      {bad ? <p id={`${id}-bad`} role="alert" className="mt-1 text-xs text-[#B04A3A]" data-testid={`${testid}-wrong`}>{bad}</p>
        : hint ? <p className="mt-1 text-xs text-[#5B6F6B]">{hint}</p> : null}
    </div>
  );
}

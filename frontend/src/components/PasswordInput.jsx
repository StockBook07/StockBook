import React, { useState } from "react";
import { Eye, EyeOff } from "lucide-react";

/**
 * Password box with an eye button to show / hide what is typed.
 * reveal(): optional — when the box is empty and a password is saved, the eye asks the
 * server for the saved one and shows it (e.g. the Gmail app password).
 */
export default function PasswordInput({ value, onChange, placeholder, className = "", testid, autoComplete = "new-password", reveal, autoFocus, required, onKeyDown, wrapClassName = "" }) {
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const toggle = async () => {
    if (!show && !value && reveal) {
      setBusy(true);
      try {
        const saved = await reveal();
        if (saved) onChange(saved);
      } finally { setBusy(false); }
    }
    setShow((v) => !v);
  };
  return (
    <div className={`relative ${wrapClassName}`}>
      <input type={show ? "text" : "password"} value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
        autoComplete={autoComplete} data-testid={testid} autoFocus={autoFocus} required={required} onKeyDown={onKeyDown}
        autoCapitalize="none" autoCorrect="off" spellCheck={false}
        className={`${className} pr-11`} />
      <button type="button" onClick={toggle} disabled={busy} data-testid={testid ? `${testid}-eye` : undefined}
        title={show ? "Hide password" : "Show password"} aria-label={show ? "Hide password" : "Show password"}
        className="absolute right-1.5 top-1/2 -translate-y-1/2 p-2 rounded-full text-[#6B726C] hover:text-[#2C312E] hover:bg-[#F2EFEB] disabled:opacity-50">
        {show ? <EyeOff size={16} strokeWidth={1.75} /> : <Eye size={16} strokeWidth={1.75} />}
      </button>
    </div>
  );
}

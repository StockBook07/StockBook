import { useEffect, useState } from "react";

// Same width as Tailwind's "md": below it the app shows the phone tab bar
const query = () => (typeof window !== "undefined" && window.matchMedia ? window.matchMedia("(max-width: 767px)") : null);

/** True on phone-sized screens; follows turning or resizing. */
export function useIsPhone() {
  const [phone, setPhone] = useState(() => !!query()?.matches);
  useEffect(() => {
    const q = query();
    if (!q) return;
    const on = () => setPhone(q.matches);
    on();
    q.addEventListener?.("change", on);
    return () => q.removeEventListener?.("change", on);
  }, []);
  return phone;
}

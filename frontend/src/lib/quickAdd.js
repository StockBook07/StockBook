// The round "+" button in the phone tab bar: from any page it opens the home page with the cursor
// in the item box, ready to note a medicine.
import { useEffect, useRef } from "react";

let pending = false;
const EVENT = "stockbook-quick-add";

export function requestQuickAdd() {
  pending = true;
  window.dispatchEvent(new Event(EVENT));
}

/** Put the cursor in the page's main item box (the one marked data-main-input). */
export function focusMainInput() {
  const box = document.querySelector("[data-main-input] input, [data-main-input] textarea");
  if (!box) return false;
  box.scrollIntoView({ block: "center", behavior: "smooth" });
  box.focus({ preventScroll: true });
  return true;
}

/** Home pages call this: when "+" is pressed (now, or before this page opened) the item box gets the cursor. */
export function useQuickAdd(onAdd = focusMainInput) {
  const cb = useRef(onAdd);
  cb.current = onAdd;
  useEffect(() => {
    const run = () => { if (!pending) return; pending = false; setTimeout(() => cb.current(), 120); };
    run();
    window.addEventListener(EVENT, run);
    return () => window.removeEventListener(EVENT, run);
  }, []);
}

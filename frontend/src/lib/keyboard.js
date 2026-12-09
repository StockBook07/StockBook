import { useEffect, useState } from "react";
import { hasMouse } from "./shortcuts";

const NO_KEYS = new Set(["checkbox", "radio", "button", "submit", "reset", "file", "range", "color", "image", "hidden"]);

/** Is something focused that brings up the phone's keyboard? */
function typingFocused() {
  const el = document.activeElement;
  if (!el || el === document.body) return false;
  if (el.isContentEditable) return true;
  if (el.tagName === "TEXTAREA") return !el.readOnly;
  if (el.tagName === "INPUT") return !el.readOnly && !NO_KEYS.has((el.type || "text").toLowerCase());
  return false;
}

/** Phones: true while the on-screen keyboard is up, so bottom bars can step out of its way. */
export function useKeyboardOpen() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (hasMouse()) return undefined; // computers: no on-screen keyboard
    let tallest = { w: window.innerWidth, h: window.innerHeight };
    let timer;
    const check = () => {
      if (window.innerWidth !== tallest.w) tallest = { w: window.innerWidth, h: window.innerHeight }; // turned sideways
      tallest.h = Math.max(tallest.h, window.innerHeight);
      const vv = window.visualViewport;
      const shrunk = tallest.h - Math.min(window.innerHeight, vv ? vv.height : window.innerHeight) > 150;
      setOpen(typingFocused() || shrunk);
    };
    // Moving from one box to the next blurs then focuses: wait a moment so the bar doesn't flash.
    const later = () => { clearTimeout(timer); timer = setTimeout(check, 120); };
    document.addEventListener("focusin", check);
    document.addEventListener("focusout", later);
    window.addEventListener("resize", later);
    window.visualViewport?.addEventListener("resize", later);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("focusin", check);
      document.removeEventListener("focusout", later);
      window.removeEventListener("resize", later);
      window.visualViewport?.removeEventListener("resize", later);
    };
  }, []);
  return open;
}

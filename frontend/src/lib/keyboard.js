import { useEffect, useState } from "react";
import { hasMouse } from "./shortcuts";

/** Phones: true while the on-screen keyboard is up, so bottom bars can step out of its way.
 *  Judged by the screen getting shorter (not by which box is selected: closing the keyboard
 *  with the back button leaves the box selected), so the bar is back the moment the keyboard goes. */
export function useKeyboardOpen() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (hasMouse()) return undefined; // computers: no on-screen keyboard
    let tallest = { w: window.innerWidth, h: window.innerHeight };
    const check = () => {
      const vv = window.visualViewport;
      const h = Math.min(window.innerHeight, vv ? vv.height : window.innerHeight);
      if (window.innerWidth !== tallest.w) tallest = { w: window.innerWidth, h }; // turned sideways
      tallest.h = Math.max(tallest.h, window.innerHeight);
      setOpen(tallest.h - h > 150);
    };
    check();
    window.addEventListener("resize", check);
    window.visualViewport?.addEventListener("resize", check);
    return () => {
      window.removeEventListener("resize", check);
      window.visualViewport?.removeEventListener("resize", check);
    };
  }, []);
  return open;
}

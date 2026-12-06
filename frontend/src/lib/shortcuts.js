// Keyboard shortcuts for computers (AppShell turns them on for every page):
//   /        cursor in the page's main box (marked data-main-input)
//   Ctrl+S   presses the Save button of the open box (marked data-save-shortcut)
//   Esc      closes the open edit box (its Cancel button is marked data-esc-close)
// And on a computer the cursor is already in the main box when a page opens.
import { useEffect } from "react";

const shown = (el) => !!el && el.getClientRects().length > 0 && !el.closest("[hidden]");
const isTyping = (el) => !!el?.closest?.("input, textarea, select, [contenteditable=true]");
export const hasMouse = () => typeof window !== "undefined" && window.matchMedia?.("(pointer: fine)").matches;

// Most recently opened box: dialogs come later in the page, so the last one shown is on top
const lastShown = (sel) => [...document.querySelectorAll(sel)].filter(shown).pop();

/** The text box to put the cursor in. A marked wrapper gives its first box (lowest step). */
function mainBox() {
  const marked = [...document.querySelectorAll("[data-main-input]")].filter(shown)[0];
  if (!marked) return null;
  if (marked.matches("input, textarea")) return marked;
  const boxes = [...marked.querySelectorAll("input:not([type=checkbox]):not([type=radio]):not([type=file]), textarea")].filter(shown);
  const stepped = boxes.filter((b) => b.dataset.step !== undefined).sort((a, b) => Number(a.dataset.step) - Number(b.dataset.step));
  return stepped[0] || boxes[0] || null;
}

export function focusMainBox() {
  const box = mainBox();
  if (!box) return false;
  box.focus();
  return true;
}

function onKey(e) {
  if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !isTyping(e.target)) {
    if (focusMainBox()) e.preventDefault();
    return;
  }
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === "s") {
    e.preventDefault(); // never the browser's "save page"
    // The Save nearest to the cursor: its own box's Save button, or the form it is typing in
    for (let el = isTyping(e.target) ? e.target : null; el && el !== document.body; el = el.parentElement) {
      if (el.tagName === "FORM") { el.requestSubmit(); return; }
      const near = [...el.querySelectorAll("[data-save-shortcut]")].filter(shown).pop();
      if (near) { if (!near.disabled) near.click(); return; }
    }
    const btn = lastShown(".fixed [data-save-shortcut]") || lastShown("[data-save-shortcut]");
    if (btn && !btn.disabled) btn.click();
    return;
  }
  if (e.key === "Escape" && !e.defaultPrevented) {
    const btn = lastShown("[data-esc-close]");
    if (btn) { e.preventDefault(); btn.click(); }
  }
}

/** Turns the shortcuts on, and puts the cursor in the main box whenever `page` changes. */
export function useShortcuts(page) {
  useEffect(() => {
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (!hasMouse()) return undefined; // phones: no keyboard popping up by itself
    let tries = 0;
    const timer = setInterval(() => {
      const busy = document.activeElement && document.activeElement !== document.body;
      if (busy || focusMainBox() || ++tries > 20) clearInterval(timer); // page parts load lazily: keep looking for 2 s
    }, 100);
    return () => clearInterval(timer);
  }, [page]);
}

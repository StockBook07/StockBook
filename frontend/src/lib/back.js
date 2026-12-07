// The phone's Back button (Android app): one step back, like undoing the last move —
// closes the open list / menu / box first (the Quantity box goes back to the item name, as Esc does),
// then goes to the page before, then to the home page. At the home page with nothing open the app
// goes to the background (answer false), instead of asking "Close the app?".
const shown = (el) => !!el && el.getClientRects().length > 0;
const visible = (sel) => [...document.querySelectorAll(sel)].filter(shown);

function pressEscape() {
  const target = document.activeElement && document.activeElement !== document.body ? document.activeElement : document.body;
  // false: nothing used it (no box or list here listens for Esc)
  return !target.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", code: "Escape", keyCode: 27, bubbles: true, cancelable: true }));
}

const OPEN = "[data-testid=suggestion-list], [data-testid=menu-backdrop], .fixed.inset-0, [role=dialog]";

export function goBackOneStep(navigate, home) {
  const open = visible(OPEN);
  if (open.length) {
    const top = open[open.length - 1];
    if (pressEscape()) return true;
    // A box that doesn't close with Esc: press its Cancel / Close button
    setTimeout(() => {
      if (!shown(top) || !document.contains(top)) return;
      const btn = [...top.querySelectorAll("button")].filter(shown)
        .find((b) => b.matches("[data-esc-close], [aria-label*=lose i], [aria-label*=ancel i]") || /^(cancel|close|no)$/i.test(b.textContent.trim()));
      if (btn) btn.click();
    }, 60);
    return true;
  }
  if (!home || window.location.pathname === home) return false; // home page: nothing to go back to
  const idx = window.history.state && window.history.state.idx;
  if (idx > 0) window.history.back();
  else navigate(home, { replace: true });
  return true;
}

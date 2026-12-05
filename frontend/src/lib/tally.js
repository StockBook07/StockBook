// Tally-style keys for a row of boxes:
//   Enter / Next / Go           -> the next box (from the last box: save)
//   Esc, or Backspace in an empty box -> the previous box (from the first box: onBackFromFirst)
// Boxes take part by having data-step="1", "2", … (their order, whatever the layout).
// A suggestion list that is open handles its own keys first (picking with Enter then also moves on;
// the first Esc only closes the list).

export function stepFields(container) {
  if (!container) return [];
  return [...container.querySelectorAll("[data-step]")]
    .filter((f) => !f.disabled && f.offsetParent !== null)
    .sort((a, b) => Number(a.dataset.step) - Number(b.dataset.step));
}

export function focusField(f) {
  if (!f) return;
  f.focus();
  try { const n = (f.value || "").length; f.setSelectionRange(n, n); } catch { /* not a text box */ }
}

/** Put the cursor in box number `step` (default: the first) of a container (a ref or an element). */
export function focusStep(container, step) {
  const el = container && "current" in container ? container.current : container;
  const fields = stepFields(el);
  const f = step ? fields.find((x) => x.dataset.step === String(step)) : fields[0];
  setTimeout(() => focusField(f), 0);
}

/** Mark a key press as "a suggestion was picked with it" (so Enter still moves to the next box). */
export function markPicked(e) { if (e?.nativeEvent) e.nativeEvent.stockbookPicked = true; }

/** onKeyDown for the container holding the boxes. */
export function tallyKeys({ onSubmit, onBackFromFirst } = {}) {
  return (e) => {
    const el = e.target;
    if (!el || !el.dataset || el.dataset.step === undefined) return;
    const fields = stepFields(e.currentTarget);
    const i = fields.indexOf(el);
    if (i < 0) return;
    if (e.key === "Enter") {
      if (e.defaultPrevented && !e.nativeEvent?.stockbookPicked) return;
      e.preventDefault();
      if (i < fields.length - 1) focusField(fields[i + 1]);
      else onSubmit?.(e.currentTarget);
      return;
    }
    const back = e.key === "Escape" || (e.key === "Backspace" && (el.value || "") === "");
    if (!back || e.defaultPrevented) return;
    e.preventDefault();
    e.stopPropagation();
    if (i > 0) focusField(fields[i - 1]);
    else onBackFromFirst?.();
  };
}

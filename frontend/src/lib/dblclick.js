// Double-click a row to edit it (same as its pencil button). Double-clicks on buttons,
// ticks and boxes inside the row keep doing their own thing.
export const editOnDoubleClick = (edit) => (e) => {
  if (e.target.closest?.("button, input, textarea, select, a, label")) return;
  window.getSelection?.()?.removeAllRanges(); // not the word that a double-click selects
  edit();
};

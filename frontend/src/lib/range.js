// Shift + click on a tick box: tick (or untick) every item between the last one clicked and this one.
// ids = the items in the order they are shown; last = a ref holding the last click.
// The order is remembered at the first click: on the board a ticked item moves down the list,
// but "between" still means between them as they were shown when you started.
export function rangeIds(e, ids, last, id) {
  const shift = e?.shiftKey || e?.nativeEvent?.shiftKey;
  const from = last.current;
  const keep = shift && from && from.ids.includes(id) ? from.ids : ids;
  last.current = { id, ids: keep };
  if (!shift || !from) return null;
  const list = from.ids.includes(id) && from.ids.includes(from.id) ? from.ids : ids;
  const a = list.indexOf(from.id), b = list.indexOf(id);
  if (a < 0 || b < 0 || a === b) return null;
  return list.slice(Math.min(a, b), Math.max(a, b) + 1);
}

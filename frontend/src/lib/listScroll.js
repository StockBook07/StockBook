// Arrow keys in a suggestion list: scroll the list so the highlighted line stays in sight.
// (Only the list scrolls, not the page.) The list must be the positioned parent of its lines.
export function keepInView(list, index) {
  if (!list) return;
  if (index < 0) { list.scrollTop = 0; return; } // new letters typed: back to the top
  const el = list.children[index];
  if (!el) return;
  const top = el.offsetTop, bottom = top + el.offsetHeight;
  if (top < list.scrollTop) list.scrollTop = top;
  else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
}

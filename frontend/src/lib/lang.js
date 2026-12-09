/**
 * App language, chosen per phone / computer (English unless someone picks हिन्दी).
 * Hindi works by swapping the app's own fixed words on screen (buttons, menus, messages) for the
 * Hindi ones in lib/hindi.js. Typed things (medicine names, people, notes) are never touched.
 */
const KEY = "stockbook-lang";
export const LANGS = [
  { id: "en", label: "English" },
  { id: "hi", label: "हिन्दी" },
];

export function getLang() {
  try { return localStorage.getItem(KEY) === "hi" ? "hi" : "en"; } catch { return "en"; }
}

export function setLang(id) {
  if (id === getLang()) return;
  try { localStorage.setItem(KEY, id === "hi" ? "hi" : "en"); } catch { /* private mode */ }
  window.location.reload(); // simplest way to show every screen in the new language
}

const SKIP = new Set(["SCRIPT", "STYLE", "TEXTAREA", "INPUT", "SELECT", "OPTION", "CODE", "PRE"]);
const ATTRS = ["placeholder", "title", "aria-label"];

function makeSwap(dict, patterns) {
  return (text) => {
    if (!text) return null;
    const t = text.trim();
    if (!t || t.length > 120) return null;
    let hit = dict[t];
    if (hit === undefined) {
      for (const [re, to] of patterns) {
        if (re.test(t)) { hit = t.replace(re, to); break; }
      }
    }
    if (hit === undefined || hit === t) return null;
    const start = text.indexOf(t);
    return text.slice(0, start) + hit + text.slice(start + t.length);
  };
}

function skipped(el) {
  for (let e = el; e && e !== document.body; e = e.parentElement) {
    if (SKIP.has(e.tagName) || e.isContentEditable || e.hasAttribute?.("data-no-translate")) return true;
  }
  return false;
}

/** Turn on Hindi for this page (does nothing in English). */
export async function startLanguage() {
  if (getLang() !== "hi" || typeof MutationObserver === "undefined") return;
  document.documentElement.lang = "hi";
  const mod = await import("./hindi");
  const swap = makeSwap(mod.default, mod.PATTERNS);

  const doText = (node) => {
    const p = node.parentElement;
    if (!p || skipped(p)) return;
    const to = swap(node.nodeValue);
    if (to !== null) node.nodeValue = to;
  };
  const doAttrs = (el) => {
    if (el.hasAttribute("data-no-translate")) return;
    for (const a of ATTRS) {
      const v = el.getAttribute(a);
      if (v) {
        const to = swap(v);
        if (to !== null) el.setAttribute(a, to);
      }
    }
  };
  const walk = (root) => {
    if (root.nodeType === 3) { doText(root); return; }
    if (root.nodeType !== 1) return;
    doAttrs(root); // placeholders of boxes too
    if (SKIP.has(root.tagName)) return;
    const tw = document.createTreeWalker(root, NodeFilter.SHOW_TEXT | NodeFilter.SHOW_ELEMENT);
    for (let n = tw.nextNode(); n; n = tw.nextNode()) {
      if (n.nodeType === 3) doText(n);
      else doAttrs(n);
    }
  };

  walk(document.body);
  new MutationObserver((list) => {
    for (const m of list) {
      if (m.type === "characterData") doText(m.target);
      else if (m.type === "attributes") doAttrs(m.target);
      else m.addedNodes.forEach(walk);
    }
  }).observe(document.body, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ATTRS });
}

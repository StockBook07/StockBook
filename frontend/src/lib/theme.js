// Light / dark / auto (same as the phone or computer).
// Dark mode is made from the app's own colours: every colour rule in the loaded CSS gets a dark
// twin under `html.dark` (light backgrounds become dark, dark text becomes light), so every screen,
// including new ones, follows without writing a second set of styles.
import { useEffect, useState } from "react";

const KEY = "stockbook-theme";
const EVENT = "stockbook-theme";
const media = () => (window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null);

let memoryChoice = null; // when the browser blocks storage, the choice still holds until the page closes
export const getThemeChoice = () => {
  try { return localStorage.getItem(KEY) || memoryChoice || "system"; } catch { return memoryChoice || "system"; }
};
// Is the phone / computer itself in dark mode? The Android app asks the phone directly
// (its web view does not always pass the phone's setting on).
const systemDark = () => {
  try {
    const a = window.StockbookAndroid;
    if (a && typeof a.isNightMode === "function") return !!a.isNightMode();
  } catch { /* old app */ }
  return !!media()?.matches;
};
const resolve = (choice) => (choice === "dark" || (choice === "system" && systemDark()) ? "dark" : "light");

// Fixed colours for the main neutrals; everything else is worked out below
const FIXED = {
  bg: { ffffff: "#16201f", f5faf9: "#0e1615", eaf3f1: "#1e2a28", d9e6e3: "#2a3836", f0f6f5: "#192321" },
  text: { "1a2e2c": "#e4ecea", "5b6f6b": "#9fb2ae", "0f766e": "#5ec4b6", "115e59": "#7dd3c7" },
  border: { d9e6e3: "#2c3a38", e5efed: "#243130", "0f766e": "#2c9c8e" },
}

function rgbToHsl(r, g, b) {
  r /= 255; g /= 255; b /= 255;
  const max = Math.max(r, g, b), min = Math.min(r, g, b);
  let h = 0, s = 0;
  const l = (max + min) / 2;
  if (max !== min) {
    const d = max - min;
    s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
    h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
    h /= 6;
  }
  return [h, s, l];
}
function hslToHex(h, s, l) {
  const f = (n) => {
    const k = (n + h * 12) % 12;
    const a = s * Math.min(l, 1 - l);
    const c = l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1));
    return Math.round(c * 255).toString(16).padStart(2, "0");
  };
  return `#${f(0)}${f(8)}${f(4)}`;
}
const hex = (r, g, b) => [r, g, b].map((x) => x.toString(16).padStart(2, "0")).join("");

function darkColor(kind, r, g, b) {
  const fixed = FIXED[kind][hex(r, g, b)];
  if (fixed) return fixed;
  const [h, s, l] = rgbToHsl(r, g, b);
  if (kind === "bg") {
    if (l > 0.8) return hslToHex(h, s * 0.45, Math.min(0.3, 0.11 + (1 - l) * 0.9));
    if (l < 0.25) return hslToHex(h, s, l + 0.14);
    return null; // coloured buttons stay as they are
  }
  if (kind === "text") {
    if (l < 0.4) return hslToHex(h, Math.min(s, 0.5), 0.92 - l * 0.4);
    if (l < 0.66) return hslToHex(h, s, Math.min(0.85, l + 0.22));
    return null;
  }
  if (l > 0.75) return hslToHex(h, s * 0.4, 0.2 + (1 - l) * 0.5);
  if (l < 0.3) return hslToHex(h, s, l + 0.35);
  return null;
}

const KIND = (prop) => {
  if (/^(background|background-color|--tw-gradient-(from|to|stops))$/.test(prop)) return "bg";
  if (/^(color|fill|caret-color|text-decoration-color|-webkit-text-fill-color)$/.test(prop)) return "text";
  if (/^(border(-(top|right|bottom|left))?(-color)?|outline-color|--tw-ring-color|--tw-ring-offset-color)$/.test(prop)) return "border";
  return null;
};

const COLOR_RE = /rgba?\(\s*(\d{1,3})[\s,]+(\d{1,3})[\s,]+(\d{1,3})\s*([^)]*)\)|#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b/g;

function darkValue(kind, value) {
  let changed = false;
  const out = value.replace(COLOR_RE, (m, r, g, b, rest, hx) => {
    let R, G, B;
    if (hx) {
      const full = hx.length === 3 ? hx.split("").map((c) => c + c).join("") : hx;
      R = parseInt(full.slice(0, 2), 16); G = parseInt(full.slice(2, 4), 16); B = parseInt(full.slice(4, 6), 16);
    } else { R = +r; G = +g; B = +b; }
    const d = darkColor(kind, R, G, B);
    if (!d) return m;
    changed = true;
    if (hx) return d;
    const [dr, dg, db] = [1, 3, 5].map((i) => parseInt(d.slice(i, i + 2), 16));
    return m.startsWith("rgba") ? `rgba(${dr}, ${dg}, ${db}${rest})` : `rgb(${dr} ${dg} ${db}${rest ? " " + rest.trim() : ""})`;
  });
  return changed ? out : null;
}

// Split "a, b" selector lists (a comma written as "\\," inside a class name is not a split)
const splitSelectors = (text) => {
  const out = [];
  let cur = "";
  for (let i = 0; i < text.length; i++) {
    if (text[i] === "\\") { cur += text[i] + (text[i + 1] || ""); i++; continue; }
    if (text[i] === ",") { out.push(cur); cur = ""; continue; }
    cur += text[i];
  }
  out.push(cur);
  return out;
};

const prefix = (selectors) => splitSelectors(selectors).map((s) => {
  s = s.trim();
  if (/^html\b/.test(s)) return s.replace(/^html/, "html.dark");
  if (/^:root\b/.test(s)) return null;
  return `html.dark ${s}`;
}).filter(Boolean).join(",");

function darkRules(rules) {
  let css = "";
  for (const rule of rules) {
    if (rule.type === 1) { // style rule
      const decl = [];
      const hint = /placeholder/.test(rule.selectorText); // hint text in empty boxes stays dim
      for (let i = 0; i < rule.style.length; i++) {
        const prop = rule.style[i];
        const kind = KIND(prop);
        if (!kind) continue;
        const v = hint && kind === "text" ? "#7d847e" : darkValue(kind, rule.style.getPropertyValue(prop));
        if (v) decl.push(`${prop}:${v}`);
      }
      const sel = decl.length && prefix(rule.selectorText);
      if (sel) css += `${sel}{${decl.join(";")}}\n`;
    } else if (rule.type === 4 && rule.cssRules) { // @media
      const inner = darkRules(rule.cssRules);
      if (inner) css += `@media ${rule.conditionText || rule.media.mediaText}{${inner}}\n`;
    }
  }
  return css;
}

// Each style sheet gets its dark twin once it has loaded; sheets that load later (slow phone
// network, screens opened later, toasts) are picked up as they arrive.
const done = new WeakMap(); // sheet node -> number of rules turned dark
function buildDarkCss() {
  let el = document.getElementById("stockbook-dark");
  let css = "";
  for (const sheet of Array.from(document.styleSheets)) {
    const node = sheet.ownerNode;
    if (!node || node.id === "stockbook-dark") continue;
    let rules;
    try { rules = sheet.cssRules; } catch { continue; } // not loaded yet, or another site's sheet
    if (!rules || !rules.length || done.get(node) === rules.length) continue;
    done.set(node, rules.length);
    css += darkRules(rules);
  }
  if (!css) return;
  if (!el) {
    el = document.createElement("style");
    el.id = "stockbook-dark";
    document.head.appendChild(el);
  } else if (el !== document.head.lastElementChild) {
    document.head.appendChild(el); // stay last so the dark colours win
  }
  el.appendChild(document.createTextNode(css));
}

let watching = false;
function watchStyles() {
  if (watching || typeof MutationObserver === "undefined") return;
  watching = true;
  const again = () => { if (document.documentElement.classList.contains("dark")) buildDarkCss(); };
  window.addEventListener("load", again);
  document.addEventListener("load", (e) => { if (e.target?.tagName === "LINK") again(); }, true);
  new MutationObserver(again).observe(document.head, { childList: true });
}

export function applyTheme(choice = getThemeChoice()) {
  const mode = resolve(choice);
  const root = document.documentElement;
  watchStyles();
  if (mode === "dark") buildDarkCss();
  root.classList.toggle("dark", mode === "dark");
  root.style.colorScheme = mode;
  root.style.background = "";
  // The title bar: a page with its own bar colour (data-bar) keeps it in light and dark
  const bar = document.querySelector('meta[name="theme-color"]');
  bar?.setAttribute("content", bar.dataset.bar || (mode === "dark" ? "#121513" : "#0F766E"));
  try { window.StockbookAndroid?.setDarkBars?.(mode === "dark"); } catch { /* old app */ }
  return mode;
}

export function setThemeChoice(choice) {
  memoryChoice = choice;
  try { localStorage.setItem(KEY, choice); } catch { /* private mode */ }
  applyTheme(choice);
  window.dispatchEvent(new Event(EVENT));
}

/** [choice, resolved mode] — re-renders when the choice or the phone's own setting changes. */
export function useTheme() {
  const [state, setState] = useState(() => [getThemeChoice(), resolve(getThemeChoice())]);
  useEffect(() => {
    const update = () => setState([getThemeChoice(), applyTheme()]);
    const mq = media();
    window.addEventListener(EVENT, update);
    if (mq?.addEventListener) mq.addEventListener("change", update);
    else mq?.addListener?.(update); // older iPhones / browsers
    window.addEventListener("storage", update);
    window.addEventListener("stockbook-system-theme", update); // the Android app: phone switched light / dark
    document.addEventListener("visibilitychange", update);     // back to the app after changing the phone's setting
    return () => {
      window.removeEventListener(EVENT, update);
      if (mq?.removeEventListener) mq.removeEventListener("change", update);
      else mq?.removeListener?.(update);
      window.removeEventListener("stockbook-system-theme", update);
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("storage", update);
    };
  }, []);
  return state;
}

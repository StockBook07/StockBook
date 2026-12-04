// Light / dark / auto (same as the phone or computer).
// Dark mode is made from the app's own colours: every colour rule in the loaded CSS gets a dark
// twin under `html.dark` (light backgrounds become dark, dark text becomes light), so every screen,
// including new ones, follows without writing a second set of styles.
import { useEffect, useState } from "react";

const KEY = "stockbook-theme";
const EVENT = "stockbook-theme";
const media = () => (window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null);

export const getThemeChoice = () => {
  try { return localStorage.getItem(KEY) || "system"; } catch { return "system"; }
};
const resolve = (choice) => (choice === "dark" || (choice === "system" && media()?.matches) ? "dark" : "light");

// Fixed colours for the main neutrals; everything else is worked out below
const FIXED = {
  bg: { ffffff: "#1c201e", f9f8f6: "#121513", f2efeb: "#262b28", e5e1db: "#333935", f6f5f2: "#1f2321" },
  text: { "2c312e": "#e6e8e4", "6b726c": "#a3aaa4", "4a5d4e": "#9fbfa5", "3d4d40": "#a9c7ae" },
  border: { e5e1db: "#353b37", efece7: "#2c312e", "4a5d4e": "#6f8a74" },
};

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

let built = false;
function buildDarkCss() {
  if (built) return;
  let css = "";
  for (const sheet of Array.from(document.styleSheets)) {
    if (sheet.ownerNode?.id === "stockbook-dark") continue;
    try { css += darkRules(sheet.cssRules); } catch { /* another site's sheet */ }
  }
  if (!css) return; // styles not loaded yet: try again on the next change
  built = true;
  const el = document.createElement("style");
  el.id = "stockbook-dark";
  el.textContent = css;
  document.head.appendChild(el);
}

export function applyTheme(choice = getThemeChoice()) {
  const mode = resolve(choice);
  const root = document.documentElement;
  if (mode === "dark") buildDarkCss();
  root.classList.toggle("dark", mode === "dark");
  root.style.colorScheme = mode;
  root.style.background = "";
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", mode === "dark" ? "#121513" : "#4A5D4E");
  return mode;
}

export function setThemeChoice(choice) {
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
    mq?.addEventListener?.("change", update);
    window.addEventListener("storage", update);
    return () => {
      window.removeEventListener(EVENT, update);
      mq?.removeEventListener?.("change", update);
      window.removeEventListener("storage", update);
    };
  }, []);
  return state;
}

// Live effects (small animations) on this device: on unless switched off in Settings
// or the phone asks for less motion.
const KEY = "stockbook-motion";

export const motionOn = () => {
  try { if (localStorage.getItem(KEY) === "off") return false; } catch { /* private mode */ }
  try { return !window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch { return true; }
};
export const motionSetting = () => { try { return localStorage.getItem(KEY) !== "off"; } catch { return true; } };

export function applyMotion() {
  document.documentElement.classList.toggle("no-motion", !motionSetting());
}

export function setMotion(on) {
  try { localStorage.setItem(KEY, on ? "on" : "off"); } catch { /* private mode */ }
  applyMotion();
}

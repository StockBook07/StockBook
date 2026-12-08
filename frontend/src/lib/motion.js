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

const COLORS = ["#0F766E", "#14998A", "#2DBBA8", "#C9822B", "#FFC75A", "#E0368A", "#5B8DEF"];

/** A short burst of confetti (e.g. the whole day's list is ordered). */
export function celebrate(from = null) {
  if (!motionOn()) return;
  const x0 = from ? from.x : window.innerWidth / 2;
  const y0 = from ? from.y : Math.min(window.innerHeight * 0.4, 320);
  const box = document.createElement("div");
  box.setAttribute("aria-hidden", "true");
  for (let i = 0; i < 46; i++) {
    const p = document.createElement("span");
    p.className = "confetti-piece";
    const ang = (Math.random() * Math.PI) - Math.PI; // upwards half, then falls
    const dist = 120 + Math.random() * 220;
    p.style.left = `${x0}px`; p.style.top = `${y0}px`;
    p.style.background = COLORS[i % COLORS.length];
    p.style.setProperty("--dx", `${Math.cos(ang) * dist}px`);
    p.style.setProperty("--dy", `${Math.sin(ang) * dist * 0.6 + 260 + Math.random() * 160}px`);
    p.style.setProperty("--rot", `${(Math.random() * 720 - 360).toFixed(0)}deg`);
    p.style.setProperty("--t", `${(1.1 + Math.random() * 0.8).toFixed(2)}s`);
    if (i % 3 === 0) { p.style.width = "7px"; p.style.height = "7px"; p.style.borderRadius = "50%"; }
    box.appendChild(p);
  }
  document.body.appendChild(box);
  setTimeout(() => box.remove(), 2200);
}

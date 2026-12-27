import React from "react";
import ReactDOM from "react-dom/client";
import "@/index.css";
import { applyTheme } from "@/lib/theme";
import { applyMotion } from "@/lib/motion";
import { startLanguage } from "@/lib/lang";
import { applyTextSize } from "@/lib/textSize";

/** Puts an app on the page, with everything that must be ready before its first screen. */
export function startApp(app) {
  applyTheme(); // light / dark / same as the phone, before the first screen
  applyMotion(); // live effects on/off (Settings)
  startLanguage(); // हिन्दी on this phone, if someone chose it
  applyTextSize(); // bigger / smaller letters on this phone (Settings → Text size)

  const root = ReactDOM.createRoot(document.getElementById("root"));
  // Installable app (PWA): the service worker only works on https:// or localhost
  if ("serviceWorker" in navigator && (window.isSecureContext || window.location.hostname === "localhost")) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/service-worker.js").catch((err) => console.error("Service worker:", err));
    });
  }

  // Remember the browser's "install app" offer so the app can show its own Install button
  window.__stockbookInstall = null;
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    window.__stockbookInstall = e;
    window.dispatchEvent(new Event("stockbook-installable"));
  });

  root.render(
    <React.StrictMode>
      {app}
    </React.StrictMode>,
  );
}

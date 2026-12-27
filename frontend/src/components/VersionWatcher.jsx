import React, { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { RefreshCw } from "lucide-react";
import { reloadToNewest } from "../lib/reload";

/** Keeps every open screen on the newest version without stopping work:
 *  - shows a small "Reconnecting…" note while the server restarts (requests are retried)
 *  - when a new version is running, refreshes by itself at a quiet moment
 *    (screen in the background, or nobody typing for a few seconds and no half-filled box).
 *  headers: sent with the version check, for another app of this server with its own build.
 *  atOnce: opened from an older saved page and not touched yet: refresh right away,
 *  so a version or a password isn't being typed when the page changes. */
const myBuild = () => {
  const s = document.querySelector('script[src*="/static/js/main."]');
  const m = s && s.getAttribute("src").match(/main\.([0-9a-f]+)\.js/);
  return m ? m[1] : "";
};

const SKIP_TYPES = new Set(["checkbox", "radio", "file", "hidden", "date", "month", "range", "color", "submit", "button"]);

function busyTyping() {
  const a = document.activeElement;
  if (a && (a.tagName === "INPUT" || a.tagName === "TEXTAREA" || a.tagName === "SELECT" || a.isContentEditable)) return true;
  // Something typed in an open dialog / form that isn't saved yet
  return Array.from(document.querySelectorAll(".fixed input, .fixed textarea, form input, form textarea"))
    .some((el) => !SKIP_TYPES.has(el.type) && el.value && el.value.trim());
}

const RELOADED_FOR = "sb-reloaded-for"; // the build already refreshed for at once (never in a loop)

export default function VersionWatcher({ atOnce = false, headers }) {
  const [reconnecting, setReconnecting] = useState(false);
  const [isolated, setIsolated] = useState(false);
  const ask = useRef(headers);
  const pending = useRef(false);
  const lastInput = useRef(Date.now());

  useEffect(() => {
    const onRe = (e) => setReconnecting(!!e.detail);
    window.addEventListener("stockbook-reconnecting", onRe);
    return () => window.removeEventListener("stockbook-reconnecting", onRe);
  }, []);

  useEffect(() => {
    const mine = myBuild();
    if (!mine) return undefined; // development server
    let told = false;
    let touched = false;
    const touch = () => { touched = true; lastInput.current = Date.now(); };
    ["keydown", "pointerdown", "touchstart", "input"].forEach((ev) => window.addEventListener(ev, touch, { passive: true }));

    const tryReload = () => {
      if (!pending.current) return;
      const quiet = document.hidden || (Date.now() - lastInput.current > 8000 && !busyTyping());
      if (quiet) { reloadToNewest(); return; }
      if (!told) {
        told = true;
        toast("Stockbook has a new version", {
          description: "It refreshes by itself when you finish typing.",
          duration: 10000,
          action: { label: "Refresh now", onClick: () => reloadToNewest() },
        });
      }
    };
    const check = async () => {
      try {
        const res = await fetch("/api/health", { cache: "no-store", headers: ask.current });
        if (!res.ok) return;
        const { build, isolated: iso } = await res.json();
        setIsolated(!!iso);
        if (build && build !== mine) {
          pending.current = true;
          if (atOnce && !touched && sessionStorage.getItem(RELOADED_FOR) !== build) {
            sessionStorage.setItem(RELOADED_FOR, build);
            reloadToNewest();
            return;
          }
        }
      } catch { /* offline or restarting: try later */ }
      tryReload();
    };
    const onVisible = () => { if (document.hidden) tryReload(); else check(); };
    const t1 = setInterval(check, 60 * 1000);
    const t2 = setInterval(tryReload, 3000);
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("stockbook-reconnecting", check);
    check();
    return () => {
      clearInterval(t1); clearInterval(t2);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("stockbook-reconnecting", check);
      ["keydown", "pointerdown", "touchstart", "input"].forEach((ev) => window.removeEventListener(ev, touch));
    };
  }, [atOnce]);

  const testCopy = isolated ? (
    <div className="fixed top-0 inset-x-0 z-[70] bg-[#B45309] text-white text-xs font-semibold text-center py-1" data-testid="test-copy-banner">
      TEST COPY · not the real shop · nothing here is sent anywhere
    </div>
  ) : null;
  if (!reconnecting) return testCopy;
  return (
    <>
    {testCopy}
    <div className="fixed bottom-20 md:bottom-4 left-1/2 -translate-x-1/2 z-[60] pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#1A2E2C] text-white text-xs shadow-lg" data-testid="reconnecting">
      <RefreshCw size={13} className="animate-spin" /> Reconnecting…
    </div>
    </>
  );
}

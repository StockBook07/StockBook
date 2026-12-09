import React, { useEffect, useState } from "react";
import { Monitor, X } from "lucide-react";

const isStandalone = () =>
  window.matchMedia?.("(display-mode: standalone)").matches || window.navigator.standalone === true;
export const isPhone = () => /android|iphone|ipad|ipod|mobile/i.test(window.navigator.userAgent);
const isMacSafari = () => /macintosh/i.test(navigator.userAgent) && /safari/i.test(navigator.userAgent) && !/chrome|chromium|edg|brave/i.test(navigator.userAgent);
const isFirefox = () => /firefox/i.test(navigator.userAgent);

/** True when the Master desktop app can be offered here: a computer, not already in the app. */
export function canOfferDesktop() {
  return !isStandalone() && !isPhone() && !/StockbookApp/.test(window.navigator.userAgent);
}

// "Install desktop app": puts Stockbook Master on the computer as its own app, with the purple
// crown icon and its own window. One click where the browser allows it; otherwise the steps.
export default function MasterInstallButton({ dark = false }) {
  const [ready, setReady] = useState(!!window.__stockbookInstall);
  const [help, setHelp] = useState(false);
  const [installed, setInstalled] = useState(false);

  useEffect(() => {
    const onReady = () => setReady(true);
    const onInstalled = () => { setInstalled(true); setReady(false); };
    window.addEventListener("stockbook-installable", onReady);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("stockbook-installable", onReady);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  if (!canOfferDesktop() || installed) return null;

  const install = async () => {
    const prompt = window.__stockbookInstall;
    if (!ready || !prompt) { setHelp(true); return; }
    prompt.prompt();
    const { outcome } = await prompt.userChoice;
    window.__stockbookInstall = null;
    setReady(false);
    if (outcome === "accepted") setInstalled(true);
  };

  const look = dark
    ? "bg-[#F5C451] text-[#2A2170] hover:bg-[#FFD36E] font-semibold"
    : "bg-[#3B2F8F] text-white hover:bg-[#2A2170]";

  return (
    <>
      <button type="button" onClick={install} data-testid={dark ? "master-install-top" : "master-install-desktop"}
        className={`pill-btn inline-flex items-center gap-2 px-4 py-2 text-sm ${look}`}>
        <Monitor size={16} /> <span>Install desktop app</span>
      </button>
      {help && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={() => setHelp(false)}>
          <div className="bg-white w-full max-w-md max-h-[90vh] overflow-y-auto rounded-3xl p-6 text-[#1E1A4D]" onClick={(e) => e.stopPropagation()} data-testid="master-install-help">
            <div className="flex items-center justify-between">
              <h3 className="font-semibold text-xl">Install the desktop app</h3>
              <button type="button" onClick={() => setHelp(false)} className="p-2 rounded-full hover:bg-[#EEEBFA]"><X size={18} /></button>
            </div>
            {isFirefox() ? (
              <p className="mt-3 text-sm">Firefox can't install apps. Open <b>{window.location.host}/master</b> in <b>Chrome</b>, <b>Edge</b> or <b>Brave</b> and press Install desktop app there.</p>
            ) : isMacSafari() ? (
              <ol className="mt-3 space-y-2 text-sm list-decimal pl-5">
                <li>In Safari's top menu, click <b>File</b>.</li>
                <li>Click <b>Add to Dock</b>, then <b>Add</b>.</li>
              </ol>
            ) : (
              <ol className="mt-3 space-y-2 text-sm list-decimal pl-5">
                <li>Look at the right end of the address bar (where the website address is) for a small <b>computer icon with an arrow</b>. Click it, then click <b>Install</b>.</li>
                <li>No icon? Open the browser menu (<b>⋮</b>, <b>≡</b> or <b>…</b> at the top right), go to <b>Save and share</b> or <b>Apps</b>, and click <b>Install page as app</b> (or <b>Install Stockbook Master</b>).</li>
                <li>Make sure you are on the <b>/master</b> page when you do this, so you get the Master app and not the shop app.</li>
              </ol>
            )}
            {!isFirefox() && !isMacSafari() && (
              <div className="mt-4 rounded-2xl bg-[#FFF7E0] border border-[#F5D98A] p-3 text-sm" data-testid="master-install-shop-first">
                <b>Shop app already on this computer?</b> (The address bar shows a small <b>open in app</b> box with an arrow.) The browser then won't install Master. Do this once:
                <ol className="mt-2 space-y-1 list-decimal pl-5">
                  <li>Remove the shop app: open it and click <b>Uninstall</b> at the top (don't tick "clear data").</li>
                  <li>Come back to this page, reload it, and press <b>Install desktop app</b>.</li>
                  <li>Then open <b>{window.location.host}</b> and install the shop app again. Both apps stay side by side.</li>
                </ol>
              </div>
            )}
            <p className="mt-4 text-sm text-[#5C5A7A]">Stockbook Master then opens from its purple crown icon, in its own window, like any other program. It always has the newest version: nothing to update by hand.</p>
          </div>
        </div>
      )}
    </>
  );
}

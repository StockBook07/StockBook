import React, { useEffect, useState } from "react";
import { Download, Share, X } from "lucide-react";

const isStandalone = () =>
  window.matchMedia?.("(display-mode: standalone)").matches || window.navigator.standalone === true;
const isIOS = () => /iphone|ipad|ipod/i.test(window.navigator.userAgent) && !window.MSStream;

// "Install app" button: puts Stockbook on the phone's home screen, opening full screen
// without the browser bar. Android/desktop Chrome: one tap. iPhone: shows the two steps.
export default function InstallAppButton() {
  const [canInstall, setCanInstall] = useState(!!window.__stockbookInstall);
  const [showIOSHelp, setShowIOSHelp] = useState(false);
  const [installed, setInstalled] = useState(isStandalone());

  useEffect(() => {
    const onReady = () => setCanInstall(true);
    const onInstalled = () => { setInstalled(true); setCanInstall(false); };
    window.addEventListener("stockbook-installable", onReady);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("stockbook-installable", onReady);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  if (installed || /StockbookApp/.test(window.navigator.userAgent)) return null;
  const ios = isIOS() && window.isSecureContext;
  if (!canInstall && !ios) return null;

  const install = async () => {
    if (ios) { setShowIOSHelp(true); return; }
    const prompt = window.__stockbookInstall;
    if (!prompt) return;
    prompt.prompt();
    const { outcome } = await prompt.userChoice;
    window.__stockbookInstall = null;
    setCanInstall(false);
    if (outcome === "accepted") setInstalled(true);
  };

  return (
    <>
      <button
        data-testid="install-app-btn"
        onClick={install}
        className="pill-btn inline-flex items-center gap-2 px-4 py-2 bg-[#4A5D4E] text-white text-sm hover:bg-[#3D4D40]"
      >
        <Download size={16} /> <span>Install app</span>
      </button>
      {showIOSHelp && (
        <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40" onClick={() => setShowIOSHelp(false)}>
          <div className="bg-white w-full max-w-md rounded-t-3xl p-6" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h3 className="font-serif text-2xl text-[#2C312E]">Install on iPhone</h3>
              <button onClick={() => setShowIOSHelp(false)} className="p-2 rounded-full hover:bg-[#F2EFEB]"><X size={18} /></button>
            </div>
            <ol className="mt-4 space-y-3 text-[#2C312E]">
              <li className="flex items-center gap-2">1. Tap the <Share size={18} className="inline text-[#2F6FED]" /> <b>Share</b> button in Safari</li>
              <li>2. Choose <b>Add to Home Screen</b>, then <b>Add</b></li>
            </ol>
            <p className="mt-4 text-sm text-[#6B726C]">Stockbook will then open from its icon, full screen, like any other app.</p>
          </div>
        </div>
      )}
    </>
  );
}

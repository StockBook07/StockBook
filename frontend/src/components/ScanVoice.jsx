import React, { useEffect, useRef, useState } from "react";
import { Mic, ScanBarcode, X } from "lucide-react";
import { toast } from "sonner";
import { canNativeScan, canBrowserScan, canScan, canVoice, listen, nativeScan } from "../lib/device";

// Camera scanner for browsers that support BarcodeDetector (Chrome on Android / computers)
function BrowserScanner({ onCode, onClose }) {
  const videoRef = useRef(null);
  const cb = useRef({ onCode, onClose });
  cb.current = { onCode, onClose };
  useEffect(() => {
    let stream, stop = false, timer;
    (async () => {
      try {
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
        if (stop) return;
        videoRef.current.srcObject = stream;
        await videoRef.current.play();
        const detector = new window.BarcodeDetector();
        const tick = async () => {
          if (stop) return;
          try {
            const found = await detector.detect(videoRef.current);
            if (found.length) { cb.current.onCode(found[0].rawValue); return; }
          } catch { /* keep trying */ }
          timer = setTimeout(tick, 250);
        };
        tick();
      } catch {
        toast.error("Couldn't open the camera. Allow camera access and try again.");
        cb.current.onClose();
      }
    })();
    return () => { stop = true; clearTimeout(timer); stream?.getTracks().forEach((t) => t.stop()); };
  }, []);
  return (
    <div className="fixed inset-0 z-50 bg-black/80 flex flex-col items-center justify-center p-4" data-testid="barcode-scanner">
      <video ref={videoRef} className="w-full max-w-md rounded-2xl bg-black" playsInline muted />
      <div className="text-white text-sm mt-3">Point the camera at the barcode on the pack</div>
      <button onClick={onClose} className="mt-4 pill-btn inline-flex items-center gap-2 px-5 py-2 bg-white text-[#1A2E2C]"><X size={16} /> Cancel</button>
    </div>
  );
}

/** Mic and barcode buttons next to a medicine box.
 *  onText(text): what was spoken.  onCode(code): a scanned barcode. */
export default function ScanVoice({ onText, onCode, size = 16, testid = "" }) {
  const [listening, setListening] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [lang, setLang] = useState(() => localStorage.getItem("voiceLang") || "en-IN");

  const speak = async () => {
    setListening(true);
    try {
      const text = (await listen(lang)).trim();
      if (text) onText(text);
      else toast("Didn't catch that — try again, a little slower");
    } catch (e) { toast.error(e.message); }
    finally { setListening(false); }
  };
  const toggleLang = (e) => {
    e.preventDefault();
    const next = lang === "en-IN" ? "hi-IN" : "en-IN";
    setLang(next); localStorage.setItem("voiceLang", next);
    toast(next === "hi-IN" ? "Voice: Hindi" : "Voice: English");
  };
  const scan = async () => {
    if (canNativeScan()) { const code = await nativeScan(); if (code) onCode(code); return; }
    if (canBrowserScan()) setScanning(true);
  };

  return (
    <>
      {onText && canVoice() && (
        <button type="button" data-testid={`voice-btn${testid}`} onClick={speak} onContextMenu={toggleLang}
          title={`Speak the medicine name (${lang === "hi-IN" ? "Hindi" : "English"}). Long-press / right-click to switch language.`}
          className={`p-2 rounded-full border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1] ${listening ? "text-[#B04A3A] animate-pulse" : "text-[#0F766E]"}`}>
          <Mic size={size} />
        </button>
      )}
      {onCode && canScan() && (
        <button type="button" data-testid={`scan-btn${testid}`} onClick={scan} title="Scan the barcode on the pack"
          className="p-2 rounded-full border border-[#D9E6E3] bg-white text-[#0F766E] hover:bg-[#EAF3F1]">
          <ScanBarcode size={size} />
        </button>
      )}
      {scanning && <BrowserScanner onCode={(c) => { setScanning(false); onCode(c); }} onClose={() => setScanning(false)} />}
    </>
  );
}

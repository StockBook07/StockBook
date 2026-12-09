import React, { useEffect, useRef, useState } from "react";
import { Mic, ScanBarcode, X } from "lucide-react";
import { toast } from "sonner";
import { parseSpoken, rememberSpokenQty } from "../lib/voiceParse";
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
 *  onText(name): the medicine name that was spoken ("Dolo 650 do patta" -> "Dolo 650"; the "2 strips"
 *  waits for the Quantity box, see takeSpokenQty).  onCode(code): a scanned barcode. */
export default function ScanVoice({ onText, onCode, size = 16, testid = "" }) {
  const [listening, setListening] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [lang, setLang] = useState(() => localStorage.getItem("voiceLang") || "en-IN");

  const speak = async (e) => {
    const row = e?.currentTarget?.parentElement;
    setListening(true);
    try {
      const text = (await listen(lang)).trim();
      if (text) {
        const { name, qty } = parseSpoken(text);
        rememberSpokenQty(qty);
        onText(name || text);
        // back to the medicine box, so the list shows and Enter goes on to the Quantity
        let box = row;
        while (box && !box.querySelector("input")) box = box.parentElement;
        setTimeout(() => box?.querySelector("input")?.focus(), 50);
        if (qty) toast(`Heard: ${name} · ${qty}`, { duration: 2500 });
      }
      else toast("Didn't catch that — try again, a little slower");
    } catch (e) { toast.error(e.message); }
    finally { setListening(false); }
  };
  const toggleLang = (e) => {
    e?.preventDefault();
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
          title={`Speak the name and how many, e.g. "Dolo 650 do patta" (${lang === "hi-IN" ? "Hindi" : "English"})`}
          className={`p-2 rounded-full border border-[#D9E6E3] bg-white hover:bg-[#EAF3F1] ${listening ? "text-[#B04A3A] animate-pulse" : "text-[#0F766E]"}`}>
          <Mic size={size} />
        </button>
      )}
      {onText && canVoice() && (
        <button type="button" data-testid={`voice-lang${testid}`} onClick={toggleLang}
          title={lang === "hi-IN" ? "Speaking in Hindi. Tap for English." : "Speaking in English. Tap for Hindi."}
          className="shrink-0 -ml-1 min-w-[1.75rem] h-7 px-1 rounded-full border border-[#D9E6E3] bg-white text-[0.6875rem] font-semibold text-[#0F766E] hover:bg-[#EAF3F1]">
          {lang === "hi-IN" ? "हि" : "EN"}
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

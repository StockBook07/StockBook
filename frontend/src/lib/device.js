// Phone features: barcode scan, speaking a medicine name, notifications.
// In the Stockbook Android app these use the phone's own scanner / voice typing /
// notifications; in a browser they use what the browser offers (Chrome mostly).

const android = () => (typeof window !== "undefined" ? window.StockbookAndroid : null);
const hasAndroid = (fn) => !!(android() && typeof android()[fn] === "function");

// ---- Barcode ----
export const canNativeScan = () => hasAndroid("scanBarcode");
export const canBrowserScan = () =>
  typeof window !== "undefined" && "BarcodeDetector" in window && !!navigator.mediaDevices?.getUserMedia;
export const canScan = () => canNativeScan() || canBrowserScan();

/** Android app: opens the phone's scanner. Resolves with the code, or null if cancelled. */
export function nativeScan() {
  return new Promise((resolve) => {
    window.__stockbookBarcode = (code) => { window.__stockbookBarcode = null; resolve(code || null); };
    try { android().scanBarcode(); } catch { resolve(null); }
  });
}

// ---- Voice ----
const SpeechRec = typeof window !== "undefined" ? (window.SpeechRecognition || window.webkitSpeechRecognition) : null;
export const canVoice = () => hasAndroid("voiceInput") || !!SpeechRec;

/** Listen once and resolve with what was said ("" if nothing). lang e.g. "en-IN" or "hi-IN". */
export function listen(lang = "en-IN") {
  if (hasAndroid("voiceInput")) {
    return new Promise((resolve) => {
      window.__stockbookVoice = (text) => { window.__stockbookVoice = null; resolve(text || ""); };
      try { android().voiceInput(lang); } catch { resolve(""); }
    });
  }
  return new Promise((resolve, reject) => {
    if (!SpeechRec) { reject(new Error("Voice typing is not available here")); return; }
    const rec = new SpeechRec();
    rec.lang = lang;
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    let done = false;
    rec.onresult = (e) => { done = true; resolve(e.results?.[0]?.[0]?.transcript || ""); };
    rec.onerror = (e) => { if (!done) { done = true; reject(new Error(e.error === "not-allowed" ? "Allow the microphone for this site" : "Didn't catch that")); } };
    rec.onend = () => { if (!done) resolve(""); };
    rec.start();
  });
}

// ---- Contacts: pick a contact's phone number ----
const browserContacts = () => typeof navigator !== "undefined" && "contacts" in navigator && typeof navigator.contacts?.select === "function";
export const canPickContact = () => hasAndroid("pickContact") || browserContacts();

/** Opens the phone's contact list. Resolves with { name, phone } or null if cancelled. */
export async function pickContact() {
  if (hasAndroid("pickContact")) {
    return new Promise((resolve) => {
      window.__stockbookContact = (json) => {
        window.__stockbookContact = null;
        try { resolve(json ? JSON.parse(json) : null); } catch { resolve(null); }
      };
      try { android().pickContact(); } catch { resolve(null); }
    });
  }
  if (browserContacts()) {
    const [c] = await navigator.contacts.select(["name", "tel"], { multiple: false });
    if (!c) return null;
    return { name: (c.name || [])[0] || "", phone: (c.tel || [])[0] || "" };
  }
  return null;
}

// ---- Notifications ----
export function notificationsSupported() {
  return hasAndroid("notify") || (typeof window !== "undefined" && "Notification" in window);
}

export async function askNotificationPermission() {
  if (hasAndroid("requestNotifications")) { android().requestNotifications(); return true; }
  if (!("Notification" in window)) return false;
  if (Notification.permission === "granted") return true;
  return (await Notification.requestPermission()) === "granted";
}

export function notify(title, body) {
  if (hasAndroid("notify")) { try { android().notify(title, body); } catch { /* ignore */ } return; }
  if ("Notification" in window && Notification.permission === "granted") {
    try { new Notification(title, { body, icon: "/icons/icon-192.png", tag: "stockbook" }); } catch { /* ignore */ }
  }
}

/** Tell the Android app which server/login to check in the background (admins only). */
export function setBackgroundAlerts(on) {
  if (hasAndroid("setBackgroundAlerts")) { try { android().setBackgroundAlerts(!!on); } catch { /* ignore */ } }
}

export function beep() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    const ctx = new Ctx();
    [0, 0.25].forEach((t) => {
      const o = ctx.createOscillator(); const g = ctx.createGain();
      o.frequency.value = 880; o.connect(g); g.connect(ctx.destination);
      g.gain.setValueAtTime(0.25, ctx.currentTime + t);
      g.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + t + 0.2);
      o.start(ctx.currentTime + t); o.stop(ctx.currentTime + t + 0.2);
    });
  } catch { /* no sound */ }
}

/** WhatsApp link with the text filled in (phone = digits with country code, or "" to pick a chat). */
export function whatsappUrl(phone, text) {
  const t = encodeURIComponent(text);
  return phone ? `https://wa.me/${phone}?text=${t}` : `https://wa.me/?text=${t}`;
}

// Set only on a computer where someone chose "Open in browser" because the WhatsApp app isn't there
const WA_KEY = "stockbook-whatsapp-browser";
// Chrome drops app links over 2,048 characters without a word
const APP_LINK_MAX = 2040;
const APP_WAIT_MS = 4000;

/** A laptop / computer browser. On phones the normal link already opens the WhatsApp app. */
export function isComputer() {
  if (typeof navigator === "undefined" || android()) return false;
  if (/Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)) return false;
  return !(/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1); // an iPad says it is a Mac
}

const prefersBrowser = () => { try { return localStorage.getItem(WA_KEY) === "1"; } catch { return false; } };
const setPrefersBrowser = (on) => {
  try { if (on) localStorage.setItem(WA_KEY, "1"); else localStorage.removeItem(WA_KEY); } catch { /* private mode */ }
};

/** The same chat and text as a wa.me link, for the WhatsApp app on a computer. */
export function whatsappAppUrl(url, withText = true) {
  const { pathname, searchParams } = new URL(url);
  const parts = [];
  const phone = pathname.slice(1);
  if (phone) parts.push(`phone=${phone}`);
  if (withText) parts.push(`text=${encodeURIComponent(searchParams.get("text") || "")}`);
  return `whatsapp://send${parts.length ? `?${parts.join("&")}` : ""}`;
}

const inBrowser = (url) => window.open(url, "_blank", "noopener");
const launchApp = (url) => {
  const a = document.createElement("a");
  a.href = url;
  document.body.appendChild(a); a.click(); a.remove();
};

/** True if this page lost the focus (the app, or the browser's "Open WhatsApp?" question, came up). */
const appCameUp = () => new Promise((resolve) => {
  const done = (up) => { clearTimeout(timer); window.removeEventListener("blur", onBlur); resolve(up); };
  const onBlur = () => done(true);
  const timer = setTimeout(() => done(!document.hasFocus()), APP_WAIT_MS);
  window.addEventListener("blur", onBlur);
});

/** On a computer: the WhatsApp app, at that contact's chat with the text filled in. */
async function openWhatsappApp(url) {
  const { toast } = await import("sonner");
  let link = whatsappAppUrl(url);
  if (link.length > APP_LINK_MAX) {
    // Too long for an app link: copy the text and open the chat, so nothing is lost or cut
    try { await navigator.clipboard.writeText(new URL(url).searchParams.get("text")); } catch { inBrowser(url); return; }
    link = whatsappAppUrl(url, false);
    toast.info("This list is long, so it is copied. In WhatsApp, open the chat and press Ctrl+V to paste it.", { duration: 12000 });
  }
  const cameUp = appCameUp();
  launchApp(link);
  if (await cameUp) return;
  // A page can't tell if the app is installed, so offer the browser when nothing seems to happen
  toast("WhatsApp app didn't open?", {
    duration: 12000,
    action: { label: "Open in browser", onClick: () => { setPrefersBrowser(true); inBrowser(url); } },
  });
}

export async function openExternal(url) {
  if (android()) { window.location.href = url; return; } // the app opens WhatsApp itself
  if (!url.startsWith("https://wa.me/") || !isComputer()) { inBrowser(url); return; }
  if (!prefersBrowser()) { await openWhatsappApp(url); return; }
  inBrowser(url);
  const { toast } = await import("sonner");
  toast("WhatsApp opened in the browser", {
    duration: 6000,
    action: { label: "Use the app", onClick: () => { setPrefersBrowser(false); openWhatsappApp(url); } },
  });
}

// ---- Saving a file (PDF / Word / backup) ----
const toBase64 = (blob) => new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(String(r.result).split(",")[1]);
  r.onerror = reject;
  r.readAsDataURL(blob);
});

/** Android app: saved straight into the phone's Download/Stockbook folder (with an Open button).
 *  Browser / laptop: a normal download. */
export async function saveDownload(blob, name, mime) {
  const { toast } = await import("sonner");
  const file = blob.type === mime ? blob : new Blob([blob], { type: mime });
  if (hasAndroid("downloadFile") || hasAndroid("saveFile")) {
    const b64 = await toBase64(file);
    const open = () => android().saveFile(b64, name, mime);
    if (hasAndroid("downloadFile")) {
      const where = android().downloadFile(b64, name, mime);
      if (where === "permission") { toast.info("Allow Stockbook to save files, then tap again"); return; }
      if (where) { toast.success(`Saved to ${where}`, { action: { label: "Open", onClick: open }, duration: 6000 }); return; }
    } else {
      toast.info("Install the new Android app (Settings → Android app) to save files straight to Downloads", { duration: 6000 });
    }
    open();
    return;
  }
  const url = URL.createObjectURL(file);
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

/** Print a PDF. Android app: the phone's print screen (new app needed, else the PDF is saved to open and print).
 *  Browser / laptop: the print box opens straight away. */
export async function printPdf(blob, name) {
  const { toast } = await import("sonner");
  const file = blob.type === "application/pdf" ? blob : new Blob([blob], { type: "application/pdf" });
  if (android()) {
    if (hasAndroid("printPdf")) { android().printPdf(await toBase64(file), name); return; }
    toast.info("Update the Android app (Settings → Android app) to print straight away. For now: open the PDF and print from there.", { duration: 7000 });
    await saveDownload(file, name, "application/pdf");
    return;
  }
  const url = URL.createObjectURL(file);
  const frame = document.createElement("iframe");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;visibility:hidden";
  frame.src = url;
  frame.onload = () => {
    try {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } catch {
      window.open(url, "_blank", "noopener"); // this browser can't print from here: open the PDF to print it
    }
    setTimeout(() => { frame.remove(); URL.revokeObjectURL(url); }, 60000);
  };
  document.body.appendChild(frame);
}

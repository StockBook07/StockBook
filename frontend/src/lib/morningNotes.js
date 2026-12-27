// The morning quote notification was removed. The Android app still holds up to 45 days of notes that an
// older Stockbook gave it, so tell it once to forget them.
const DONE_KEY = "stockbook-morning-cleared";
const OLD_KEYS = ["stockbook-morning", "stockbook-morning-sent", "stockbook-shloka-open-v2", "stockbook-shloka-lang", "stockbook-festival-hidden"];

export function clearMorningNotes() {
  try {
    if (localStorage.getItem(DONE_KEY)) return;
    window.StockbookAndroid?.setMorningNotes?.("[]", 8, 0);
    OLD_KEYS.forEach((k) => localStorage.removeItem(k));
    localStorage.setItem(DONE_KEY, "1");
  } catch { /* old app or private mode */ }
}

import { useSyncExternalStore } from "react";

// Is this phone offline, and how much waits on it: worked out in one place (OfflineSync), also shown by the
// small sign in the top bar.
let now = { offline: false, waiting: 0 };
const watching = new Set();

export function setOfflineNow(offline, waiting) {
  if (now.offline === offline && now.waiting === waiting) return;
  now = { offline, waiting };
  watching.forEach((tell) => tell());
}
const watch = (tell) => { watching.add(tell); return () => watching.delete(tell); };
export const useOfflineNow = () => useSyncExternalStore(watch, () => now);

export const OPEN_WAITING = "stockbook-open-waiting";
/** Open the list of what waits on this phone. */
export const openWaiting = () => window.dispatchEvent(new Event(OPEN_WAITING));

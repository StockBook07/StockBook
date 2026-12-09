import { useEffect, useRef } from "react";
import { api } from "./api";
import { instantScreen } from "./savedCopy";

/**
 * Keeps screens up to date without reloading. One request stays open with the server ("tell me when
 * anything is saved"); the server answers the moment something changes on any phone or computer, and
 * every open screen fetches its lists again — usually well within a second. Checks right away when the
 * app comes back on screen. Other parts of the app can listen for the "stockbook-changed" event.
 */
const subscribers = new Set();
let stamp = null; // the server's latest change number
let running = false;
let oldServer = false; // a server without /changes/wait: ask every 1.5 seconds instead

function announce(next) {
  if (stamp !== null && next !== stamp) {
    stamp = next;
    window.dispatchEvent(new Event("stockbook-changed"));
    subscribers.forEach((s) => s.check());
  } else {
    stamp = next;
    subscribers.forEach((s) => { if (s.seen === null) s.seen = next; });
  }
}

const pause = (ms) => new Promise((r) => setTimeout(r, ms));

async function watch() {
  if (running) return;
  running = true;
  try {
    while (subscribers.size && !document.hidden) {
      try {
        if (oldServer || stamp === null) {
          const { data } = await api.get("/changes", { noRetry: true });
          announce(data.stamp);
          if (oldServer) await pause(1500);
        } else {
          const { data } = await api.get("/changes/wait", { params: { since: stamp }, timeout: 40000, noRetry: true });
          announce(data.stamp);
        }
      } catch (err) {
        if (err?.response?.status === 404) oldServer = true;
        await pause(1500); // offline for a moment: try again shortly
      }
    }
  } finally {
    running = false;
  }
}

const wake = () => {
  if (document.hidden || !subscribers.size) return;
  api.get("/changes").then(({ data }) => announce(data.stamp)).catch(() => {}); // catch up at once
  watch();
};
document.addEventListener("visibilitychange", wake);
window.addEventListener("focus", wake);
window.addEventListener("online", wake);
// A screen opened from the copy saved on the phone (offline / slow internet): the moment the
// internet answers again, every open screen fetches its lists fresh.
const refetchAll = () => { subscribers.forEach((s) => { s.seen = "saved-copy"; s.check(); }); };
window.addEventListener("stockbook-saved-copy", (e) => {
  if (e.detail) return;
  refetchAll();
  wake();
});
// A screen opened at once from the saved copy and the fresh copy turned out different: show it
window.addEventListener("stockbook-fresh-data", refetchAll);

/**
 * refresh(): fetch the screen's lists again. paused() (optional): return true while the user is in the
 * middle of something (e.g. dragging); the refresh then happens as soon as they are done.
 */
export function useLiveRefresh(refresh, { paused } = {}) {
  const fn = useRef(refresh);
  const hold = useRef(paused);
  fn.current = refresh;
  hold.current = paused;
  useEffect(() => {
    const sub = {
      seen: stamp,
      check() {
        if (stamp === null || sub.seen === stamp) return;
        if (hold.current && hold.current()) return; // busy: the timer below tries again
        sub.seen = stamp;
        fn.current();
      },
    };
    subscribers.add(sub);
    instantScreen(true);
    watch();
    const t = setInterval(() => sub.check(), 1000); // catches up after a pause (e.g. a drag ended)
    return () => { subscribers.delete(sub); instantScreen(false); clearInterval(t); };
  }, []);
}

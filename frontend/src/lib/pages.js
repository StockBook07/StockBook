// The shop app's own pages (the first part of each address in App.js). The same list is in
// public/service-worker.js: any other address is left to the server.
export const PAGES = /^\/(|login|features|privacy|s|credit|help|desk|employee|returns|admin|customers|h1)(\/|$)/;

const TRIED = "sb-wrong-page";

/** This page came up at an address that isn't its own (an older version's saved page answered):
 *  drop the saved pages and ask the server, once. True = reloading, don't start the app. */
export function reopenWrongPage(isMine) {
  if (isMine.test(window.location.pathname)) { sessionStorage.removeItem(TRIED); return false; }
  if (sessionStorage.getItem(TRIED)) { sessionStorage.removeItem(TRIED); return false; }
  sessionStorage.setItem(TRIED, "1");
  const clear = "caches" in window
    ? caches.keys().then((all) => Promise.all(all.filter((k) => /^stockbook-v\d+$/.test(k)).map((k) => caches.delete(k))))
    : Promise.resolve();
  clear.catch(() => {}).then(() => window.location.reload());
  return true;
}

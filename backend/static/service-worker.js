/* Stockbook service worker: lets the app be installed on phones and opens instantly.
   - App pages: open from the saved copy at once, and save the newest page in the background.
   - Built JS/CSS/fonts (file names change on every update): served from the saved copy.
   - /api (your data): not handled here. The app keeps its own offline copy (src/lib/savedCopy.js). */
const CACHE = "stockbook-v4"; // bump to drop everything saved by older versions

// The app's own pages (the first part of each address in src/App.js). Only these open from the saved page;
// any other address always comes from the server.
const PAGES = /^\/(|login|features|privacy|s|credit|help|desk|employee|returns|admin|customers|h1)(\/|$)/;

self.addEventListener("install", (event) => {
  // Opening a page asks only this file, never the internet as well. When the app has just been started, newer browsers
  // (and the Android app's) also ask the internet themselves meanwhile; offline that failed, and the Android app
  // showed "Can't reach Stockbook" although the saved page was there.
  if (event.addRoutes) {
    try {
      event.waitUntil(event.addRoutes({ condition: { requestMode: "navigate" }, source: "fetch-event" }).catch(() => {}));
    } catch { /* this browser knows the rules but not this one: it works as before */ }
  }
  event.waitUntil(caches.open(CACHE).then((c) => c.addAll(["/", "/manifest.json", "/icons/sb-icon-192.png"])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      // keep the app's saved lists (stockbook-api-…: offline copies of your data, kept by the app itself)
      .then((keys) => Promise.all(keys.filter((k) => k !== CACHE && !k.startsWith("stockbook-api")).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/")) return;

  if (req.mode === "navigate") {
    if (!PAGES.test(url.pathname)) return;
    // Open instantly from the saved page and refresh the saved copy in the background.
    // A new version is noticed by the app itself (it asks /api/health) and it reloads.
    // The refresh is a request of its own (not fetch(req)): when the app has just been started, newer browsers
    // cancel the page's own request as soon as the saved page is shown, and the phone stays on the old version.
    const fresh = fetch(url.href, { cache: "no-store" }).then(async (res) => {
      if (res.ok) await (await caches.open(CACHE)).put("/", res.clone());
      return res;
    });
    event.waitUntil(fresh.catch(() => {}));
    event.respondWith(caches.match("/").then((hit) => hit || fresh));
    return;
  }

  if (url.pathname.startsWith("/static/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.match(req).then((hit) => hit || fetch(req).then((res) => {
        if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
        return res;
      }))
    );
  }
});

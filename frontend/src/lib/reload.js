/** Reload into the newest version: save the newest page for the service worker first
 *  (it opens the app from the saved copy), then reload. */
export async function reloadToNewest() {
  try {
    const res = await fetch("/", { cache: "no-store" });
    if (res.ok && "caches" in window) {
      // whatever the service worker calls its saved copy now (see CACHE in public/service-worker.js)
      const names = (await caches.keys()).filter((k) => /^stockbook-v\d+$/.test(k));
      await Promise.all(names.map(async (k) => (await caches.open(k)).put("/", res.clone())));
    }
  } catch { /* offline: plain reload */ }
  window.location.reload();
}

/** Reload into the newest version: save the newest page for the service worker first
 *  (it opens the app from the saved copy), then reload. */
export async function reloadToNewest() {
  try {
    const res = await fetch("/", { cache: "no-store" });
    if (res.ok && "caches" in window) {
      const c = await caches.open("stockbook-v1");
      await c.put("/", res);
    }
  } catch { /* offline: plain reload */ }
  window.location.reload();
}

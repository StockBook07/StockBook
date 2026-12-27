/* Refreshing into a new version must open the new page, not the older one the service worker saved. */
import fs from "fs";
import path from "path";
import { reloadToNewest } from "./reload";

test("the newest page is saved where the service worker looks for it", async () => {
  const sw = fs.readFileSync(path.join(__dirname, "../../public/service-worker.js"), "utf8");
  const name = sw.match(/const CACHE = "([^"]+)"/)[1];
  const saved = { [name]: "old page", "stockbook-api-v1": "lists" };
  global.fetch = jest.fn(async () => ({ ok: true, clone: () => "new page" }));
  window.caches = {
    keys: async () => Object.keys(saved),
    open: async (k) => ({ put: async (_, page) => { saved[k] = page; } }),
  };
  jest.spyOn(console, "error").mockImplementation(() => {}); // the test page can't really reload
  await reloadToNewest();
  expect(saved).toEqual({ [name]: "new page", "stockbook-api-v1": "lists" });
});

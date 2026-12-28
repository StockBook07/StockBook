/* The saved page is replaced by the newest one on every open, even when the browser cancels the page's own request
   (newer Chrome / Android WebView do that right after the app is started and the saved page is shown). */
import fs from "fs";
import path from "path";

const code = fs.readFileSync(path.join(__dirname, "../../public/service-worker.js"), "utf8");
const CACHE = code.match(/const CACHE = "([^"]+)"/)[1];

function open(saved, answer) {
  const on = {};
  const waits = [];
  const self = { addEventListener: (name, fn) => { on[name] = fn; }, location: { origin: "https://shop.test" } };
  const caches = {
    match: async (key) => saved[key],
    open: async (name) => ({ put: async (key, res) => { expect(name).toBe(CACHE); saved[key] = res.page; } }),
  };
  const req = { method: "GET", mode: "navigate", url: "https://shop.test/admin" };
  const fetch = async (what) => { if (what === req) throw new TypeError("cancelled"); return answer(what); };
  new Function("self", "caches", "fetch", code)(self, caches, fetch); // eslint-disable-line no-new-func
  let shown;
  on.fetch({ request: req, respondWith: (p) => { shown = p; }, waitUntil: (p) => waits.push(p) });
  return { shown, done: Promise.all(waits) };
}
function install(event) {
  const on = {};
  const waits = [];
  const self = { addEventListener: (name, fn) => { on[name] = fn; }, skipWaiting: async () => {} };
  const caches = { open: async () => ({ addAll: async () => {} }) };
  new Function("self", "caches", code)(self, caches); // eslint-disable-line no-new-func
  on.install({ waitUntil: (p) => waits.push(p), ...event });
  return Promise.all(waits);
}
const page = (name) => ({ ok: true, page: name, clone: () => ({ page: name }) });

test("the saved page opens at once and the newest is saved for next time", async () => {
  const saved = { "/": "old" };
  const { shown, done } = open(saved, async () => page("new"));
  expect(await shown).toBe("old");
  await done;
  expect(saved["/"]).toBe("new");
});

test("offline: the saved page opens and stays", async () => {
  const saved = { "/": "old" };
  const { shown, done } = open(saved, async () => { throw new TypeError("offline"); });
  expect(await shown).toBe("old");
  await done;
  expect(saved["/"]).toBe("old");
});

test("nothing saved yet: the page comes from the server", async () => {
  const saved = {};
  const { shown, done } = open(saved, async () => page("new"));
  expect((await shown).page).toBe("new");
  await done;
  expect(saved["/"]).toBe("new");
});

test("opening a page never asks the internet beside the saved page (the Android app showed that as \"Can't reach Stockbook\")", async () => {
  const rules = [];
  await install({ addRoutes: async (r) => { rules.push(r); } });
  expect(rules).toEqual([{ condition: { requestMode: "navigate" }, source: "fetch-event" }]);
});

test("a browser without that rule, or refusing it, still installs", async () => {
  await install({});
  await install({ addRoutes: async () => { throw new TypeError("unknown source"); } });
  await install({ addRoutes: () => { throw new TypeError("unknown source"); } });
});

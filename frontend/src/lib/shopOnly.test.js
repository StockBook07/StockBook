/* The shop app must not contain anything of the server owner's own app (src/master.jsx), and the
 * service worker must know every page of the shop app (others are left to the server). */
const fs = require("fs");
const path = require("path");

const SRC = path.resolve(__dirname, "..");
const find = (from, name) => {
  const base = name.startsWith("@/") ? path.join(SRC, name.slice(2)) : name.startsWith(".") ? path.resolve(path.dirname(from), name) : null;
  if (!base) return null;
  return ["", ".js", ".jsx", "/index.js"].map((e) => base + e).find((f) => fs.existsSync(f) && fs.statSync(f).isFile()) || null;
};

function filesOf(entry) {
  const seen = new Set();
  const todo = [path.join(SRC, entry)];
  while (todo.length) {
    const f = todo.pop();
    if (seen.has(f) || !/\.jsx?$/.test(f)) continue;
    seen.add(f);
    const text = fs.readFileSync(f, "utf8");
    for (const m of text.matchAll(/(?:from\s+|import\s*\(?\s*)["']([^"']+)["']/g)) {
      const next = find(f, m[1]);
      if (next) todo.push(next);
    }
  }
  return [...seen];
}

test("no file of the shop app mentions the owner's app", () => {
  const all = filesOf("index.js");
  expect(all.length).toBeGreaterThan(60);
  expect(all.filter((f) => /master/i.test(path.basename(f)) || /master/i.test(fs.readFileSync(f, "utf8"))).map((f) => path.relative(SRC, f))).toEqual([]);
});

test("the owner's app is its own entry", () => {
  expect(filesOf("master.jsx").map((f) => path.basename(f))).toEqual(expect.arrayContaining(["Master.jsx", "master.js", "OwnerShops.jsx", "UpdateCard.jsx"]));
});

test("the service worker knows every page of the shop app, and only those", () => {
  const sw = fs.readFileSync(path.join(SRC, "../public/service-worker.js"), "utf8");
  expect(sw).not.toMatch(/master/i);
  const [, body] = sw.match(/const PAGES = \/(.+)\/;/);
  const pages = new RegExp(body);
  expect(require("./pages").PAGES.source).toBe(pages.source); // the app and the service worker agree
  const routes = [...fs.readFileSync(path.join(SRC, "App.js"), "utf8").matchAll(/<Route path="(\/[^"]*)"/g)].map((m) => m[1]);
  expect(routes.length).toBeGreaterThan(15);
  expect(routes.filter((r) => !pages.test(r))).toEqual([]);
  expect(pages.test("/master")).toBe(false);
  expect(pages.test("/something-else")).toBe(false);
});

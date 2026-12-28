/* The colour of the window's title bar (phone: the bar at the top). Each app has its own page:
 * the shop app's bar is teal, the owner's app keeps the colour of its header, light or dark. */
import fs from "fs";
import path from "path";
import { applyTheme } from "./theme";

const read = (file) => fs.readFileSync(path.resolve(__dirname, "../..", file), "utf8");
const bar = () => document.querySelector('meta[name="theme-color"]').getAttribute("content");
const open = (page) => { document.head.innerHTML = read(page).match(/<meta name="theme-color"[^>]*>/)[0]; };

test("shop app: teal in light, near black in dark", () => {
  open("public/index.html");
  applyTheme("dark");
  expect(bar()).toBe("#121513");
  applyTheme("light");
  expect(bar()).toBe("#0F766E");
});

test("owner's app: the bar has the header's colour in light and dark", () => {
  const header = read("src/pages/Master.jsx").match(/<header className="bg-\[(#\w{6})\]/)[1];
  open("master-public/index.html");
  expect(bar()).toBe(header);
  applyTheme("dark");
  expect(bar()).toBe(header);
  applyTheme("light");
  expect(bar()).toBe(header);
  expect(JSON.parse(read("master-public/manifest.json")).theme_color).toBe(header);
});

import { whatsappUrl, whatsappAppUrl, openExternal, setWhatsappApp, isComputer } from "./device";

const CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0.0.0 Safari/537.36";
const PHONE = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36";
const LIST = "*Garg & Sons*\n1. Dolo 650 + Pan-D #2\n2. पैरासिटामोल 50%";
let opened, launched, copied;
const agent = (ua) => Object.defineProperty(window.navigator, "userAgent", { value: ua, configurable: true });

beforeEach(() => {
  localStorage.clear(); agent(CHROME);
  opened = []; launched = []; copied = [];
  window.open = (url) => { opened.push(url); };
  jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() { launched.push(this.href); });
  Object.defineProperty(navigator, "clipboard", { value: { writeText: async (t) => { copied.push(t); } }, configurable: true });
});
afterEach(() => { jest.restoreAllMocks(); delete window.StockbookAndroid; });

test("the app link keeps the number and the exact text", () => {
  const u = new URL(whatsappAppUrl(whatsappUrl("919876543210", LIST)));
  expect(u.protocol).toBe("whatsapp:");
  expect(u.searchParams.get("phone")).toBe("919876543210");
  expect(u.searchParams.get("text")).toBe(LIST);
  expect(whatsappAppUrl(whatsappUrl("", "Hi"))).toBe("whatsapp://send?text=Hi");
});
test("off at first: opens in the browser as before", async () => {
  await openExternal(whatsappUrl("919876543210", LIST));
  expect(opened).toEqual([whatsappUrl("919876543210", LIST)]);
  expect(launched).toEqual([]);
});
test("on: opens the app and no browser tab", async () => {
  setWhatsappApp(true);
  await openExternal(whatsappUrl("919876543210", LIST));
  expect(opened).toEqual([]);
  expect(launched).toEqual([whatsappAppUrl(whatsappUrl("919876543210", LIST))]);
});
test("on, but not a WhatsApp link: browser", async () => {
  setWhatsappApp(true);
  await openExternal("https://example.com/");
  expect(opened).toEqual(["https://example.com/"]);
});
test("a list too long for an app link is copied whole and the chat opens", async () => {
  setWhatsappApp(true);
  const long = LIST.repeat(60);
  await openExternal(whatsappUrl("919876543210", long));
  expect(copied).toEqual([long]);
  expect(launched).toEqual(["whatsapp://send?phone=919876543210"]);
  expect(opened).toEqual([]);
});
test("a long list that can't be copied goes to the browser", async () => {
  setWhatsappApp(true);
  navigator.clipboard.writeText = async () => { throw new Error("no"); };
  const url = whatsappUrl("919876543210", LIST.repeat(60));
  await openExternal(url);
  expect(opened).toEqual([url]);
  expect(launched).toEqual([]);
});
test("phones keep the normal link even if the switch was on", async () => {
  setWhatsappApp(true); agent(PHONE);
  expect(isComputer()).toBe(false);
  await openExternal(whatsappUrl("91", "Hi"));
  expect(opened.length).toBe(1);
  expect(launched).toEqual([]);
});

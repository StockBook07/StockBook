import { toast } from "sonner";
import { whatsappUrl, whatsappAppUrl, openExternal, isComputer } from "./device";

jest.mock("sonner", () => { const toast = jest.fn(); toast.info = jest.fn(); return { toast }; });

const CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/143.0.0.0 Safari/537.36";
const PHONE = "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/143.0.0.0 Mobile Safari/537.36";
const LIST = "*Garg & Sons*\n1. Dolo 650 + Pan-D #2\n2. पैरासिटामोल 50%";
let opened, launched, copied, installed;
const agent = (ua) => Object.defineProperty(window.navigator, "userAgent", { value: ua, configurable: true });

beforeEach(() => {
  localStorage.clear(); agent(CHROME); toast.mockClear(); toast.info.mockClear();
  opened = []; launched = []; copied = []; installed = true;
  window.open = (url) => { opened.push(url); };
  jest.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function click() { launched.push(this.href); if (installed) window.dispatchEvent(new Event("blur")); });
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
test("a computer opens the app at that chat, with no browser tab and no question", async () => {
  const url = whatsappUrl("919876543210", LIST);
  await openExternal(url);
  expect(launched).toEqual([whatsappAppUrl(url)]);
  expect(opened).toEqual([]);
  expect(toast).not.toHaveBeenCalled();
});
test("no app on this computer: offers the browser, remembers it, and can go back", async () => {
  jest.useFakeTimers();
  jest.spyOn(document, "hasFocus").mockReturnValue(true);
  installed = false;
  const url = whatsappUrl("919876543210", LIST);
  const p = openExternal(url);
  for (let i = 0; i < 10; i++) await Promise.resolve();
  await jest.advanceTimersByTimeAsync?.(5000) ?? jest.advanceTimersByTime(5000);
  await p;
  jest.useRealTimers();
  expect(opened).toEqual([]); // nothing opens by itself
  toast.mock.calls[0][1].action.onClick();
  expect(opened).toEqual([url]);

  installed = true; launched = [];
  await openExternal(url);
  expect(opened).toEqual([url, url]);
  expect(launched).toEqual([]);
  toast.mock.calls[1][1].action.onClick();
  await new Promise((r) => setTimeout(r, 20));
  expect(launched).toEqual([whatsappAppUrl(url)]);
  await openExternal(url);
  expect(launched.length).toBe(2);
  expect(opened.length).toBe(2);
});
test("not a WhatsApp link: browser", async () => {
  await openExternal("https://example.com/");
  expect(opened).toEqual(["https://example.com/"]);
});
test("a list too long for an app link is copied whole and the chat opens", async () => {
  const long = LIST.repeat(60);
  await openExternal(whatsappUrl("919876543210", long));
  expect(copied).toEqual([long]);
  expect(launched).toEqual(["whatsapp://send?phone=919876543210"]);
  expect(opened).toEqual([]);
});
test("a long list that can't be copied goes to the browser", async () => {
  navigator.clipboard.writeText = async () => { throw new Error("no"); };
  const url = whatsappUrl("919876543210", LIST.repeat(60));
  await openExternal(url);
  expect(opened).toEqual([url]);
  expect(launched).toEqual([]);
});
test("phones keep the normal link", async () => {
  agent(PHONE);
  expect(isComputer()).toBe(false);
  await openExternal(whatsappUrl("91", "Hi"));
  expect(opened.length).toBe(1);
  expect(launched).toEqual([]);
});

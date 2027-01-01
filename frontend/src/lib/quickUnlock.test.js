import { canQuickUnlock, quickLogin, quickUnlockOn, turnOnQuickUnlock } from "./quickUnlock";

const api = (answers) => ({ post: jest.fn((url) => (answers[url] instanceof Error ? Promise.reject(answers[url]) : Promise.resolve({ data: answers[url] }))) });
const phone = (answer) => {
  const say = (name) => window[name](JSON.stringify(answer));
  window.StockbookAndroid = { canQuickUnlock: () => true, quickUnlockForget: jest.fn(), quickUnlockNew: jest.fn(say), quickUnlockSign: jest.fn(say) };
};
const START = "/master/phone/login/start";
afterEach(() => { delete window.StockbookAndroid; localStorage.clear(); });

test("nothing of it on a computer or in an older app", () => {
  localStorage.setItem("master_phone_id", "p1");
  expect(canQuickUnlock()).toBe(false);
  window.StockbookAndroid = {};
  expect(quickUnlockOn()).toBe(false);
});

test("turned on once, then logs in with what the phone signed", async () => {
  phone({ signature: "s", public_key: "k" });
  const a = api({ "/master/phone/start": { challenge: "c1" }, "/master/phone/finish": { phone_id: "p1" }, [START]: { challenge: "c2" }, "/master/phone/login": { token: "t" } });
  await turnOnQuickUnlock(a, { ticket: "x" });
  expect(a.post).toHaveBeenLastCalledWith("/master/phone/finish", { challenge: "c1", signature: "s", public_key: "k" });
  expect(quickUnlockOn()).toBe(true);
  expect(await quickLogin(a)).toEqual({ token: "t" });
  expect(a.post).toHaveBeenLastCalledWith("/master/phone/login", { challenge: "c2", signature: "s" });
});

test.each([
  ["cancelled: still on", { error: "cancel" }, true],
  ["a new fingerprint on the phone: full login again", { error: "gone" }, false],
])("%s", async (_, answer, on) => {
  phone(answer);
  localStorage.setItem("master_phone_id", "p1");
  await expect(quickLogin(api({ [START]: { challenge: "c" } }))).rejects.toThrow();
  expect(quickUnlockOn()).toBe(on);
});

test.each([[403, false], [500, true], [undefined, true]])("server says %s: still on = %s", async (status, on) => {
  phone({ signature: "s" });
  localStorage.setItem("master_phone_id", "p1");
  const e = Object.assign(new Error("x"), status ? { response: { status } } : {});
  await expect(quickLogin(api({ [START]: e }))).rejects.toBeTruthy();
  expect(quickUnlockOn()).toBe(on);
});

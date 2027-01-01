/* Pending challans: photos are kept on the phone, read one after another, and nothing is lost on the way.
 * Uses a real IndexedDB (fake-indexeddb); only the reader itself is a stand-in. */
import { IDBFactory, IDBKeyRange } from "fake-indexeddb";

let mockRead, mockStopped, mockSaid;
jest.mock("./readPhoto", () => ({ readChallanPhoto: (...a) => mockRead(...a), stopReading: () => mockStopped?.() }));
jest.mock("../device", () => ({ notify: (...a) => mockSaid.push(a) }));

const OWNER = { id: "u1", role: "admin", shop: { id: 1 } }, OTHER = { id: "u2", role: "admin", shop: { id: 1 } };
const file = (name) => new File([name], `${name}.jpg`, { type: "image/jpeg" });
const good = (n = 2, doubts = 0) => ({ supplier: "GUPTA PHARMA", items: Array.from({ length: n }, (_, i) => ({ name: `M${i}`, check: i < doubts ? ["mrp"] : [] })), photo: "data:big", thumb: "data:small" });
const until = async (f) => { for (let i = 0; i < 300; i++) { const v = await f(); if (v) return v; await new Promise((r) => setTimeout(r, 5)); } throw new Error("waited too long"); };

let p, store, notes;
const start = () => jest.isolateModules(() => { p = require("./pending"); store = require("./store").challanStore; });
const all = () => store.list();
const states = async () => (await all()).sort((a, b) => a.at - b.at).map((c) => c.status);
beforeEach(() => {
  localStorage.clear(); mockSaid = []; mockStopped = null; mockRead = async () => good();
  global.structuredClone = global.structuredClone || ((v) => require("v8").deserialize(require("v8").serialize(v)));
  global.indexedDB = new IDBFactory(); global.IDBKeyRange = IDBKeyRange;
  notes = []; window.StockbookAndroid = { setMorningNotes: (j, h, m) => notes.push([JSON.parse(j), h, m]) };
  start();
});
afterEach(() => { p.startChallans(null); delete window.StockbookAndroid; });

test("several photos are read in turn; one notification at the end, and the photo is let go after reading", async () => {
  let reading = 0, most = 0;
  mockRead = async () => { most = Math.max(most, ++reading); await new Promise((r) => setTimeout(r, 3)); reading--; return good(3, 1); };
  p.startChallans(OWNER);
  expect(await p.addChallans([file("a"), file("b"), file("c")])).toBe(3);
  await until(() => mockSaid.length);
  expect(await states()).toEqual(["ready", "ready", "ready"]);
  expect(most).toBe(1);
  expect(mockSaid).toEqual([["3 challans are ready to check", "9 medicines read, 3 need a closer look. Nothing is saved yet."]]);
  const [c] = await all();
  expect(c).toMatchObject({ supplier: "GUPTA PHARMA", count: 3, doubts: 1, thumb: "data:small" });
  expect(await store.photo(c.id)).toBeNull();
  expect((await p.openChallan(c.id)).out.items).toHaveLength(3);
});

test("the app was closed while reading: it goes on at the next start", async () => {
  mockRead = () => new Promise(() => {});
  p.startChallans(OWNER);
  await p.addChallans([file("a"), file("b")]);
  await until(async () => (await all()).some((c) => c.tries === 1));
  mockRead = async () => good();
  start(); p.startChallans(OWNER);
  await until(() => mockSaid.length);
  expect(await states()).toEqual(["ready", "ready"]);
});

test("a photo that closes the app each time is given up, the others are still read", async () => {
  p.startChallans(null);
  await store.add({ id: "bad", owner: "1:u1", at: 1, status: "waiting", tries: 3 }, file("bad"));
  await store.add({ id: "ok", owner: "1:u1", at: 2, status: "waiting", tries: 0 }, file("ok"));
  p.startChallans(OWNER);
  await until(() => mockSaid.length);
  expect(await states()).toEqual(["failed", "ready"]);
});

test("no internet for the reader the first time: waits, and goes on when it is back", async () => {
  mockRead = async () => { throw new Error("download"); };
  p.startChallans(OWNER);
  await p.addChallans([file("a")]);
  await until(async () => (await all())[0].tries === 0);
  expect(await states()).toEqual(["waiting"]);
  mockRead = async () => good();
  await until(async () => { window.dispatchEvent(new Event("online")); return mockSaid.length; });
  expect(await states()).toEqual(["ready"]);
});

test("a photo that can't be read keeps its photo to type from, and can be read again", async () => {
  mockRead = async () => { throw new Error("read"); };
  p.startChallans(OWNER);
  await p.addChallans([file("a")]);
  const c = await until(async () => (await all()).find((x) => x.status === "failed"));
  expect((await p.openChallan(c.id)).out).toMatchObject({ items: [], photo: expect.stringMatching(/^data:image\/jpeg/) });
  mockRead = async () => good();
  await p.readAgain(c.id);
  await until(async () => (await states())[0] === "ready");
});

test("removed while it is being read: it does not come back, the next one is read", async () => {
  let n = 0;
  mockRead = () => (n++ ? Promise.resolve(good()) : new Promise((_, no) => { mockStopped = () => no(new Error("stopped")); }));
  p.startChallans(OWNER);
  await p.addChallans([file("a"), file("b")]);
  const first = await until(async () => (await all()).find((c) => c.tries === 1));
  await until(() => mockStopped);
  await p.removeChallan(first.id);
  await until(() => mockSaid.length);
  expect(await all()).toHaveLength(1);
  await p.keepDraft(first.id, { rows: [] });
  expect(await all()).toHaveLength(1);
});

test("another login on this phone neither reads nor changes them", async () => {
  mockRead = async () => { throw new Error("download"); };
  p.startChallans(OWNER);
  await p.addChallans([file("a")]);
  await until(async () => (await all())[0].tries === 0);
  mockRead = jest.fn(async () => good());
  p.startChallans(OTHER);
  await new Promise((r) => setTimeout(r, 40));
  expect(mockRead).not.toHaveBeenCalled();
  p.startChallans(OWNER);
  await until(() => mockSaid.length);
});

test("a morning reminder from tomorrow while something is pending, none after the last is gone", async () => {
  p.startChallans(OWNER);
  await p.addChallans([file("a"), file("b")]);
  await until(() => mockSaid.length);
  const [list, hour] = notes[notes.length - 1];
  const d = new Date(); d.setDate(d.getDate() + 1);
  expect(hour).toBe(10);
  expect(list[0]).toMatchObject({ title: "2 challans still pending", date: `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}` });
  for (const c of await all()) await p.removeChallan(c.id);
  expect(notes[notes.length - 1][0]).toEqual([]);
});

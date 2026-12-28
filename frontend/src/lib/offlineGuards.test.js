/* Batch 4.2 safeguards: login changed half-way, phone storage failing, removed entries, several tabs.
 * Uses a real IndexedDB (fake-indexeddb) behind phoneStore.js, not a stand-in for it. */
import { IDBFactory, IDBKeyRange } from "fake-indexeddb";

jest.mock("./api", () => ({ api: { request: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn() }) }));

const RAVI = { id: "u-ravi", name: "Ravi", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
const MOHAN = { id: "u-mohan", name: "Mohan", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
const CITY = { id: "u-ravi", name: "Ravi", role: "admin", shop: { id: 2, name: "City Pharmacy" } }; // same id, other shop
const token = (u, n = 1) => `h.${btoa(JSON.stringify({ sub: u.id, n, ...(u.shop.id === 1 ? {} : { shop: u.shop.id }) }))}.s`;

const offline = () => Object.assign(new Error("Network Error"), { response: undefined });
const refused = (status, detail) => Object.assign(new Error("refused"), { response: { status, data: { detail } } });
const photo = () => new Blob(["picture"], { type: "image/jpeg" });
const tick = (n = 1) => new Promise((r) => setTimeout(r, n));
const held = () => { let done; const p = new Promise((r) => { done = r; }); return Object.assign(p, { done }); };

let q; let api; let store; let toast;

/** Another copy of the app on the same phone or computer: its own memory, the same storage. */
function openTab(user) {
  let tab;
  jest.isolateModules(() => {
    tab = { q: require("./offlineQueue"), api: require("./api").api, store: require("./phoneStore"), toast: require("sonner").toast };
  });
  if (user) tab.q.setQueueOwner(user);
  return tab;
}
/** The app closed and opened again. */
function restartApp(user = RAVI) { ({ q, api, store, toast } = openTab(user)); }
function logIn(user) {
  if (user) localStorage.setItem("access_token", token(user)); else localStorage.removeItem("access_token");
  q.setQueueOwner(user);
}
const real = () => store.phoneDatabase;
const names = (list) => list.map((e) => e.body?.medicine_name || e.action.url);
const posts = (a = api) => a.post.mock.calls.map((c) => c[0]);

let clock; let now;
beforeEach(() => {
  localStorage.clear();
  global.structuredClone = global.structuredClone || ((v) => require("v8").deserialize(require("v8").serialize(v)));
  global.indexedDB = new IDBFactory();
  global.IDBKeyRange = IDBKeyRange;
  now = Date.now();
  clock = jest.spyOn(Date, "now").mockImplementation(() => now);
  localStorage.setItem("access_token", token(RAVI));
  restartApp();
});
afterEach(() => { clock.mockRestore(); delete global.indexedDB; });
const later = (ms) => { now += ms; };

describe("the login changes half-way", () => {
  test("while the photo is being prepared: nothing goes under the new login, the entry waits for its maker", async () => {
    const shrunk = held();
    const r = q.noteEntry({ medicine_name: "Dolo" }, shrunk);
    logIn(MOHAN);
    shrunk.done(photo());
    expect(await r).toMatchObject({ status: "kept", why: "switched", who: "Ravi" });
    expect(api.post).not.toHaveBeenCalled();
    expect(q.mineWaiting()).toBe(0);
    expect(q.othersWaiting()).toBe(1);
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(0); // Mohan's phone tries: still nothing
    logIn(RAVI);
    expect(await q.flush()).toBe(1);
    expect(posts()).toEqual(["/logs", "/logs/L/photo"]);
  });

  test("the new login's key is already stored but the screens still show the old person: not sent", async () => {
    localStorage.setItem("access_token", token(MOHAN));
    api.post.mockResolvedValue({ data: { id: "L" } });
    api.request.mockResolvedValue({ data: {} });
    expect(await q.noteEntry({ medicine_name: "Dolo" })).toMatchObject({ status: "kept", why: "switched" });
    expect(await q.sendOrKeep("delete", "/logs/L1")).toBeNull();
    expect(await q.flush()).toBe(0);
    expect(api.post).not.toHaveBeenCalled();
    expect(api.request).not.toHaveBeenCalled();
    expect(q.pending().map((e) => e.owner.name)).toEqual(["Ravi", "Ravi"]);
  });

  test("same person id in another shop counts as another login", async () => {
    localStorage.setItem("access_token", token(CITY));
    expect(await q.noteEntry({ medicine_name: "Dolo" })).toMatchObject({ status: "kept", why: "switched" });
    expect(api.post).not.toHaveBeenCalled();
  });

  test("a new key for the same person is no change of login", async () => {
    const shrunk = held();
    const r = q.noteEntry({ medicine_name: "Dolo" }, shrunk);
    localStorage.setItem("access_token", token(RAVI, 2));
    shrunk.done(null);
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await r).toMatchObject({ status: "sent" });
    expect(api.post.mock.calls[0][2].asLogin).toEqual({ key: "1:u-ravi", token: token(RAVI, 2) });
  });

  test("between the entry and its photo: the photo is not uploaded under the new login", async () => {
    api.post.mockImplementationOnce(async () => { logIn(MOHAN); return { data: { id: "L1" } }; });
    expect(await q.noteEntry({ medicine_name: "Dolo" }, photo())).toMatchObject({ status: "sent", photo: "waiting" });
    expect(posts()).toEqual(["/logs"]);
    logIn(RAVI);
    api.post.mockResolvedValue({ data: {} });
    expect(await q.flush()).toBe(1);
    expect(posts()).toEqual(["/logs", "/logs/L1/photo"]);
  });

  test("while sending what waited: after the entry, and while its photo is read from the phone", async () => {
    api.post.mockRejectedValueOnce(offline());
    await q.noteEntry({ medicine_name: "Dolo" }, photo());
    store.setPhoneStore({ ...real(), photo: async (key) => { logIn(MOHAN); return real().photo(key); } });
    api.post.mockResolvedValue({ data: { id: "L1" } });
    expect(await q.flush()).toBe(0);
    expect(posts()).toEqual(["/logs", "/logs"]);
    store.setPhoneStore(null);
    logIn(RAVI);
    expect(await q.flush()).toBe(1);
    expect(posts()).toEqual(["/logs", "/logs", "/logs/L1/photo"]);
  });

  test("in the middle of a list: the rest waits for its maker", async () => {
    api.post.mockImplementation(async (u, b) => { if (b.medicine_name === "B") logIn(MOHAN); return { data: { id: "L" } }; });
    const out = await q.noteMany(["A", "B", "C", "D"].map((n) => ({ medicine_name: n })));
    expect(out).toMatchObject({ sent: 2, kept: 2, why: "switched", who: "Ravi" });
    expect(api.post).toHaveBeenCalledTimes(2);
    logIn(RAVI);
    expect(names(q.pendingNotes())).toEqual(["C", "D"]);
  });

  test("before a list is even written down", async () => {
    store.setPhoneStore({ ...real(), putEntries: async (l) => { logIn(MOHAN); return real().putEntries(l); } });
    expect(await q.noteMany([{ medicine_name: "A" }])).toMatchObject({ sent: 0, kept: 1, why: "switched" });
    expect(api.post).not.toHaveBeenCalled();
    expect(q.othersWaiting()).toBe(1);
  });

  test("away and back again: the old piece of work stops, the entry goes the normal way, once", async () => {
    const shrunk = held();
    const r = q.noteEntry({ medicine_name: "Dolo" }, shrunk);
    logIn(MOHAN);
    logIn(RAVI);
    shrunk.done(null);
    expect(await r).toMatchObject({ status: "kept", why: "switched" });
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(1);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  test("an old request answered 'login ended' doesn't log the new person out", async () => {
    const ended = jest.fn();
    window.addEventListener("stockbook-login-ended", ended);
    q.enqueue({ medicine_name: "A" });
    api.post.mockImplementation(async () => { logIn(MOHAN); throw refused(401, "Signed out"); });
    await q.flush();
    expect(ended).not.toHaveBeenCalled();
    expect(q.othersWaiting()).toBe(1);
    window.removeEventListener("stockbook-login-ended", ended);
  });

  test("a tick whose request fails after the change is kept for the one who made it", async () => {
    api.request.mockImplementation(async () => { logIn(MOHAN); throw offline(); });
    expect(await q.sendOrKeep("delete", "/logs/L1")).toBeNull();
    expect(q.pending()[0].owner.name).toBe("Ravi");
    expect(q.mineWaiting()).toBe(0);
  });
});

describe("saved safely, or only half", () => {
  test("safe only when the phone's database says it is on the disk", async () => {
    api.post.mockRejectedValue(offline());
    const good = await q.noteEntry({ medicine_name: "A" });
    expect(good.safe).toBe(true);
    q.tellAboutNote(good);
    expect(toast.mock.calls[0][0]).toMatch(/saved on this phone/);
    store.setPhoneStore({ ...real(), putEntries: async () => { throw new Error("QuotaExceededError"); } });
    const weak = await q.noteEntry({ medicine_name: "B" });
    expect(weak).toMatchObject({ status: "kept", safe: false });
    q.tellAboutNote(weak);
    expect(toast.mock.calls[1][0]).toMatch(/keep Stockbook open/i);
    expect(toast.mock.calls[1][0]).not.toMatch(/saved on this phone/);
    expect(q.myWaiting().map((e) => !!e.safe)).toEqual([true, false]);
  });

  test("a cancelled write in the phone's database counts as not safe", async () => {
    const put = IDBObjectStoreProto().put;
    IDBObjectStoreProto().put = function (...a) { const r = put.apply(this, a); this.transaction.abort(); return r; };
    api.post.mockRejectedValue(offline());
    const r = await q.noteEntry({ medicine_name: "A" });
    IDBObjectStoreProto().put = put;
    expect(r).toMatchObject({ status: "kept", safe: false });
  });

  test("becomes safe by itself once the phone's database works again", async () => {
    store.setPhoneStore({ ...real(), putEntries: async () => { throw new Error("no"); } });
    api.post.mockRejectedValue(offline());
    api.request.mockRejectedValue(offline());
    await q.noteEntry({ medicine_name: "A" });
    await q.sendOrKeep("delete", "/logs/L9");
    const out = await q.noteMany([{ medicine_name: "B" }]);
    expect(out).toMatchObject({ kept: 1, safe: false });
    store.setPhoneStore(null);
    await q.flush();
    expect(q.myWaiting().map((e) => e.safe)).toEqual([true, true, true]);
    localStorage.clear(); // the list never reached the disk
    localStorage.setItem("access_token", token(RAVI));
    restartApp();
    api.post.mockRejectedValue(offline());
    api.request.mockRejectedValue(offline());
    await q.flush();
    expect(names(q.myWaiting())).toEqual(["A", "/logs/L9", "B"]);
  });
});
function IDBObjectStoreProto() { return Object.getPrototypeOf(require("fake-indexeddb").IDBObjectStore.prototype).put ? Object.getPrototypeOf(require("fake-indexeddb").IDBObjectStore.prototype) : require("fake-indexeddb").IDBObjectStore.prototype; }

describe("removed stays removed", () => {
  /** An entry the server refused, removed on purpose by its maker. */
  async function refusedThenRemoved() {
    q.enqueue({ medicine_name: "Gone" });
    await tick(5);
    api.post.mockRejectedValueOnce(refused(400, "no"));
    await q.flush();
    expect(q.failed().length).toBe(1);
    return q.failed()[0].key;
  }
  async function nothingComesBack() {
    later(10 * 60000);
    restartApp();
    api.post.mockResolvedValue({ data: { id: "L" } });
    api.request.mockResolvedValue({ data: {} });
    expect(await q.flush()).toBe(0);
    expect(api.post).not.toHaveBeenCalled();
    expect(api.request).not.toHaveBeenCalled();
    expect(q.pending().length + q.failed().length).toBe(0);
  }

  test("although the phone's database failed to delete it", async () => {
    const key = await refusedThenRemoved();
    store.setPhoneStore({ ...real(), remove: async () => { throw new Error("broken"); } });
    expect(q.removeFailed(key)).toBe(true);
    await tick(5);
    await nothingComesBack();
    expect((await store.phone.entries()).filter((r) => r.entry)).toEqual([]); // and the leftover copy is gone by now
  });

  test("although the app was closed before its list was written to the disk", async () => {
    const key = await refusedThenRemoved();
    const before = Object.entries({ ...localStorage });
    q.removeFailed(key);
    await tick(20);
    localStorage.clear();
    before.forEach(([k, v]) => localStorage.setItem(k, v)); // the disk still has the old list
    await nothingComesBack();
  });

  test("although a slow write of its copy finishes after the removal", async () => {
    const slow = held();
    store.setPhoneStore({ ...real(), putEntries: async (l) => { await slow; return real().putEntries(l); } });
    q.enqueue({ medicine_name: "Gone" });
    api.post.mockRejectedValueOnce(refused(400, "no"));
    const f = q.flush();
    await tick(20);
    q.removeFailed(q.failed()[0].key);
    await tick(20);
    slow.done();
    await f;
    await tick(20);
    await nothingComesBack();
  });

  test("a change already sent is never repeated from an old list: it could undo a newer one", async () => {
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L1/urgent", { urgent: true });
    const before = Object.entries({ ...localStorage });
    api.request.mockResolvedValue({ data: {} });
    expect(await q.flush()).toBe(1);
    localStorage.clear();
    before.forEach(([k, v]) => localStorage.setItem(k, v));
    await nothingComesBack();
  });

  test("a new tick right after opening goes behind the older one that is being put back", async () => {
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L1/urgent", { urgent: true });
    localStorage.clear();
    localStorage.setItem("access_token", token(RAVI));
    restartApp();
    api.request.mockResolvedValue({ data: {} });
    await q.sendOrKeep("put", "/logs/L1/urgent", { urgent: false });
    await tick(30);
    expect(api.request.mock.calls.map((c) => c[0].data.urgent)).toEqual([true, false]);
  });

  test("the phone's database can't be read: changes wait a little (one may be done already), notes go", async () => {
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L1/urgent", { urgent: true });
    q.enqueue({ medicine_name: "A" });
    restartApp();
    store.setPhoneStore({ ...real(), entries: async () => { throw new Error("broken"); } });
    api.post.mockResolvedValue({ data: { id: "L" } });
    api.request.mockResolvedValue({ data: {} });
    expect(await q.flush()).toBe(1);
    expect(api.request).not.toHaveBeenCalled();
    for (let i = 0; i < 4; i++) await q.flush(); // broken for good: not held back forever
    expect(api.request).toHaveBeenCalledTimes(1);
  });

  test("marks of removed entries are cleared away in the end", async () => {
    const key = await refusedThenRemoved();
    q.removeFailed(key);
    await tick(20);
    expect((await store.phone.entries()).length).toBe(1);
    later(40 * 86400000);
    restartApp();
    await q.flush();
    await tick(10);
    expect(await store.phone.entries()).toEqual([]);
    expect(Object.keys({ ...localStorage }).filter((k) => k.includes(key))).toEqual([]);
  });
});

describe("several tabs", () => {
  /** What a piece of work writes: two tabs can only cost each other an entry by writing the same name. */
  async function written(work) {
    const seen = new Set();
    const set = Storage.prototype.setItem; const del = Storage.prototype.removeItem;
    Storage.prototype.setItem = function (k, v) { seen.add(k); return set.call(this, k, v); };
    Storage.prototype.removeItem = function (k) { seen.add(k); return del.call(this, k); };
    try { await work(); } finally { Storage.prototype.setItem = set; Storage.prototype.removeItem = del; }
    return [...seen];
  }

  test("adding, changing, refusing, retrying and removing an entry writes nothing but that entry", async () => {
    q.enqueue({ medicine_name: "Other" });
    const other = q.pending()[0].key;
    later(5);
    const add = await written(() => q.enqueue({ medicine_name: "Mine" }));
    const mine = q.pending()[1].key;
    api.post.mockImplementation(async (u, b) => { throw b.medicine_name === "Mine" ? refused(400, "no") : refused(503, "busy"); });
    await q.flush();
    const all = [...add,
      ...await written(async () => { api.post.mockRejectedValue(refused(400, "no")); q.retryFailed(mine); }),
      ...await written(async () => { api.post.mockImplementation(async (u, b) => { throw refused(b.medicine_name === "Mine" ? 400 : 503, "no"); }); })];
    q.retryFailed(mine);
    expect(all.length).toBeGreaterThan(0);
    expect(all.every((k) => k.includes(mine))).toBe(true);
    const gone = await written(async () => { q.enqueue({ medicine_name: "Third" }); });
    expect(gone.some((k) => k.includes(mine) || k.includes(other))).toBe(false);
  });

  test("both tabs add at the same time: every entry is there, and each is sent once", async () => {
    const b = openTab(RAVI);
    api.post.mockRejectedValue(offline());
    b.api.post.mockRejectedValue(offline());
    await Promise.all([
      ...["A1", "A2", "A3"].map((n) => q.noteEntry({ medicine_name: n })),
      ...["B1", "B2", "B3"].map((n) => b.q.noteEntry({ medicine_name: n })),
      q.noteMany([{ medicine_name: "A4" }]), b.q.noteMany([{ medicine_name: "B4" }]),
    ]);
    expect(names(q.pendingNotes()).sort()).toEqual(["A1", "A2", "A3", "A4", "B1", "B2", "B3", "B4"]);
    api.post.mockReset().mockResolvedValue({ data: { id: "L" } });
    b.api.post.mockReset().mockResolvedValue({ data: { id: "L" } });
    withLocks();
    const went = await Promise.all([q.flush(), b.q.flush()]);
    expect(went[0] + went[1]).toBe(8);
    expect([...api.post.mock.calls, ...b.api.post.mock.calls].map((c) => c[1].medicine_name).sort())
      .toEqual(["A1", "A2", "A3", "A4", "B1", "B2", "B3", "B4"]);
    delete navigator.locks;
  });

  test("removed in one tab while the other is still putting back what it read before", async () => {
    q.enqueue({ medicine_name: "Gone" });
    await tick(10);
    const b = openTab(RAVI);
    const read = held();
    b.store.setPhoneStore({ ...real(), entries: async () => { const all = await real().entries(); await read; return all; } });
    const f = b.q.flush();
    await tick(10);
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(1);
    read.done();
    await f;
    expect(b.api.post).not.toHaveBeenCalled();
    expect(b.q.pending()).toEqual([]);
  });

  test("removed in one tab while the other changes it: stays removed", async () => {
    q.enqueue({ medicine_name: "X" });
    api.post.mockRejectedValue(refused(400, "no"));
    await q.flush();
    const key = q.failed()[0].key;
    const name = Object.keys({ ...localStorage }).find((k) => k.startsWith("stockbook-offline-entry:"));
    const late = localStorage.getItem(name);
    q.removeFailed(key);
    localStorage.setItem(name, late); // the other tab's write, based on what it saw before
    expect(q.failed()).toEqual([]);
    expect(q.retryFailed(key)).toBe(false);
  });
});

function withLocks() {
  let busy = false;
  Object.defineProperty(navigator, "locks", { configurable: true, value: { request: async (n, o, fn) => {
    if (busy) return fn(null);
    busy = true;
    try { return await fn({}); } finally { busy = false; }
  } } });
}

describe("entries kept by the version before this one", () => {
  const LIST = "stockbook-offline-queue-v2";
  const entry = (name, more) => ({ key: `q-${name}`, owner: { key: "1:u-ravi", name: "Ravi" }, body: { medicine_name: name, client_id: name }, saved_at: "2026-12-20T10:00:00Z", ...more });

  test("are taken over in their order, also the refused ones, and nothing stays behind", async () => {
    localStorage.setItem(LIST, JSON.stringify([entry("A"), entry("B")]));
    localStorage.setItem("stockbook-offline-failed-v2", JSON.stringify([entry("C", { reason: "no", status: 400 })]));
    restartApp();
    expect(names(q.pendingNotes())).toEqual(["A", "B"]);
    expect(q.failed()[0]).toMatchObject({ reason: "no" });
    expect(localStorage.getItem(LIST)).toBeNull();
    localStorage.setItem(LIST, JSON.stringify([entry("A"), entry("D")])); // an old tab still open writes its list again
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(3);
    localStorage.setItem(LIST, JSON.stringify([entry("A")]));
    expect(q.pending()).toEqual([]); // already sent: not again
  });

  test("a full phone: they are still there and still sent", async () => {
    localStorage.setItem(LIST, JSON.stringify([entry("A"), entry("B")]));
    const set = Storage.prototype.setItem;
    const spy = jest.spyOn(Storage.prototype, "setItem").mockImplementation(function (k, v) {
      if (k.startsWith("stockbook-offline-entry:")) throw new Error("QuotaExceededError");
      return set.call(this, k, v);
    });
    restartApp();
    expect(names(q.pendingNotes())).toEqual(["A", "B"]);
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(2);
    expect(q.pending()).toEqual([]);
    spy.mockRestore();
  });
});

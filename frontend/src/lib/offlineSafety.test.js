/* Batch 4.2: nothing written on the phone may be lost silently, whatever goes wrong while saving or sending. */
jest.mock("./api", () => ({ api: { request: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn() }) }));

const RAVI = { id: "u-ravi", name: "Ravi", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
const MOHAN = { id: "u-mohan", name: "Mohan", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
const ENTRY = "stockbook-offline-entry:"; // each entry has its own name in the phone's storage
const isEntry = (k) => k.startsWith(ENTRY);
/** The app was closed before the browser wrote its storage to the disk. */
const loseList = () => Object.keys({ ...localStorage }).filter(isEntry).forEach((k) => localStorage.removeItem(k));

const offline = () => Object.assign(new Error("Network Error"), { response: undefined });
const refused = (status, detail) => Object.assign(new Error("refused"), { response: { status, data: { detail } } });
const photo = () => new Blob(["picture"], { type: "image/jpeg" });
const posts = () => api.post.mock.calls.map((c) => c[0]);

let q; let api; let toast;
let copies; let kept; // the phone's database (second copies, photos): stays through a restart
let photosFull = false;
const fakePhone = {
  putEntries: async (list) => { list.forEach((e) => copies.set(e.key, JSON.parse(JSON.stringify(e)))); return true; },
  entries: async () => [...copies.values()].map((entry) => ({ key: entry.key, entry })),
  dropMarks: async () => true,
  putPhoto: async (key, blob) => { if (photosFull) return false; kept.set(key, blob); return true; },
  photo: async (key) => kept.get(key) || null,
  remove: async (key) => { copies.delete(key); return kept.delete(key); },
};
const nothingLeft = () => { expect(q.pending()).toEqual([]); expect(copies.size).toBe(0); expect(kept.size).toBe(0); };

function restartApp(user = RAVI) {
  jest.resetModules();
  q = require("./offlineQueue");
  api = require("./api").api;
  toast = require("sonner").toast;
  require("./phoneStore").setPhoneStore(fakePhone);
  if (user) q.setQueueOwner(user);
}

let now;
let clock;
const later = (ms) => { now += ms; };
let full;         // which storage names have no room: (name, text) => bool
let storageSpy;

beforeEach(() => {
  localStorage.clear();
  copies = new Map(); kept = new Map();
  photosFull = false;
  full = () => false;
  const real = Storage.prototype.setItem;
  storageSpy = jest.spyOn(Storage.prototype, "setItem").mockImplementation(function (k, v) {
    if (full(k, v)) throw new Error("QuotaExceededError");
    return real.call(this, k, v);
  });
  now = Date.parse("2026-12-27T18:20:00Z");
  clock = jest.spyOn(Date, "now").mockImplementation(() => now);
  restartApp();
});
afterEach(() => { clock.mockRestore(); storageSpy.mockRestore(); });

describe("written on the phone before it is sent", () => {
  test("a normal note leaves nothing behind", async () => {
    api.post.mockResolvedValue({ data: { id: "L1" } });
    const r = await q.noteEntry({ medicine_name: "Dolo" });
    expect(r).toMatchObject({ status: "sent", photo: null });
    nothingLeft();
    expect(q.recentlySent()).toEqual([]); // only those that waited are listed
  });

  test("app closed while sending: the note is still there and goes later with the same id", async () => {
    api.post.mockImplementation(() => new Promise(() => {})); // never answers: the app is closed meanwhile
    q.noteEntry({ medicine_name: "Dolo" });
    await new Promise((r) => setTimeout(r));
    const id = api.post.mock.calls[0][1].client_id;
    expect(q.mineWaiting()).toBe(0); // being sent right now: not shown as waiting
    restartApp();
    api.post.mockResolvedValue({ data: { id: "L1" } });
    expect(await q.flush()).toBe(0); // may still be on its way
    later(61000);
    expect(q.mineWaiting()).toBe(1);
    expect(await q.flush()).toBe(1);
    expect(api.post.mock.calls[0][1].client_id).toBe(id);
  });

  test("the phone's clock set back while sending doesn't keep the note stuck", async () => {
    api.post.mockImplementation(() => new Promise(() => {}));
    q.noteEntry({ medicine_name: "Dolo" });
    await new Promise((r) => setTimeout(r));
    restartApp();
    later(-86400000);
    expect(q.mineWaiting()).toBe(1);
  });

  test("refused by the server: nothing kept, the form gets the reason", async () => {
    api.post.mockRejectedValue(refused(400, "That section no longer exists"));
    await expect(q.noteEntry({ medicine_name: "X" }, photo())).rejects.toMatchObject({ response: { status: 400 } });
    nothingLeft();
  });

  test.each([[undefined, "offline"], [503, "busy"], [500, "busy"], [401, "login"]])("no luck (%s): kept, and says why", async (status, why) => {
    api.post.mockRejectedValue(status ? refused(status, "x") : offline());
    const r = await q.noteEntry({ medicine_name: "X" });
    expect(r).toMatchObject({ status: "kept", why });
    expect(q.mineWaiting()).toBe(1);
  });

  test("a list: all on the phone at once, the sent ones leave, the rest waits", async () => {
    api.post.mockImplementation(async (u, b) => {
      if (b.medicine_name === "A") { expect(q.pending().length).toBe(4); return { data: { id: "a" } }; }
      if (b.medicine_name === "B") throw refused(400, "bad");
      throw offline();
    });
    const out = await q.noteMany(["A", "B", "C", "D"].map((n) => ({ medicine_name: n })));
    expect(out).toMatchObject({ sent: 1, kept: 2, why: "offline", refused: [{ name: "B", reason: "bad" }] });
    expect(q.pendingNotes().map((e) => e.body.medicine_name)).toEqual(["C", "D"]);
    expect(api.post).toHaveBeenCalledTimes(3); // offline once: no use trying the rest
  });
});

describe("phone storage full", () => {
  test("no internet and no room: says NOT saved, and trying again uses the same id", async () => {
    full = isEntry;
    api.post.mockRejectedValue(offline());
    await expect(q.noteEntry({ medicine_name: "X", quantity: "1" })).rejects.toMatchObject({ notSaved: true });
    full = () => false;
    api.post.mockResolvedValue({ data: { id: "L" } });
    later(5000);
    await q.noteEntry({ medicine_name: "X", quantity: "1" });
    await q.noteEntry({ medicine_name: "X", quantity: "1" }); // a new one after it went
    const ids = api.post.mock.calls.map((c) => c[1].client_id);
    expect(ids[0]).toBe(ids[1]);
    expect(ids[2]).not.toBe(ids[1]);
  });

  test("no room but there is internet: it is simply sent", async () => {
    full = isEntry;
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.noteEntry({ medicine_name: "X" })).toMatchObject({ status: "sent" });
  });

  test("room for the entry but not for the photo: the entry is kept and the photo's loss is told", async () => {
    photosFull = true;
    full = (k, v) => isEntry(k) && v.includes("data:image");
    api.post.mockRejectedValue(offline());
    const r = await q.noteEntry({ medicine_name: "X" }, photo());
    expect(r).toMatchObject({ status: "kept", photo: "lost" });
    q.tellAboutNote(r);
    expect(toast.error.mock.calls[0][0]).toMatch(/photo is NOT/);
    expect(q.myWaiting()[0].photo_lost).toBe(true);
    api.post.mockResolvedValue({ data: { id: "L" } });
    await q.flush();
    expect(q.recentlySent()[0].note).toMatch(/without its photo/);
  });

  test("a new entry never costs an earlier one its photo", async () => {
    photosFull = true; // photo inside the entry
    api.post.mockRejectedValue(offline());
    await q.noteEntry({ medicine_name: "First" }, photo());
    full = isEntry;
    await expect(q.noteEntry({ medicine_name: "Second" })).rejects.toMatchObject({ notSaved: true });
    expect(q.pending().length).toBe(1);
    expect(q.pending()[0].photo).toMatch(/^data:/);
  });

  test("a change that can't be kept is reported, not swallowed", async () => {
    full = isEntry;
    api.request.mockRejectedValue(offline());
    await expect(q.sendOrKeep("delete", "/logs/L1")).rejects.toMatchObject({ response: { data: { detail: q.PHONE_FULL } } });
  });

  test("a refused entry stays in the queue when the reason can't be written", async () => {
    q.enqueue({ medicine_name: "X" });
    full = (k, v) => isEntry(k) && v.includes('"refused":true');
    api.post.mockRejectedValue(refused(400, "no"));
    await q.flush();
    expect(q.pending().length).toBe(1);
  });
});

describe("photos", () => {
  test("entry in, connection lost before the photo: after a restart only the photo is sent", async () => {
    api.post.mockResolvedValueOnce({ data: { id: "L1" } }).mockRejectedValueOnce(offline());
    expect(await q.noteEntry({ medicine_name: "X" }, photo())).toMatchObject({ status: "sent", photo: "waiting" });
    expect(q.pendingNotes()).toEqual([]); // the entry itself is on the list already
    expect(q.mineWaiting()).toBe(1);
    restartApp();
    api.post.mockResolvedValue({ data: {} });
    expect(await q.flush()).toBe(1);
    expect(posts()).toEqual(["/logs/L1/photo"]);
    expect(kept.size).toBe(0);
  });

  test("while sending later: the photo failing doesn't lose it, nor send the entry twice", async () => {
    api.post.mockRejectedValueOnce(offline());
    await q.noteEntry({ medicine_name: "X" }, photo());
    api.post.mockResolvedValueOnce({ data: { id: "L1" } }).mockRejectedValueOnce(refused(503, "busy"));
    expect(await q.flush()).toBe(0);
    expect(kept.size).toBe(1);
    api.post.mockResolvedValueOnce({ data: {} });
    expect(await q.flush()).toBe(1);
    expect(posts()).toEqual(["/logs", "/logs", "/logs/L1/photo", "/logs/L1/photo"]);
  });

  test("a refused photo is listed with the reason, kept, and can be tried again", async () => {
    api.post.mockResolvedValueOnce({ data: { id: "L1" } }).mockRejectedValueOnce(refused(400, "Photo is too large (max 8 MB)"));
    expect(await q.noteEntry({ medicine_name: "X" }, photo())).toMatchObject({ status: "sent", photo: "refused" });
    expect(q.failed()[0]).toMatchObject({ log_id: "L1", reason: "Photo is too large (max 8 MB)" });
    expect(kept.size).toBe(1);
    q.retryFailed(q.failed()[0].key);
    api.post.mockResolvedValueOnce({ data: {} });
    expect(await q.flush()).toBe(1);
    expect(kept.size).toBe(0);
  });

  test("the waiting list didn't reach the disk: the entry and its photo come back, only for its maker", async () => {
    api.post.mockRejectedValue(offline());
    await q.noteEntry({ medicine_name: "X", client_id: "c1" }, photo());
    loseList();
    restartApp(MOHAN);
    api.post.mockResolvedValue({ data: { id: "L1" } });
    await q.flush();
    expect(api.post).not.toHaveBeenCalled();
    q.setQueueOwner(RAVI);
    expect(await q.flush()).toBe(1);
    expect(api.post.mock.calls[0][1].client_id).toBe("c1");
    expect(posts()[1]).toBe("/logs/L1/photo");
  });

  test("removed on purpose: does not come back from its photo", async () => {
    api.post.mockResolvedValueOnce({ data: { id: "L1" } }).mockRejectedValueOnce(refused(400, "no"));
    await q.noteEntry({ medicine_name: "X" }, photo());
    q.removeFailed(q.failed()[0].key);
    await new Promise((r) => setTimeout(r));
    later(10 * 60000);
    restartApp();
    expect(await q.flush()).toBe(0);
    expect(q.failed()).toEqual([]);
    expect(api.post).not.toHaveBeenCalled();
  });

  test("the phone's photo storage can't be read: kept, and shown after many tries", async () => {
    api.post.mockRejectedValueOnce(offline());
    await q.noteEntry({ medicine_name: "X" }, photo());
    require("./phoneStore").setPhoneStore({ ...fakePhone, photo: async () => { throw new Error("broken"); } });
    api.post.mockResolvedValue({ data: { id: "L1" } });
    for (let i = 0; i < 30; i++) await q.flush();
    expect(q.failed()[0].reason).toMatch(/couldn't read the photo/);
    expect(kept.size).toBe(1);
  });
});

describe("the app is closed before the browser wrote its list to the disk", () => {
  test("an entry and a change said to be saved are both back at the next opening, even without internet", async () => {
    api.post.mockRejectedValue(offline());
    api.request.mockRejectedValue(offline());
    await q.noteEntry({ medicine_name: "X", client_id: "c1" });
    await q.sendOrKeep("put", "/logs/L1/urgent", { urgent: true });
    loseList();
    restartApp();
    api.post.mockRejectedValue(offline());
    await q.flush();
    expect(q.myWaiting().map((e) => e.body?.client_id || e.action.url)).toEqual(["c1", "/logs/L1/urgent"]);
  });

  test("the list still says 'being sent', the second copy says 'waiting': shown at once", async () => {
    api.post.mockRejectedValue(offline());
    await q.noteEntry({ medicine_name: "X" });
    q.pending().forEach((e) => localStorage.setItem(ENTRY + e.key, JSON.stringify({ ...e, hold: now })));
    restartApp();
    api.post.mockRejectedValue(offline());
    expect(q.mineWaiting()).toBe(0);
    await q.flush();
    expect(q.mineWaiting()).toBe(1);
  });

  test("an entry closed while sending comes back once it can no longer be on its way", async () => {
    api.post.mockImplementation(() => new Promise(() => {}));
    q.noteEntry({ medicine_name: "X", client_id: "c1" });
    await new Promise((r) => setTimeout(r));
    loseList();
    restartApp();
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(0);
    later(61000);
    expect(await q.flush()).toBe(1);
    nothingLeft();
  });

  test("a change keeps its second copy exactly as long as it waits", async () => {
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L1/urgent", { urgent: true });
    restartApp();
    api.request.mockRejectedValueOnce(offline());
    await q.flush();
    expect([copies.size, q.mineWaiting()]).toEqual([1, 1]);
    api.request.mockResolvedValue({ data: {} });
    await q.flush();
    nothingLeft();
  });

  test("a list noted without internet comes back whole", async () => {
    api.post.mockRejectedValue(offline());
    await q.noteMany(["A", "B", "C"].map((n) => ({ medicine_name: n })));
    loseList();
    restartApp();
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(3);
    expect(api.post.mock.calls.map((c) => c[1].medicine_name)).toEqual(["A", "B", "C"]);
    nothingLeft();
  });

  test("no database on the phone at all: everything still works from the list", async () => {
    require("./phoneStore").setPhoneStore(null);
    api.post.mockRejectedValueOnce(offline());
    expect(await q.noteEntry({ medicine_name: "X" }, photo())).toMatchObject({ status: "kept", photo: "waiting" });
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(1);
    expect(posts()).toEqual(["/logs", "/logs", "/logs/L/photo"]);
  });
});

describe("conflicts and order", () => {
  test("a change to an entry someone deleted is shown as a conflict", async () => {
    q.withPendingChanges([{ id: "L1", medicine_name: "Dolo" }]);
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L1", { quantity: "5" });
    api.request.mockRejectedValueOnce(refused(404, "Entry not found"));
    await q.flush();
    expect(q.failed()[0]).toMatchObject({ conflict: true, about: "Dolo", reason: "The entry was deleted before this change arrived." });
  });

  test("a newer change waits behind an older one to the same entry", async () => {
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L1", { quantity: "5" });
    api.request.mockResolvedValue({ data: {} });
    expect(await q.sendOrKeep("put", "/logs/L1", { quantity: "7" })).toBeNull();
    await new Promise((r) => setTimeout(r));
    expect(api.request.mock.calls.slice(1).map((c) => c[0].data.quantity)).toEqual(["5", "7"]);
    await q.sendOrKeep("put", "/logs/L2", { quantity: "1" }); // another entry: straight away
    expect(q.pending()).toEqual([]);
  });
});

describe("the time it was written", () => {
  test("goes with the entry, next to what the server last said", async () => {
    require("./phoneClock").serverSaid("Sun, 27 Dec 2026 18:00:00 GMT");
    api.post.mockRejectedValueOnce(offline());
    await q.noteEntry({ medicine_name: "X" });
    const { body } = q.pending()[0];
    expect(body.seen_server).toBe("2026-12-27T18:00:00.000Z");
    expect(body.seen_phone).toBe("2026-12-27T18:20:00.000Z");
    const first = body.noted_at;
    restartApp();
    api.post.mockResolvedValue({ data: { id: "L" } });
    await q.flush();
    const sent = api.post.mock.calls[0][1];
    expect(sent.noted_at).toBe(first);
    expect(sent.sent_at).toBeTruthy();
    expect(sent.seen_server).toBe("2026-12-27T18:00:00.000Z");
  });

  test("an older answer never turns the known server time back", () => {
    const c = require("./phoneClock");
    c.serverSaid("Sun, 27 Dec 2026 18:00:00 GMT");
    c.serverSaid("Sun, 27 Dec 2026 10:00:00 GMT");
    c.serverSaid("nonsense");
    c.serverSaid(undefined);
    expect(c.writtenNow().seen_server).toBe("2026-12-27T18:00:00.000Z");
  });
});

test("sent lately: the last 10 of this person only, none of another login's", async () => {
  for (let i = 0; i < 12; i++) q.enqueue({ medicine_name: `M${i}` });
  api.post.mockResolvedValue({ data: { id: "L" } });
  await q.flush();
  expect(q.recentlySent().length).toBe(10);
  expect(q.recentlySent()[0].body.medicine_name).toBe("M11");
  q.setQueueOwner(MOHAN);
  expect(q.recentlySent()).toEqual([]);
});

test("money written without internet keeps the moment it was written, also when it is sent after midnight", async () => {
  const { serverSaid } = require("./phoneClock");
  serverSaid("Sun, 27 Dec 2026 18:20:00 GMT");
  api.request.mockRejectedValue(offline());
  const pay = () => q.sendOrKeep("post", "/credit/entries", { customer_id: "c", kind: "got", amount: 50, date: "2026-12-27" }, undefined, { about: "Sita", first: true });
  await Promise.all([pay(), pay()]); // pressed twice: one entry
  const kept1 = q.pending().map((e) => e.action.data);
  expect(kept1).toHaveLength(1);
  expect(kept1[0]).toMatchObject({ amount: 50, date: "2026-12-27", seen_server: "2026-12-27T18:20:00.000Z", seen_phone: "2026-12-27T18:20:00.000Z" });
  expect(kept1[0].noted_at).toBeTruthy();
  later(20 * 60 * 1000); // 00:10 in India, the next day
  api.request.mockClear(); api.request.mockResolvedValue({ data: {} });
  await q.flush();
  expect(api.request.mock.calls.map(([c]) => c.data)).toEqual(kept1); // the same words and times as when it was written
});

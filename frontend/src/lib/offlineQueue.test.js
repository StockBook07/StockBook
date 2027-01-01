/* Offline queue safety: entries saved without internet must reach the server only under the shop and
 * person who made them, and nothing may disappear without the person being told. */
jest.mock("./api", () => ({ api: { request: jest.fn(), post: jest.fn() } }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn() }) }));

const RAVI = { id: "u-ravi", name: "Ravi", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
const MOHAN = { id: "u-mohan", name: "Mohan", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
const OTHER_SHOP = { id: "u-ravi", name: "Ravi", role: "admin", shop: { id: 2, name: "City Pharmacy" } }; // same id, other shop
const OWNER_ADMIN = { id: "u-papa", name: "Papa", role: "admin", shop: { id: 1, name: "Garg Medicos" } };

const offline = () => Object.assign(new Error("Network Error"), { response: undefined });
const refused = (status, detail) => Object.assign(new Error("refused"), { response: { status, data: { detail } } });

let q;
let api;
const loginAs = (user) => { if (q.setQueueOwner) q.setQueueOwner(user); };
const failedCount = () => (q.failed ? q.failed().length : 0);

/** A fresh copy of the module, like the app after a restart (localStorage is kept). */
function restartApp() {
  jest.resetModules();
  q = require("./offlineQueue");
  api = require("./api").api;
}

beforeEach(() => {
  localStorage.clear();
  restartApp();
});

describe("1. offline entry, logout, another employee logs in (same shop)", () => {
  test("Ravi's note is not sent under Mohan's login", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Dolo 650", qty: "2", client_id: "c1" });
    loginAs(null); // logout
    loginAs(MOHAN);
    api.post.mockResolvedValue({ data: { id: "L1" } });
    await q.flush();
    expect(api.post).not.toHaveBeenCalled();
    expect(q.pending().length).toBe(1); // still kept for Ravi
  });

  test("Mohan sees that notes from another login are waiting, not what they are", () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Dolo 650", qty: "2", client_id: "c1" });
    loginAs(MOHAN);
    expect(q.pendingNotes()).toEqual([]); // nothing of Ravi's shown in Mohan's list
    expect(q.othersWaiting()).toBe(1);
  });
});

describe("2/3/4. another shop logs in on the same phone, then internet comes back", () => {
  test("never sent into the other shop, even with the same user id", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Pan 40", qty: "1", client_id: "c2" });
    q.sendOrKeep && api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("put", "/logs/L9/urgent", { urgent: true });
    loginAs(OTHER_SHOP);
    api.post.mockResolvedValue({ data: { id: "X" } });
    api.request.mockResolvedValue({ data: {} });
    window.dispatchEvent(new Event("online"));
    await q.flush();
    expect(api.post).not.toHaveBeenCalled();
    expect(api.request).toHaveBeenCalledTimes(1); // only the first (failed) try, nothing during flush
    expect(q.pending().length).toBe(2);
  });

  test("when Ravi logs in again, his entries go, in order, once", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "A", client_id: "a" });
    q.enqueue({ medicine_name: "B", client_id: "b" });
    loginAs(MOHAN);
    await q.flush();
    loginAs(RAVI);
    api.post.mockResolvedValue({ data: { id: "L" } });
    expect(await q.flush()).toBe(2);
    expect(api.post.mock.calls.map((c) => c[1].medicine_name)).toEqual(["A", "B"]);
    expect(await q.flush()).toBe(0);
    expect(api.post).toHaveBeenCalledTimes(2);
  });
});

describe("5/6. app restart and phone restart keep entries and their owner", () => {
  test("entries survive a restart and still belong to Ravi", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Dolo", client_id: "c3" });
    restartApp(); // the module forgets everything in memory; localStorage stays (a phone restart is the same)
    loginAs(MOHAN);
    await q.flush();
    expect(api.post).not.toHaveBeenCalled();
    loginAs(RAVI);
    api.post.mockResolvedValue({ data: { id: "L3" } });
    expect(await q.flush()).toBe(1);
  });
});

describe("7. the server refuses an entry", () => {
  test("it is kept in a visible list with the reason, not dropped", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Old section item", client_id: "c4" });
    api.post.mockRejectedValue(refused(400, "That section no longer exists"));
    await q.flush();
    expect(q.pending().length).toBe(0);
    expect(failedCount()).toBe(1);
    expect(q.failed()[0].reason).toBe("That section no longer exists");
    expect(q.failed()[0].body.medicine_name).toBe("Old section item");
  });

  test("a refused entry can be sent again or removed by the same person only", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "X", client_id: "c5" });
    api.post.mockRejectedValueOnce(refused(422, "Quantity missing"));
    await q.flush();
    const id = q.failed()[0].key;
    loginAs(MOHAN);
    expect(q.failed()).toEqual([]); // Mohan doesn't see Ravi's
    expect(q.retryFailed(id)).toBe(false);
    loginAs(RAVI);
    expect(q.retryFailed(id)).toBe(true);
    api.post.mockResolvedValueOnce({ data: { id: "L5" } });
    expect(await q.flush()).toBe(1);
    expect(failedCount()).toBe(0);
  });

  test("deleting something that is already gone counts as done", async () => {
    loginAs(RAVI);
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("delete", "/logs/L7");
    api.request.mockRejectedValueOnce(refused(404, "Not found"));
    expect(await q.flush()).toBe(1);
    expect(q.pending().length + failedCount()).toBe(0);
  });
});

describe("8. temporary server failure", () => {
  test.each([500, 502, 503, 429, 408])("status %i: kept and tried again later", async (status) => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Y", client_id: "c6" });
    api.post.mockRejectedValueOnce(refused(status, "busy"));
    expect(await q.flush()).toBe(0);
    expect(q.pending().length).toBe(1);
    expect(failedCount()).toBe(0);
    api.post.mockResolvedValueOnce({ data: { id: "L6" } });
    expect(await q.flush()).toBe(1);
  });
});

describe("8b. a server that keeps failing", () => {
  test("after many tries the entry is shown as not sent instead of blocking the others forever", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Stuck", client_id: "s1" });
    q.enqueue({ medicine_name: "Next", client_id: "s2" });
    api.post.mockImplementation((url, body) => (body.medicine_name === "Stuck"
      ? Promise.reject(refused(500, "boom")) : Promise.resolve({ data: { id: "ok" } })));
    for (let i = 0; i < 29; i++) await q.flush();
    expect(q.pending().length).toBe(2);
    expect(await q.flush()).toBe(1); // 30th try: Stuck moves to the not-sent list, Next goes
    expect(q.failed().map((f) => f.body.medicine_name)).toEqual(["Stuck"]);
    expect(q.failed()[0].reason).toMatch(/kept failing \(500\)/);
  });
});

describe("9. login has ended (expired session)", () => {
  test("entries are kept for when the person logs in again", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Z", client_id: "c7" });
    const toLogin = jest.fn();
    window.addEventListener("stockbook-login-ended", toLogin, { once: true });
    api.post.mockRejectedValueOnce(refused(401, "Login expired"));
    await q.flush();
    expect(toLogin).toHaveBeenCalled(); // the app shows the login page
    expect(q.pending().length).toBe(1);
    expect(failedCount()).toBe(0);
  });
});

describe("10/11. repeated sync and duplicates", () => {
  test("two flushes at the same time send each entry once", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "A", client_id: "a1" });
    let release;
    api.post.mockImplementationOnce(() => new Promise((r) => { release = () => r({ data: { id: "1" } }); }));
    const first = q.flush();
    const second = await q.flush(); // while the first is still sending
    await new Promise((r) => setTimeout(r));
    release();
    expect(second).toBe(0);
    expect(await first).toBe(1);
    expect(api.post).toHaveBeenCalledTimes(1);
  });

  test("an entry keeps its client_id, so a lost answer never makes a second copy on the server", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "A", client_id: "same-id" });
    api.post.mockRejectedValueOnce(offline()); // the server got it, the answer was lost
    await q.flush();
    api.post.mockResolvedValueOnce({ data: { id: "1" } });
    await q.flush();
    expect(api.post.mock.calls.map((c) => c[1].client_id)).toEqual(["same-id", "same-id"]);
  });
});

const OLD_KEY = "stockbook-offline-queue"; // the only place the older app (live before this fix) reads and sends from
const LEGACY = [
  { body: { medicine_name: "Legacy note", client_id: "old1" }, photo: "data:image/jpeg;base64,AAAA", saved_at: "2026-12-01T10:00:00Z" },
  { action: { method: "put", url: "/logs/L1/urgent", data: { urgent: true }, params: null }, saved_at: "2026-12-01T10:01:00Z" },
];

describe("12. queues saved by the old app (no owner recorded): ownership uncertain", () => {
  beforeEach(() => {
    localStorage.setItem(OLD_KEY, JSON.stringify(LEGACY));
    restartApp();
  });

  test("are never sent automatically under whoever is logged in now (employee or admin)", async () => {
    api.post.mockResolvedValue({ data: { id: "N" } });
    api.request.mockResolvedValue({ data: {} });
    for (const who of [MOHAN, OWNER_ADMIN, OTHER_SHOP]) {
      loginAs(who);
      await q.flush();
    }
    expect(api.post).not.toHaveBeenCalled();
    expect(api.request).not.toHaveBeenCalled();
    expect(q.unknownOwner()).toBe(2);
    expect(q.mineWaiting()).toBe(0);
  });

  test("are moved aside where the older app cannot read them, nothing lost, photos kept", () => {
    loginAs(MOHAN);
    expect(q.unknownOwner()).toBe(2);
    expect(localStorage.getItem(OLD_KEY)).toBeNull(); // an older app copy running again finds nothing to send
    const kept = JSON.parse(localStorage.getItem("stockbook-offline-legacy"));
    expect(kept.map((e) => e.body?.medicine_name || e.action.url)).toEqual(["Legacy note", "/logs/L1/urgent"]);
    expect(kept[0].photo).toBe(LEGACY[0].photo);
    expect(kept.every((e) => e.legacy && e.found_at && !e.owner)).toBe(true);
  });

  test("moving them twice (app closed half-way) never makes copies", () => {
    loginAs(MOHAN);
    q.unknownOwner();
    localStorage.setItem(OLD_KEY, JSON.stringify(LEGACY)); // as if the old list had not been removed yet
    restartApp();
    loginAs(MOHAN);
    expect(q.unknownOwner()).toBe(2);
  });

  test("phone storage full while moving: they stay where they were, still never sent", async () => {
    const real = Storage.prototype.setItem;
    const spy = jest.spyOn(Storage.prototype, "setItem").mockImplementation(function (k, v) {
      if (k === "stockbook-offline-legacy") throw new Error("QuotaExceededError");
      return real.call(this, k, v);
    });
    loginAs(OWNER_ADMIN);
    api.post.mockResolvedValue({ data: { id: "N" } });
    await q.flush();
    expect(api.post).not.toHaveBeenCalled();
    expect(q.unknownOwner()).toBe(2);
    expect(JSON.parse(localStorage.getItem(OLD_KEY)).length).toBe(2); // not deleted
    spy.mockRestore();
  });

  test("only a shop admin can see them, save them to a file, and add ONE by an explicit choice", async () => {
    loginAs(MOHAN);
    expect(q.unknownOwner()).toBe(2); // employees: count only
    expect(q.reviewUnknown()).toEqual([]);
    expect(q.exportUnknown()).toBeNull();
    const firstKey = JSON.parse(localStorage.getItem("stockbook-offline-legacy"))[0].key;
    expect(q.adoptUnknown(firstKey)).toBe(false);
    expect(q.discardUnknown(firstKey)).toBe(false);
    expect(q.unknownOwner()).toBe(2);

    loginAs(OWNER_ADMIN);
    const items = q.reviewUnknown();
    expect(items.map((i) => i.body?.medicine_name || i.action.url)).toEqual(["Legacy note", "/logs/L1/urgent"]);
    const file = JSON.parse(q.exportUnknown());
    expect(file.entries.length).toBe(2);
    expect(file.entries[0].had_photo).toBe(true);
    expect(file.entries[0].photo).toBeUndefined();
    expect(q.unknownOwner()).toBe(2); // saving to a file changes nothing

    expect(q.adoptUnknown(items[0].key)).toBe(true);
    expect(q.unknownOwner()).toBe(1); // the other one is still kept aside
    api.post.mockResolvedValue({ data: { id: "N" } });
    expect(await q.flush()).toBe(1);
    expect(api.post.mock.calls[0][1].medicine_name).toBe("Legacy note");
    expect(api.request).not.toHaveBeenCalled(); // the second older entry was not sent

    expect(q.discardUnknown(items[1].key)).toBe(true);
    expect(q.unknownOwner()).toBe(0);
  });
});

describe("13. older app copy running again on this phone (cached page or rollback)", () => {
  test("this version's entries are never where the older app looks", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "New note", client_id: "n1" });
    api.request.mockRejectedValueOnce(offline());
    await q.sendOrKeep("delete", "/logs/L2");
    api.post.mockRejectedValueOnce(refused(400, "no"));
    api.request.mockRejectedValueOnce(offline());
    await q.flush();
    expect(localStorage.getItem(OLD_KEY)).toBeNull();
    expect(q.pending().length + q.failed().length).toBe(2);
  });

  test("after a rollback and upgrade again, entries the older app saved meanwhile are kept aside, not sent", async () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "Mine", client_id: "m1" });
    // the older app ran for a while and saved one of its own (no owner)
    localStorage.setItem(OLD_KEY, JSON.stringify([{ body: { medicine_name: "Saved by old app", client_id: "o9" }, saved_at: "2026-12-15T09:00:00Z" }]));
    restartApp();
    loginAs(RAVI);
    api.post.mockResolvedValue({ data: { id: "N" } });
    expect(await q.flush()).toBe(1);
    expect(api.post.mock.calls.map((c) => c[1].medicine_name)).toEqual(["Mine"]);
    expect(q.unknownOwner()).toBe(1);
  });
});

describe("14. nobody logged in", () => {
  test("an entry saved without a login is kept aside, never given to the next login", async () => {
    loginAs(null);
    q.enqueue({ medicine_name: "Orphan", client_id: "o1" });
    loginAs(MOHAN);
    api.post.mockResolvedValue({ data: { id: "N" } });
    await q.flush();
    expect(api.post).not.toHaveBeenCalled();
    expect(q.unknownOwner()).toBe(1);
  });
});

describe("logout warning", () => {
  test("knows how many of my entries are not sent yet", () => {
    loginAs(RAVI);
    q.enqueue({ medicine_name: "A", client_id: "a" });
    expect(q.mineWaiting()).toBe(1);
    loginAs(MOHAN);
    expect(q.mineWaiting()).toBe(0);
  });
});

test("a change whose answer got lost goes again with the same key", async () => {
  loginAs(RAVI);
  api.request.mockRejectedValueOnce(offline());
  await q.sendOrKeep("put", "/logs/L9/urgent", { urgent: true });
  api.request.mockResolvedValue({ data: { ok: true, already_done: true } });
  await q.flush();
  const keys = api.request.mock.calls.map((c) => c[0].changeKey);
  expect(keys.length).toBe(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(q.pending().length).toBe(0);
});

/* Batch 4.4: two people change the same record, and changes that are sent twice. */
import { IDBFactory, IDBKeyRange } from "fake-indexeddb";
import { settled, seenOf, setConflictBox } from "./conflict";

jest.mock("./savedCopy", () => ({ savedCopyAdapter: (base) => base }));
jest.mock("sonner", () => ({ toast: Object.assign(jest.fn(), { success: jest.fn(), error: jest.fn() }) }));

const both = (...fields) => ({ status: 409, data: { detail: { code: "conflict", record: "Dolo", msg: "m", fields } } });
const qty = { field: "quantity", label: "Quantity", yours: "9", theirs: "5", now: "5" };

describe("what is sent after the choice", () => {
  const form = { method: "put", data: JSON.stringify({ quantity: "9", order_qty: "3" }), seen: { quantity: "2", order_qty: "" } };
  test("mine: the same change, now knowing the newer value", () => {
    expect(settled(form, [qty], "mine")).toEqual({ data: { quantity: "9", order_qty: "3" }, seen: { quantity: "5", order_qty: "", _settled: { quantity: "5" } } });
  });
  test("theirs: the rest of the form is still saved", () => {
    expect(settled(form, [qty], "theirs")).toEqual({ data: { quantity: "5", order_qty: "3" }, seen: { quantity: "5", order_qty: "" } });
  });
  test("theirs: a tick, a single value or a delete is not done", () => {
    expect(settled({ method: "put", data: { quantity: "9" }, seen: { quantity: "2" } }, [qty], "theirs")).toBe(null);
    expect(settled({ method: "delete", data: null, seen: { quantity: "2" } }, [qty], "theirs")).toBe(null);
    expect(settled({ method: "put", data: { supplier_id: "b" }, seen: {} }, [{ field: "ordered_supplier_id", now: "a" }], "theirs")).toBe(null);
  });
  test("seenOf never leaves a field out", () => expect(seenOf({ a: 1 }, "a", "b")).toEqual({ a: 1, b: null }));
});

describe("sending online", () => {
  let api; let sent; let answers;
  beforeEach(() => {
    jest.resetModules();
    localStorage.clear();
    ({ api } = require("./api"));
    sent = []; answers = [];
    api.defaults.adapter = async (config) => {
      sent.push({ method: config.method, url: config.url, data: config.data && JSON.parse(config.data), key: config.headers["X-Stockbook-Change"], seen: config.headers["X-Stockbook-Seen"] && JSON.parse(decodeURIComponent(config.headers["X-Stockbook-Seen"])) });
      const a = answers.shift() || { status: 200, data: { ok: true } };
      if (a === "lost") throw Object.assign(new Error("Network Error"), { config });
      const response = { headers: {}, config, ...a };
      if (a.status >= 400) throw Object.assign(new Error("refused"), { config, response });
      return response;
    };
  });
  const box = (choice) => require("./conflict").setConflictBox((b) => b.resolve(choice));

  test("the answer got lost: sent again with the same key, and told that it is saved", async () => {
    answers = ["lost", { status: 200, data: { ok: true, already_done: true } }];
    const err = await api.post("/credit/entries", { amount: 50 }).catch((e) => e);
    expect(sent).toHaveLength(2);
    expect(sent[0].key).toBeTruthy();
    expect(sent[1].key).toBe(sent[0].key);
    expect(err.savedBefore).toBe(true);
    expect(err.response.data.detail).toMatch(/saved already/i);
  });
  test("pressed twice: one key. Entered again afterwards: another key", async () => {
    await Promise.all([api.post("/credit/entries", { amount: 50 }), api.post("/credit/entries", { amount: 50 })]);
    await api.post("/credit/entries", { amount: 50 });
    expect(sent[1].key).toBe(sent[0].key);
    expect(sent[2].key).not.toBe(sent[0].key);
  });
  test("pressed again after no clear answer: still the same key", async () => {
    const line = jest.spyOn(navigator, "onLine", "get").mockReturnValue(false);
    answers = ["lost"];
    await api.post("/returns", { q: 1 }).catch(() => {});
    line.mockRestore();
    await api.post("/returns", { q: 1 });
    expect(sent[1].key).toBe(sent[0].key);
  });
  test("other parts of the app are left alone", async () => {
    answers = ["lost"];
    await api.post("/backup/now", {}).catch(() => {});
    expect(sent).toHaveLength(1);
    expect(sent[0].key).toBeUndefined();
  });
  test("mine, theirs, and no box on the screen", async () => {
    answers = [both(qty)];
    box("mine");
    await api.put("/logs/1", { quantity: "9" }, { seen: { quantity: "2" } });
    expect(sent[1]).toMatchObject({ data: { quantity: "9" }, seen: { quantity: "5", _settled: { quantity: "5" } } });
    for (const choose of [() => box("theirs"), () => require("./conflict").setConflictBox(null)]) {
      choose(); sent = []; answers = [both(qty)];
      const err = await api.delete("/logs/1", { seen: { quantity: "2" } }).catch((e) => e);
      expect(err.keptTheirs).toBe(true);
      expect(sent).toHaveLength(1);
    }
  });
});

describe("written without internet", () => {
  const RAVI = { id: "u-ravi", name: "Ravi", role: "employee", shop: { id: 1, name: "Garg Medicos" } };
  let q; let api; let calls; let answer;
  beforeEach(() => {
    jest.resetModules();
    localStorage.clear();
    global.structuredClone = global.structuredClone || ((v) => require("v8").deserialize(require("v8").serialize(v)));
    global.indexedDB = new IDBFactory(); global.IDBKeyRange = IDBKeyRange;
    localStorage.setItem("access_token", `h.${btoa(JSON.stringify({ sub: "u-ravi" }))}.s`);
    ({ api } = require("./api"));
    q = require("./offlineQueue");
    calls = [];
    jest.spyOn(api, "request").mockImplementation(async (c) => { calls.push(c); return answer(c); });
    q.setQueueOwner(RAVI);
  });
  afterEach(() => { delete global.indexedDB; });
  const noNet = () => { throw Object.assign(new Error("Network Error"), {}); };
  const refuse = (response) => () => { throw Object.assign(new Error("no"), { response }); };
  const pay = () => q.sendOrKeep("post", "/credit/entries", { customer_id: "c", kind: "got", amount: 50 }, undefined, { about: "Sita", first: true });

  test("money is on the phone before it is sent, and goes once with the same key", async () => {
    let during;
    answer = () => { during = q.pending().length; return noNet(); };
    expect(await pay()).toBe(null);
    expect(during).toBe(1);
    expect(q.myWaiting()).toHaveLength(1);
    answer = () => ({ data: {} });
    expect(await q.flush()).toBe(1);
    expect(await q.flush()).toBe(0);
    expect(calls.map((c) => c.changeKey)).toEqual([calls[0].changeKey, calls[0].changeKey]);
    expect(q.pending()).toHaveLength(0);
  });
  test("sent at once, or refused at once: nothing stays on the phone", async () => {
    answer = () => ({ data: { balance: 1 } });
    expect(await pay()).toEqual({ balance: 1 });
    answer = refuse({ status: 400, data: { detail: "Type the amount" } });
    await expect(pay()).rejects.toThrow();
    expect(q.pending()).toHaveLength(0);
    expect(q.failed()).toHaveLength(0);
  });
  test("a conflict waits for the person, with both values", async () => {
    const edit = () => q.sendOrKeep("put", "/returns/r1", { quantity: "9", mrp: "3" }, undefined, { seen: { quantity: "2", mrp: "" }, first: true });
    for (const [choice, data] of [["mine", { quantity: "9", mrp: "3" }], ["theirs", { quantity: "5", mrp: "3" }]]) {
      answer = noNet;
      await edit();
      answer = refuse(both(qty));
      await q.flush();
      const [f] = q.failed();
      expect(f.both).toEqual([qty]);
      expect(calls[calls.length - 1].askConflict).toBe(false);
      answer = () => ({ data: {} });
      expect(q.settleConflict(f.key, choice)).toBe(true);
      expect(await q.flush()).toBe(1);
      expect(calls[calls.length - 1].data).toEqual(data);
      expect(calls[calls.length - 1].seen.quantity).toBe("5");
      expect(q.failed()).toHaveLength(0);
    }
  });
  test("pressed twice is one payment; the same amount once more afterwards is another", async () => {
    answer = () => ({ data: {} });
    await Promise.all([pay(), pay()]);
    expect(calls).toHaveLength(1);
    await pay();
    expect(calls).toHaveLength(2);
    expect(calls[1].changeKey).not.toBe(calls[0].changeKey);
    answer = noNet;
    await pay(); await pay();
    answer = () => ({ data: {} });
    expect(await q.flush()).toBe(2);
    expect(new Set(calls.map((c) => c.changeKey)).size).toBe(4);
  });
  test("the app was closed before the answer came: the same key goes again", async () => {
    answer = noNet;
    await pay();
    const key = calls[0].changeKey;
    jest.resetModules();
    ({ api } = require("./api"));
    q = require("./offlineQueue");
    calls = [];
    jest.spyOn(api, "request").mockImplementation(async (c) => { calls.push(c); return { data: { ok: true, already_done: true } }; });
    q.setQueueOwner(RAVI);
    expect(await q.flush()).toBe(1);
    expect(calls.map((c) => c.changeKey)).toEqual([key]);
    expect(q.pending()).toHaveLength(0);
  });
  test("older than a year: not sent by itself, only after a person looked", async () => {
    answer = noNet;
    await pay();
    const now = jest.spyOn(Date, "now").mockReturnValue(Date.now() + 366 * 86400 * 1000);
    calls = [];
    answer = () => ({ data: {} });
    expect(await q.flush()).toBe(0);
    expect(calls).toHaveLength(0);
    const [f] = q.failed();
    expect(f.reason).toMatch(/NOT sent/);
    expect(q.retryFailed(f.key)).toBe(true);
    expect(await q.flush()).toBe(1);
    expect(calls[0].checked).toBe(true);
    now.mockRestore();
  });
  test("its number already stands for something else: tried again under a new one", async () => {
    answer = noNet;
    await pay();
    answer = refuse({ status: 409, headers: { "x-stockbook-other-change": "1" }, data: { detail: "NOT saved" } });
    await q.flush();
    const [f] = q.failed();
    answer = () => ({ data: {} });
    q.retryFailed(f.key);
    expect(await q.flush()).toBe(1);
    const last = calls[calls.length - 1];
    expect(last.changeKey).toBeTruthy();
    expect(last.changeKey).not.toBe(calls[0].changeKey);
  });
  test("money: an employee can keep theirs, not decide for their own value", async () => {
    answer = noNet;
    await q.sendOrKeep("put", "/returns/r1", { mrp: "3" }, undefined, { seen: { mrp: "2" }, first: true });
    const b = both({ field: "mrp", label: "MRP", yours: "3", theirs: "5", now: "5" });
    b.data.detail.ask_admin = true;
    answer = refuse(b);
    await q.flush();
    const [f] = q.failed();
    expect(f.ask_admin).toBe(true);
    expect(q.settleConflict(f.key, "mine")).toBe(false);
    expect(q.failed()).toHaveLength(1);
    q.settleConflict(f.key, "theirs");
    expect(q.failed()).toHaveLength(0);
  });
  test("another login never sees, sends or settles it", async () => {
    answer = noNet;
    await pay();
    q.setQueueOwner({ ...RAVI, id: "u-mohan" });
    answer = () => ({ data: {} });
    expect(await q.flush()).toBe(0);
    expect(q.myWaiting()).toHaveLength(0);
    expect(q.settleConflict(q.pending()[0].key, "mine")).toBe(false);
  });
});
afterAll(() => setConflictBox(null));

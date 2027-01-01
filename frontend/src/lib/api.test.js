/* Every request from this app says which way of sending the shortage list it uses, so the server can
 * refuse shortage-list changes from older app copies (see server.py _old_app_shortage_change). */
jest.mock("./savedCopy", () => ({ savedCopyAdapter: (base) => base }));

test("requests carry the sync version and the device id", async () => {
  const { api, SYNC_PROTOCOL } = require("./api");
  expect(SYNC_PROTOCOL).toBe("2");
  let seen = null;
  api.defaults.adapter = async (config) => {
    seen = config.headers;
    return { data: {}, status: 200, statusText: "OK", headers: {}, config };
  };
  await api.post("/logs", { medicine_name: "X" });
  const get = (k) => (typeof seen.get === "function" ? seen.get(k) : seen[k]);
  expect(get("X-Stockbook-Sync")).toBe("2");
  expect(get("X-Device-Id")).toBeTruthy();
});

test("a kept entry goes with its maker's login, whatever login is stored by then", async () => {
  const { api } = require("./api");
  let seen = null;
  api.defaults.adapter = async (config) => { seen = config.headers; return { data: {}, status: 200, statusText: "OK", headers: {}, config }; };
  localStorage.setItem("access_token", "old");
  const going = api.post("/logs", {}, { asLogin: { key: "1:ravi", token: "ravis" } });
  localStorage.setItem("access_token", "mohans");
  await going;
  expect(seen.get("Authorization")).toBe("Bearer ravis");
  expect(seen.get("X-Stockbook-For")).toBe("1:ravi");
  await api.post("/logs", {});
  expect(seen.get("Authorization")).toBe("Bearer mohans");
  expect(seen.get("X-Stockbook-For")).toBeFalsy();
});

test("a late answer about the earlier login never brings its key back", async () => {
  const { api } = require("./api");
  const key = (sub, n) => `h.${btoa(JSON.stringify({ sub, n }))}.s`;
  let answer;
  api.defaults.adapter = (config) => new Promise((r) => { answer = (token) => r({ data: { token }, status: 200, statusText: "OK", headers: {}, config }); });
  const ask = async (then) => { const p = api.get("/auth/me"); await new Promise((r) => setTimeout(r)); then(); await p; };
  localStorage.setItem("access_token", key("ravi", 1));
  await ask(() => { localStorage.setItem("access_token", key("mohan", 1)); answer(key("ravi", 2)); });
  expect(localStorage.getItem("access_token")).toBe(key("mohan", 1));
  await ask(() => answer(key("mohan", 2))); // the same person: the newer key is kept
  expect(localStorage.getItem("access_token")).toBe(key("mohan", 2));
  await ask(() => { localStorage.removeItem("access_token"); answer(key("mohan", 3)); }); // logged out meanwhile
  expect(localStorage.getItem("access_token")).toBeNull();
});

// Changes with their own key may go again (see conflict.test.js); these are about all the others, e.g. a backup
describe("a change without its own key is never sent twice by itself", () => {
  const answer = (config, status, headers = {}, data = "") => Promise.reject(Object.assign(new Error(String(status)), { config, response: { status, headers, data, config } }));
  const ok = (config) => ({ data: { ok: true }, status: 200, statusText: "OK", headers: {}, config });
  const count = (reply) => {
    const { api } = require("./api");
    let n = 0;
    api.defaults.adapter = async (config) => { n += 1; return reply(config, n); };
    return { api, sent: () => n };
  };

  test.each([502, 503, 504])("%s without a word about saving: sent once, and the person is told to check", async (status) => {
    const { NOT_SURE } = require("./api");
    for (const method of ["post", "put", "delete", "patch"]) {
      const { api, sent } = count((config) => answer(config, status));
      const err = await api.request({ method, url: "/rates" }).catch((e) => e);
      expect(sent()).toBe(1);
      expect(err.response.data.detail).toBe(NOT_SURE);
      expect(err.response.status).toBe(status);
    }
  });

  test("no answer at all: sent once, and the person is told to check", async () => {
    const { NOT_SURE } = require("./api");
    const { api, sent } = count((config) => Promise.reject(Object.assign(new Error("Network Error"), { config, code: "ERR_NETWORK" })));
    const err = await api.post("/rates", {}).catch((e) => e);
    expect(sent()).toBe(1);
    expect(err.response.data.detail).toBe(NOT_SURE);
  });

  test("the server's own reason is kept, and the waiting list still sees a missing answer as missing", async () => {
    let { api } = count((config) => answer(config, 502, {}, { detail: "Couldn't send the email." }));
    expect((await api.post("/x").catch((e) => e)).response.data.detail).toBe("Couldn't send the email.");
    ({ api } = count((config) => Promise.reject(Object.assign(new Error("Network Error"), { config }))));
    expect((await api.post("/logs", {}, { noRetry: true }).catch((e) => e)).response).toBeUndefined();
  });

  test("the server says nothing was saved: sent again; reading is always tried again", async () => {
    let { api, sent } = count((config, n) => (n === 1 ? answer(config, 503, { "x-stockbook-not-saved": "1" }) : ok(config)));
    expect((await api.post("/returns", {})).data.ok).toBe(true);
    expect(sent()).toBe(2);
    ({ api, sent } = count((config, n) => (n === 1 ? answer(config, 502) : ok(config))));
    expect((await api.get("/returns")).data.ok).toBe(true);
    expect(sent()).toBe(2);
  });
});

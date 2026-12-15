/* Every request from this app says which way of sending the shortage list it uses, so the server can
 * refuse shortage-list changes from older app copies (see server.py _old_app_shortage_change). */
jest.mock("./savedCopy", () => ({ savedCopyAdapter: (base) => base }));
jest.mock("./master", () => ({ MASTER_TOKEN: "sb_master", isMasterPage: () => false }));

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

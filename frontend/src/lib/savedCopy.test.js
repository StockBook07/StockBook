/* Lists kept on the device: an answer that arrives after the login changed is not kept for the next one. */
import { savedCopyAdapter, clearSavedCopies } from "./savedCopy";

test("a late answer of the last login is not kept", async () => {
  const waiting = [];
  const ask = savedCopyAdapter((config) => new Promise((resolve, reject) => waiting.push({ config, resolve, reject })), { getUri: (c) => c.url });
  const first = ask({ url: "/medicines" });
  await clearSavedCopies();
  waiting[0].resolve({ status: 200, data: ["SECRET OF SHOP A"] });
  await first;
  const second = ask({ url: "/medicines" });
  await new Promise((r) => setTimeout(r, 0));
  waiting[1].reject(new Error("no internet"));
  await expect(second).rejects.toThrow("no internet"); // nothing saved to show instead
});

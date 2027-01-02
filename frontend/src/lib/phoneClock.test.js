let serverSaid, shopDay;
beforeEach(() => { localStorage.clear(); jest.resetModules(); ({ serverSaid, shopDay } = require("./phoneClock")); });
afterEach(() => jest.useRealTimers());
const at = (t) => { jest.useFakeTimers(); jest.setSystemTime(new Date(t)); };

test("the day changes at midnight in India", () => {
  at("2026-12-31T18:29:59Z"); expect(shopDay()).toBe("2026-12-31");
  at("2026-12-31T18:30:00Z"); expect(shopDay()).toBe("2027-01-01");
});

test("a phone clock that is two days ahead does not change the shop's day", () => {
  at("2027-01-03T10:00:00Z");
  serverSaid("Fri, 01 Jan 2027 10:00:00 GMT");
  expect(shopDay()).toBe("2027-01-01");
});

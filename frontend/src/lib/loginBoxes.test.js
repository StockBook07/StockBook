import { typed, wrong, allFine } from "./loginBoxes";

test("the number box keeps only digits", () => {
  expect(typed("mobile", "+91 98765-43210")).toBe("9876543210");
  expect(typed("mobile", "098765 43210")).toBe("9876543210");
  expect(typed("mobile", "ravi@x.com")).toBe("");
  expect(typed("mobile", "9198765432")).toBe("9198765432"); // a real number that starts with 91
  expect(typed("username", "ravi1")).toBe("ravi1");
});

test("each box refuses what belongs in another", () => {
  const good = { person: "Raj Sharma", shop: "Garg Medicos 2", mobile: "9876543210", email: "raj@x.com", username: "raj.s1", password: "abc123" };
  Object.entries(good).forEach(([k, v]) => expect(wrong(k, v)).toBe(""));
  expect(wrong("person", "राज शर्मा")).toBe("");
  ["person", "shop", "username"].forEach((k) => ["9876543210", "raj@x.com", ""].forEach((v) => expect(wrong(k, v)).not.toBe("")));
  ["mobile", "email"].forEach((k) => ["Raj", "raj1", ""].forEach((v) => expect(wrong(k, v)).not.toBe("")));
  expect(wrong("email", "9876543210")).not.toBe("");
  expect(wrong("mobile", "1234567890")).not.toBe("");
  expect(wrong("username", "Admin")).not.toBe("");
  expect(allFine([["mobile", "9876543210"], ["username", "x"]])).toBe(false);
});

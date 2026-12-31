// The boxes of a login: each one takes only its own kind of thing (the server checks the same again, shops.py).
const letters = /\p{L}/u;

/** What stays in the box while typing: the number box keeps digits only, "+91 98765 43210" becomes 9876543210. */
export function typed(kind, value) {
  if (kind !== "mobile") return value;
  let d = value.replace(/\D/g, "");
  if (d.length > 10 && d.startsWith("91")) d = d.slice(2);
  else if (d.length > 10 && d.startsWith("0")) d = d.slice(1);
  return d.slice(0, 10);
}

const CHECKS = {
  person: (v) => (v.length < 2 || /[\d@]/.test(v) || !letters.test(v) ? "Write a name in letters only, no number or email." : ""),
  shop: (v) => (v.length < 2 || v.includes("@") || !letters.test(v) ? "Write the shop's name here, not a number or email." : ""),
  mobile: (v) => (/^[6-9]\d{9}$/.test(v) ? "" : "Write a 10-digit mobile number."),
  email: (v) => (/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v) ? "" : "Write a full email address, like name@gmail.com."),
  username: (v) => (/^\d+$/.test(v) ? "This box is for a username, not a number."
    : v.includes("@") ? "This box is for a username, not an email."
      : v.toLowerCase() === "admin" ? "Please choose another username."
        : /^[a-z][a-z0-9._]{2,29}$/i.test(v) ? "" : "Use 3 to 30 letters or numbers, starting with a letter, no spaces."),
  password: (v) => (v.length >= 6 ? "" : "The password needs at least 6 letters or numbers."),
};

/** What is wrong with this box ("" = fine). */
export const wrong = (kind, value) => CHECKS[kind](kind === "password" ? value : (value || "").trim());

/** true when every [kind, value] is fine. */
export const allFine = (pairs) => pairs.every(([k, v]) => !wrong(k, v));

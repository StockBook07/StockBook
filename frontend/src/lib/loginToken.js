// Whose login key is this? The key itself says it (shop and person); only the server can check that it is genuine.
const OWNERS_SHOP = 1; // keys of the owner's shop don't name a shop (see server.py create_access_token)

/** "<shop id>:<user id>", or null when it can't be read. */
export function whoseToken(token) {
  try {
    const p = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return p.sub ? `${p.shop || OWNERS_SHOP}:${p.sub}` : null;
  } catch { return null; }
}

/** Replace the stored login key by a newer one of the SAME person. An answer that arrives after the login changed
 *  must never bring the earlier person's key back. */
export function renewToken(fresh, askedWith) {
  const now = localStorage.getItem("access_token");
  const mine = now === askedWith || (whoseToken(fresh) && whoseToken(fresh) === whoseToken(now));
  if (fresh && mine) localStorage.setItem("access_token", fresh);
}

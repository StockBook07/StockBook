// What time was it really? A phone's clock can be wrong. Whenever the server answers, its time (the "Date" line of
// the answer) is noted next to the phone's own clock. An entry written later without internet carries both, so the
// server can work out the true time (see backend/entry_times.py).
const KEY = "stockbook-server-time";
const EVERY_MS = 60 * 1000; // no need to write it down more often than this

let last = null; // { server, phone } as ISO text
try { last = JSON.parse(localStorage.getItem(KEY) || "null"); } catch { /* start without */ }

/** Called with the "Date" line of every fresh answer from the server. */
export function serverSaid(dateLine) {
  const server = Date.parse(dateLine || "");
  if (!Number.isFinite(server)) return;
  const phone = Date.now();
  if (last) {
    const before = Date.parse(last.server);
    if (server < before) return; // an older answer arriving late (or a stored one)
    const jumped = Math.abs((phone - Date.parse(last.phone)) - (server - before)) > 5000; // the phone's clock was changed
    if (!jumped && server - before < EVERY_MS) return;
  }
  last = { server: new Date(server).toISOString(), phone: new Date(phone).toISOString() };
  try { localStorage.setItem(KEY, JSON.stringify(last)); } catch { /* phone full: kept while the app is open */ }
}

/** The shop's day now (India), by the server's clock where it is known: for money written without internet. */
export function shopDay() {
  const off = last?.server && last?.phone ? Date.parse(last.server) - Date.parse(last.phone) : 0;
  return new Date(Date.now() + off + 330 * 60 * 1000).toISOString().slice(0, 10);
}

/** The times that go with an entry written now. */
export function writtenNow() {
  const t = { noted_at: new Date().toISOString() };
  if (last?.server && last?.phone) { t.seen_server = last.server; t.seen_phone = last.phone; }
  return t;
}

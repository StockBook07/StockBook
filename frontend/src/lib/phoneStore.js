// The phone's own database (IndexedDB), next to the waiting list in localStorage (offlineQueue.js). It holds:
// - a second copy of every entry until the server has it. The browser writes localStorage to the disk only some seconds
//   later, so an app closed right after "saved" could lose the entry; this copy is on the disk at once ("strict").
//   Entries missing from the list are put back from here when the app opens;
// - the photos, for which localStorage has too little room;
// - a mark for every entry that was sent or removed ({ key, gone }). It is written in the same step that deletes the
//   copy, and a copy never replaces it: a slow write that finishes later, or a list on the disk that still has the
//   entry, can't bring it back.
// Nothing is reported as kept before it has been written and read back.
const DB = "stockbook-offline";
const ENTRIES = "entries";
const PHOTOS = "photos";

let opening = null;
function open() {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("no database on this phone"));
  if (!opening) {
    opening = new Promise((resolve, reject) => {
      const r = indexedDB.open(DB, 1);
      r.onupgradeneeded = () => [ENTRIES, PHOTOS].forEach((s) => r.result.createObjectStore(s, { keyPath: "key" }));
      r.onsuccess = () => {
        const db = r.result;
        db.onversionchange = () => { db.close(); opening = null; };
        db.onclose = () => { opening = null; };
        resolve(db);
      };
      r.onerror = () => reject(r.error);
      r.onblocked = () => reject(new Error("blocked"));
    });
    opening.catch(() => { opening = null; });
  }
  return opening;
}

/** One piece of work, all of it or nothing; finishes only when the phone says it is on the disk. */
async function work(stores, mode, fn) {
  const db = await open();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(stores, mode, { durability: "strict" });
    const req = fn(tx);
    tx.oncomplete = () => resolve(req && req.result);
    tx.onerror = () => reject(tx.error);
    tx.onabort = () => reject(tx.error || new Error("not written")); // phone storage full ends up here
  });
}

/** A phone database that hangs must not hold up noting an entry. */
const inTime = (promise, ms) => {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error("phone storage too slow")), ms); });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
};
const orElse = (other) => () => other;

const bytesOf = (blob) => (blob.arrayBuffer ? blob.arrayBuffer() : new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(r.result);
  r.onerror = () => reject(r.error);
  r.readAsArrayBuffer(blob);
}));

/** Do this unless the entry is marked as gone, in the same transaction. */
const unlessGone = (tx, key, fn) => {
  const r = tx.objectStore(ENTRIES).get(key);
  r.onsuccess = () => { if (!r.result?.gone) fn(); };
};

export const phoneDatabase = {
  /** Keep (or replace) the second copy of these entries: all of them or none. */
  putEntries: (list) => work(ENTRIES, "readwrite", (tx) => {
    list.forEach((entry) => unlessGone(tx, entry.key, () => tx.objectStore(ENTRIES).put({ key: entry.key, entry })));
  }).then(() => true),
  /** Everything there: { key, entry } or, for one that was sent or removed, { key, gone: when }. */
  entries: () => (typeof indexedDB === "undefined" ? Promise.resolve([]) // nothing can ever have been kept here
    : work(ENTRIES, "readonly", (tx) => tx.objectStore(ENTRIES).getAll())),
  async putPhoto(key, blob) {
    const bytes = await bytesOf(blob);
    if (!bytes.byteLength) return false;
    await work([ENTRIES, PHOTOS], "readwrite", (tx) => {
      unlessGone(tx, key, () => tx.objectStore(PHOTOS).put({ key, bytes, type: blob.type || "image/jpeg" }));
    });
    const back = await work(PHOTOS, "readonly", (tx) => tx.objectStore(PHOTOS).get(key));
    return !!back && back.bytes.byteLength === bytes.byteLength;
  },
  async photo(key) {
    const r = await work(PHOTOS, "readonly", (tx) => tx.objectStore(PHOTOS).get(key));
    return r ? new Blob([r.bytes], { type: r.type }) : null;
  },
  /** Forget an entry and its photo together, and remember that it is gone. */
  remove: (key) => work([ENTRIES, PHOTOS], "readwrite", (tx) => {
    tx.objectStore(ENTRIES).put({ key, gone: Date.now() });
    tx.objectStore(PHOTOS).delete(key);
  }).then(() => true),
  /** Marks nobody needs any more. */
  dropMarks: (keys) => work(ENTRIES, "readwrite", (tx) => { keys.forEach((key) => tx.objectStore(ENTRIES).delete(key)); }).then(() => true),
};

let store = phoneDatabase;
// Every answer below comes only after the phone said the work is finished on the disk; false (null) = it failed or took
// too long, so nothing may be promised. It may still finish later.
export const phone = {
  putEntries: (list) => inTime(store.putEntries(list), 3000).catch(orElse(false)),
  entries: () => inTime(store.entries(), 5000).catch(orElse(null)),
  putPhoto: (key, blob) => inTime(store.putPhoto(key, blob), 10000).catch(orElse(false)),
  /** The photo; null when it isn't there. Throws when the phone's database can't be read just now. */
  photo: (key) => inTime(store.photo(key), 10000),
  remove: (key) => inTime(store.remove(key), 3000).catch(orElse(false)),
  dropMarks: (keys) => inTime(store.dropMarks(keys), 3000).catch(orElse(false)),
};
/** Tests: use another store. */
export function setPhoneStore(other) { store = other || phoneDatabase; }

// Photos of entries that aren't on the server yet, kept in the phone's own database (IndexedDB), which has far more
// room than localStorage. Each photo is kept together with its entry, so if the waiting list is ever damaged or the
// app was closed half-way, the entry can be put back from here (see restoreFromPhotos in offlineQueue.js).
// Nothing is reported as saved before it has been written and read back.
const DB = "stockbook-offline-photos";
const STORE = "photos";

let opening = null;
function open() {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("no database on this phone"));
  if (!opening) {
    opening = new Promise((resolve, reject) => {
      const r = indexedDB.open(DB, 1);
      r.onupgradeneeded = () => { r.result.createObjectStore(STORE, { keyPath: "key" }); };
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

/** One piece of work; finishes only when the phone says it is written ("strict": also on the disk). */
async function work(mode, fn) {
  const db = await open();
  return new Promise((resolve, reject) => {
    let tx;
    try { tx = db.transaction(STORE, mode, { durability: "strict" }); } catch { tx = db.transaction(STORE, mode); }
    const req = fn(tx.objectStore(STORE));
    tx.oncomplete = () => resolve(req.result);
    tx.onerror = () => reject(tx.error || req.error);
    tx.onabort = () => reject(tx.error || new Error("not written")); // phone storage full ends up here
  });
}

const bytesOf = (blob) => (blob.arrayBuffer ? blob.arrayBuffer() : new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(r.result);
  r.onerror = () => reject(r.error);
  r.readAsArrayBuffer(blob);
}));

const phoneDatabase = {
  /** Keep a photo with its entry. True only when it was read back complete. */
  async put(key, blob, entry) {
    try {
      const bytes = await bytesOf(blob);
      if (!bytes.byteLength) return false;
      await work("readwrite", (s) => s.put({ key, bytes, type: blob.type || "image/jpeg", entry, at: Date.now() }));
      const back = await work("readonly", (s) => s.get(key));
      return !!back && back.bytes.byteLength === bytes.byteLength;
    } catch { return false; }
  },
  /** The photo; null when it isn't there. Throws when the phone's database can't be read just now. */
  async get(key) {
    const r = await work("readonly", (s) => s.get(key));
    return r ? new Blob([r.bytes], { type: r.type }) : null;
  },
  async remove(key) {
    try { await work("readwrite", (s) => s.delete(key)); return true; } catch { return false; }
  },
  /** Every kept photo's entry, without the photos themselves. */
  async entries() {
    try {
      const all = [];
      const db = await open();
      await new Promise((resolve, reject) => {
        const r = db.transaction(STORE, "readonly").objectStore(STORE).openCursor();
        r.onsuccess = () => {
          const c = r.result;
          if (!c) { resolve(); return; }
          all.push({ key: c.value.key, entry: c.value.entry, at: c.value.at });
          c.continue();
        };
        r.onerror = () => reject(r.error);
      });
      return all;
    } catch { return []; }
  },
};

let store = phoneDatabase;
export const photos = {
  put: (...a) => store.put(...a),
  get: (...a) => store.get(...a),
  remove: (...a) => store.remove(...a),
  entries: () => store.entries(),
};
/** Tests: use another store. */
export function setPhotoStore(other) { store = other || phoneDatabase; }

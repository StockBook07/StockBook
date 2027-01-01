// Challan photos waiting on this phone (their own IndexedDB, apart from the offline entries in phoneStore.js):
// - list:   one light line per challan, for the Pending list: { id, owner, at, status, tries, supplier, count, doubts, started, thumb };
// - photos: the photo itself, until it has been read;
// - work:   what was read ({ out }) and what the admin changed so far ({ draft }).
const DB = "stockbook-challans";
const LIST = "list", PHOTOS = "photos", WORK = "work", ALL = [LIST, PHOTOS, WORK];

let opening = null;
function open() {
  if (typeof indexedDB === "undefined") return Promise.reject(new Error("no database on this phone"));
  if (!opening) {
    opening = new Promise((resolve, reject) => {
      const r = indexedDB.open(DB, 1);
      r.onupgradeneeded = () => ALL.forEach((s) => r.result.createObjectStore(s, { keyPath: "id" }));
      r.onsuccess = () => {
        const db = r.result;
        db.onversionchange = () => { db.close(); opening = null; };
        db.onclose = () => { opening = null; };
        resolve(db);
      };
      r.onerror = () => reject(r.error);
    });
    opening.catch(() => { opening = null; });
  }
  return opening;
}

/** One piece of work, all of it or nothing; finishes only when it is on the disk. */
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

export const bytesOf = (blob) => (blob.arrayBuffer ? blob.arrayBuffer() : new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(r.result); r.onerror = () => reject(r.error);
  r.readAsArrayBuffer(blob);
}));

/** Change a challan only if it is still there: one removed meanwhile (also in another tab) never comes back. */
const ifThere = (tx, id, fn) => {
  const r = tx.objectStore(LIST).get(id);
  r.onsuccess = () => { if (r.result) fn(r.result); };
  return r;
};

export const challanStore = {
  list: () => work(LIST, "readonly", (tx) => tx.objectStore(LIST).getAll()),
  one: (id) => work(LIST, "readonly", (tx) => tx.objectStore(LIST).get(id)),
  async add(line, blob) {
    const bytes = await bytesOf(blob);
    if (!bytes.byteLength) throw new Error("photo");
    await work([LIST, PHOTOS], "readwrite", (tx) => {
      tx.objectStore(LIST).put(line);
      tx.objectStore(PHOTOS).put({ id: line.id, bytes, type: blob.type || "image/jpeg" });
    });
  },
  change: (id, patch) => work(LIST, "readwrite", (tx) => ifThere(tx, id, (line) => tx.objectStore(LIST).put({ ...line, ...patch }))),
  /** Read: keep the result and let go of the photo (the result has its own, turned the right way up). */
  done: (id, patch, out) => work(ALL, "readwrite", (tx) => ifThere(tx, id, (line) => {
    tx.objectStore(LIST).put({ ...line, ...patch });
    tx.objectStore(WORK).put({ id, out });
    tx.objectStore(PHOTOS).delete(id);
  })),
  draft: (id, draft, patch) => work([LIST, WORK], "readwrite", (tx) => ifThere(tx, id, (line) => {
    tx.objectStore(LIST).put({ ...line, ...patch });
    const w = tx.objectStore(WORK).get(id);
    w.onsuccess = () => tx.objectStore(WORK).put({ ...(w.result || { id }), draft });
  })),
  work: (id) => work(WORK, "readonly", (tx) => tx.objectStore(WORK).get(id)),
  async photo(id) {
    const r = await work(PHOTOS, "readonly", (tx) => tx.objectStore(PHOTOS).get(id));
    return r ? new Blob([r.bytes], { type: r.type }) : null;
  },
  remove: (id) => work(ALL, "readwrite", (tx) => { ALL.forEach((s) => tx.objectStore(s).delete(id)); }),
};

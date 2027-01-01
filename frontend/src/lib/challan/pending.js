// Pending challans: photos wait on this phone, are read one after another behind whatever page is open, and stay in
// the Pending list until the admin saves or removes them. Closing the app loses nothing: reading goes on at the next start.
import { useSyncExternalStore } from "react";
import { notify } from "../device";
import { readChallanPhoto, stopReading } from "./readPhoto";
import { challanStore as store } from "./store";

const MAX_TRIES = 3; // a photo that closes the app each time must not be tried for ever
const REMIND = "stockbook-challan-reminder";

let owner = "";      // "<shop id>:<user id>": another login on this phone doesn't see these
let view = { list: [], now: null, done: 0, loaded: false }; // now: { id, step, part } while a photo is being read
let running = false, again = false;
const heard = new Set(), finished = new Set();
const show = (patch) => { view = { ...view, ...patch }; heard.forEach((f) => f()); };
const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

export const useChallans = () => useSyncExternalStore((f) => { heard.add(f); return () => heard.delete(f); }, () => view);
/** Called with what to tell when a batch is read. */
export const onChallansRead = (f) => { finished.add(f); return () => finished.delete(f); };
/** Read (or couldn't be read): waits for the admin. */
export const needsCheck = (c) => c.status !== "waiting";

async function refresh() {
  const mine = owner;
  const all = await store.list().catch(() => []);
  if (mine !== owner) return;
  show({ list: mine ? all.filter((c) => c.owner === mine).sort((a, b) => a.at - b.at || (a.id < b.id ? -1 : 1)) : [], loaded: true });
  remind();
}

/** The Android app shows these in the morning even when Stockbook is closed: from tomorrow, until the list is empty. */
function remind() {
  const app = window.StockbookAndroid;
  if (!owner || !app?.setMorningNotes) return;
  const left = view.list;
  const plan = left.length ? `${left.length}:${left[0].at}:${new Date().toDateString()}` : "";
  try {
    if ((localStorage.getItem(REMIND) || "") === plan) return;
    const two = (n) => String(n).padStart(2, "0");
    const notes = plan ? Array.from({ length: 30 }, (_, i) => {
      const d = new Date(); d.setDate(d.getDate() + i + 1);
      return { date: `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`, title: `${plural(left.length, "challan")} still pending`,
        text: `Waiting since ${new Date(left[0].at).toLocaleDateString("en-IN", { day: "numeric", month: "short" })}. Open Stockbook to check and save.` };
    }) : [];
    app.setMorningNotes(JSON.stringify(notes), 10, 0);
    localStorage.setItem(REMIND, plan);
  } catch { /* an older app, or no storage */ }
}

/** Who is logged in (null = nobody, or not an admin). Goes on with photos that were not read yet. */
export function startChallans(user) {
  const key = user ? `${user.shop?.id ?? ""}:${user.id}` : "";
  if (key === owner) return;
  owner = key;
  show({ list: [], now: null, done: 0, loaded: false });
  stopReading();
  if (key) refresh().then(run);
}
if (typeof window !== "undefined") window.addEventListener("online", () => run());

/** Keep these photos and start reading. Answers how many were kept: fewer than given = the phone is full. */
export async function addChallans(files) {
  let kept = 0;
  const at = Date.now();
  navigator.storage?.persist?.()?.catch?.(() => {});
  for (const f of files) {
    try {
      await store.add({ id: `${at}-${String(kept).padStart(3, "0")}-${Math.random().toString(36).slice(2, 7)}`, owner, at: at + kept, status: "waiting", tries: 0 }, f);
      kept++;
    } catch { break; }
  }
  await refresh();
  run();
  return kept;
}

async function run() {
  if (running) { again = true; return; }
  if (!owner) return;
  running = true;
  try {
    // Two tabs on a computer: only one reads, the other finds nothing left to do
    if (navigator.locks?.request) await navigator.locks.request("stockbook-challans", readAll);
    else await readAll();
  } catch { /* the phone's database: tried again at the next start */ } finally {
    running = false;
    show({ now: null, done: 0 });
  }
  if (again) { again = false; run(); }
}

async function readAll() {
  const mine = owner, read = [];
  for (;;) {
    again = false;
    await refresh();
    const next = view.list.find((c) => c.status === "waiting");
    if (!next || owner !== mine) break;
    if (next.tries >= MAX_TRIES) { await store.change(next.id, { status: "failed" }); continue; }
    await store.change(next.id, { tries: next.tries + 1 });
    show({ now: { id: next.id, step: "ready", part: 0 } });
    try {
      const photo = await store.photo(next.id);
      if (!photo) { await store.change(next.id, { status: "failed" }); continue; }
      const { thumb, ...out } = await readChallanPhoto(photo, (s) => owner === mine && show({ now: { id: next.id, step: s.step, part: s.part } }));
      const line = { status: "ready", supplier: out.supplier || "", count: out.items.length, doubts: out.items.filter((i) => i.check.length).length, thumb: thumb || "" };
      await store.done(next.id, line, out);
      read.push(line);
      if (owner === mine) show({ done: read.length });
    } catch (err) {
      if (err.message === "stopped") { await store.change(next.id, { tries: next.tries }); continue; } // removed, or logged out
      if (err.message === "download") { await store.change(next.id, { tries: next.tries }); break; }   // no internet: goes on when it is back
      await store.change(next.id, { status: "failed" });
      read.push({ count: 0, doubts: 0 });
    }
  }
  if (owner !== mine || !read.length) return;
  const meds = read.reduce((s, r) => s + r.count, 0), doubts = read.reduce((s, r) => s + r.doubts, 0);
  const said = { title: `${plural(read.length, "challan is", "challans are")} ready to check`,
    text: `${plural(meds, "medicine")} read${doubts ? `, ${doubts} need${doubts === 1 ? "s" : ""} a closer look` : ""}. Nothing is saved yet.` };
  notify(said.title, said.text);
  finished.forEach((f) => f(said));
}

/** What was read and what was changed so far; for a photo that couldn't be read, the photo to type from. */
export async function openChallan(id) {
  const line = await store.one(id);
  if (!line) return null;
  const w = (await store.work(id)) || { id };
  if (w.out) return w;
  const blob = await store.photo(id);
  const photo = blob ? await new Promise((resolve) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result); r.onerror = () => resolve("");
    r.readAsDataURL(blob);
  }) : "";
  return { ...w, out: { supplier: "", otherNames: [], items: [], found: false, photo } };
}
export const stillPending = async (id) => !!(await store.one(id));
export const keepDraft = async (id, draft, supplier) => { await store.draft(id, draft, { started: true, ...(supplier ? { supplier } : {}) }); await refresh(); };
export async function readAgain(id) { await store.change(id, { status: "waiting", tries: 0 }); await refresh(); run(); }
export async function removeChallan(id) {
  const reading = view.now?.id === id;
  await store.remove(id);
  if (reading) stopReading();
  await refresh();
}

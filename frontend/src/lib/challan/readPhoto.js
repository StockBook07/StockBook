import { parseChallan } from "./challanParse";

const LONG_SIDE = 2600; // enough for small print, and light enough for a phone's memory

async function openPhoto(file) {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i); i.onerror = () => reject(new Error("photo")); i.src = url;
    });
    const k = Math.min(1, LONG_SIDE / Math.max(img.naturalWidth, img.naturalHeight));
    const c = document.createElement("canvas");
    c.width = Math.round(img.naturalWidth * k); c.height = Math.round(img.naturalHeight * k);
    c.getContext("2d", { willReadFrequently: true }).drawImage(img, 0, 0, c.width, c.height);
    return c;
  } finally { URL.revokeObjectURL(url); }
}

/** The photo turned the right way up (quarter turns, clockwise). */
function turnCanvas(c, q) {
  if (!q) return c;
  const out = document.createElement("canvas");
  out.width = q % 2 ? c.height : c.width; out.height = q % 2 ? c.width : c.height;
  const x = out.getContext("2d");
  x.translate(out.width / 2, out.height / 2); x.rotate((q * Math.PI) / 2);
  x.drawImage(c, -c.width / 2, -c.height / 2);
  return out;
}

/** The place on the challan a line came from (its name and its MRP side by side), to compare with what was read. */
function strip(photo, it) {
  const h = it.box.h, pad = h * 0.35;
  const parts = [it.nameBox, it.box.w ? { l: it.box.x - it.box.w / 2, r: it.box.x + it.box.w / 2, t: it.box.y - h / 2, b: it.box.y + h / 2 } : null].filter(Boolean)
    .map((b) => ({ x: Math.max(0, b.l - pad), y: Math.max(0, b.t - pad), w: b.r - b.l + 2 * pad, h: b.b - b.t + 2 * pad }));
  if (!parts.length) return "";
  const c = document.createElement("canvas"), gap = 16;
  c.width = Math.ceil(parts.reduce((s, p) => s + p.w, gap * (parts.length - 1))); c.height = Math.ceil(Math.max(...parts.map((p) => p.h)));
  const g = c.getContext("2d");
  g.fillStyle = "#fff"; g.fillRect(0, 0, c.width, c.height);
  let x = 0;
  for (const p of parts) { g.drawImage(photo, p.x, p.y, p.w, p.h, x, (c.height - p.h) / 2, p.w, p.h); x += p.w + gap; }
  return c.toDataURL("image/jpeg", 0.8);
}

/** A small picture of the photo for the Pending list. */
function thumbOf(photo) {
  const k = 120 / photo.width, c = document.createElement("canvas");
  c.width = 120; c.height = Math.max(1, Math.round(Math.min(photo.height * k, 160)));
  c.getContext("2d").drawImage(photo, 0, 0, 120, Math.round(photo.height * k));
  return c.toDataURL("image/jpeg", 0.7);
}

let worker = null, resting = null;

/** Reads a challan photo on this phone. onStep({ step: "ready" | "read", part: 0-1 }).
 *  -> { supplier, items (each with `strip`, a small picture of its line), found, photo: picture address, thumb: a small one } */
export async function readChallanPhoto(file, onStep, base = "/static/ocr/") {
  const canvas = await openPhoto(file);
  const { data, width, height } = canvas.getContext("2d", { willReadFrequently: true }).getImageData(0, 0, canvas.width, canvas.height);
  clearTimeout(resting);
  worker = worker || new Worker(new URL("./challan.worker.js", import.meta.url));
  const w = worker;
  const out = await new Promise((resolve, reject) => {
    w.onmessage = ({ data: m }) => {
      if (m.step === "done") resolve(m);
      else if (m.step === "failed") reject(new Error(m.why));
      else onStep(m);
    };
    w.onerror = () => { stopReading(); reject(new Error("read")); };
    stopNow = () => reject(new Error("stopped"));
    w.postMessage({ base: new URL(base, window.location.href).href, photo: { data, width, height } }, [data.buffer]);
  });
  resting = setTimeout(stopReading, 60000); // gives the phone its memory back
  const photo = turnCanvas(canvas, out.turned);
  const parsed = parseChallan(out.words);
  return { ...parsed, items: parsed.items.map((it) => ({ ...it, strip: strip(photo, it) })), photo: photo.toDataURL("image/jpeg", 0.75), thumb: thumbOf(photo) };
}

let stopNow = null;
/** Stop reading (the challan was removed, or someone else logged in). */
export function stopReading() {
  clearTimeout(resting);
  worker?.terminate(); worker = null;
  stopNow?.(); stopNow = null;
}

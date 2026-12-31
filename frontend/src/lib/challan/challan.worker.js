/* Reads a challan photo away from the screen's own work, so the app stays quick. Everything stays on this phone:
 * the reader itself comes from Stockbook's server once (/static/ocr) and is kept for the next time. */
import { readText } from "./textReader";

/* eslint-disable no-restricted-globals */
let ready = null;

async function getFile(url, onBytes) {
  const res = await fetch(url);
  if (!res.ok) throw new Error("download");
  if (!res.body) return new Uint8Array(await res.arrayBuffer());
  const parts = [], reader = res.body.getReader();
  let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); n += value.length; onBytes(value.length);
  }
  const out = new Uint8Array(n);
  let at = 0;
  for (const p of parts) { out.set(p, at); at += p.length; }
  return out;
}

const SIZE = 27.5e6; // all the files together
async function getReady(base) {
  let got = 0;
  const step = (n) => { got += n; self.postMessage({ step: "ready", part: Math.min(1, got / SIZE) }); };
  const [wasm, findFile, readFile, lettersFile] = await Promise.all(
    ["ort-1.31.1.wasm", "find-v5.onnx", "read-en-v5.onnx", "letters-en-v5.txt"].map((f) => getFile(base + f, step)));
  self.importScripts(`${base}ort-1.31.1.js`);
  const ort = self.ort;
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.wasmPaths = { mjs: `${base}ort-run-1.31.1.js` };
  ort.env.wasm.wasmBinary = wasm;
  const opts = { executionProviders: ["wasm"] };
  const find = await ort.InferenceSession.create(findFile, opts);
  const read = await ort.InferenceSession.create(readFile, opts);
  const letters = [...new TextDecoder().decode(lettersFile).replace(/\r/g, "").replace(/\n$/, "").split("\n"), " "];
  return { ort, find, read, letters };
}

self.onmessage = async ({ data }) => {
  try {
    ready = ready || getReady(data.base);
    const models = await ready;
    self.postMessage({ step: "read", part: 0 });
    const { turned, words } = await readText(data.photo, models, (part) => self.postMessage({ step: "read", part }));
    self.postMessage({ step: "done", turned, words });
  } catch (err) {
    ready = null;
    self.postMessage({ step: "failed", why: err?.message === "download" || err?.name === "TypeError" ? "download" : "read" });
  }
};

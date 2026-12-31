/* Reads printed text in a photo, on the phone itself (nothing is sent anywhere).
 * Two small models of PaddleOCR (Apache 2.0, see public/static/ocr/README.txt): one finds the pieces of text,
 * the other reads each piece. Pictures here are { data: RGBA bytes, width, height }.
 * No browser things in this file, so the tests can run it too. */

const MEAN = [0.485, 0.456, 0.406];
const STD = [0.229, 0.224, 0.225];
const FIND_SIDE = 1600;   // the photo's long side while looking for text
const LINE_H = 48;        // the height the reading model wants
const MAX_LINE_W = 1600;

/** Smaller (or the same) picture; each new pixel is the average of the old ones it covers. */
export function resize(img, w, h) {
  if (w === img.width && h === img.height) return img;
  const { data, width: W, height: H } = img;
  const out = new Uint8ClampedArray(w * h * 4);
  const sx = W / w, sy = H / h;
  for (let y = 0; y < h; y++) {
    const y0 = Math.floor(y * sy), y1 = Math.max(y0 + 1, Math.min(H, Math.round((y + 1) * sy)));
    for (let x = 0; x < w; x++) {
      const x0 = Math.floor(x * sx), x1 = Math.max(x0 + 1, Math.min(W, Math.round((x + 1) * sx)));
      let r = 0, g = 0, b = 0, n = 0;
      for (let yy = y0; yy < y1; yy++) {
        for (let xx = x0, i = (yy * W + x0) * 4; xx < x1; xx++, i += 4) { r += data[i]; g += data[i + 1]; b += data[i + 2]; n++; }
      }
      const o = (y * w + x) * 4;
      out[o] = r / n; out[o + 1] = g / n; out[o + 2] = b / n; out[o + 3] = 255;
    }
  }
  return { data: out, width: w, height: h };
}

/** Turned clockwise by quarter turns (0-3). */
export function turn(img, quarters) {
  const q = ((quarters % 4) + 4) % 4;
  if (!q) return img;
  const { data, width: W, height: H } = img;
  const from = new Uint32Array(data.buffer, data.byteOffset, W * H);
  const out = new Uint32Array(W * H);
  const w = q === 2 ? W : H, h = q === 2 ? H : W;
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const nx = q === 1 ? H - 1 - y : q === 2 ? W - 1 - x : y;
      const ny = q === 1 ? x : q === 2 ? H - 1 - y : W - 1 - x;
      out[ny * w + nx] = from[y * W + x];
    }
  }
  return { data: new Uint8ClampedArray(out.buffer), width: w, height: h };
}

function hull(points) {
  const p = points.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const cross = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const half = (list) => {
    const s = [];
    for (const q of list) {
      while (s.length > 1 && cross(s[s.length - 2], s[s.length - 1], q) <= 0) s.pop();
      s.push(q);
    }
    s.pop();
    return s;
  };
  return p.length < 3 ? p : [...half(p), ...half([...p].reverse())];
}

/** The smallest (tilted) rectangle around the points: centre, long direction ux,uy, length and height. */
export function smallestBox(points) {
  const h = hull(points);
  let best = null;
  for (let i = 0; i < h.length; i++) {
    const a = h[i], b = h[(i + 1) % h.length];
    const len = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    const ux = (b[0] - a[0]) / len, uy = (b[1] - a[1]) / len;
    let u0 = Infinity, u1 = -Infinity, v0 = Infinity, v1 = -Infinity;
    for (const [x, y] of h) {
      const u = x * ux + y * uy, v = -x * uy + y * ux;
      if (u < u0) u0 = u; if (u > u1) u1 = u; if (v < v0) v0 = v; if (v > v1) v1 = v;
    }
    const area = (u1 - u0) * (v1 - v0);
    if (!best || area < best.area) {
      const uc = (u0 + u1) / 2, vc = (v0 + v1) / 2;
      best = { area, cx: uc * ux - vc * uy, cy: uc * uy + vc * ux, ux, uy, w: u1 - u0, h: v1 - v0 };
    }
  }
  if (!best) return null;
  if (best.h > best.w) best = { ...best, w: best.h, h: best.w, ux: -best.uy, uy: best.ux };
  if (best.ux < 0 || (Math.abs(best.ux) < 1e-6 && best.uy < 0)) { best.ux = -best.ux; best.uy = -best.uy; }
  return best;
}

/** The "is this text" map (0 to 1 for each pixel) -> tilted boxes around each piece of text. */
export function boxesFromMap(map, W, H, { on = 0.3, sure = 0.55, grow = 1.6 } = {}) {
  const seen = new Uint8Array(W * H), stack = new Int32Array(W * H), out = [];
  for (let s = 0; s < W * H; s++) {
    if (seen[s] || map[s] <= on) continue;
    let n = 0, sum = 0, count = 0;
    const left = new Map(), right = new Map();
    stack[n++] = s; seen[s] = 1;
    while (n) {
      const i = stack[--n], x = i % W, y = (i - x) / W;
      sum += map[i]; count++;
      if (!(left.get(y) <= x)) left.set(y, x);
      if (!(right.get(y) >= x)) right.set(y, x);
      for (let dy = -1; dy <= 1; dy++) {
        for (let dx = -1; dx <= 1; dx++) {
          const xx = x + dx, yy = y + dy;
          if (xx < 0 || yy < 0 || xx >= W || yy >= H) continue;
          const j = yy * W + xx;
          if (!seen[j] && map[j] > on) { seen[j] = 1; stack[n++] = j; }
        }
      }
    }
    if (count < 12 || sum / count < sure) continue;
    const pts = [];
    left.forEach((x, y) => pts.push([x, y], [x, y + 1]));
    right.forEach((x, y) => pts.push([x + 1, y], [x + 1, y + 1]));
    const b = smallestBox(pts);
    if (!b || b.h < 3) continue;
    const more = (b.w * b.h * grow) / (2 * (b.w + b.h)); // the map marks only the middle of the letters
    out.push({ cx: b.cx, cy: b.cy, ux: b.ux, uy: b.uy, w: b.w + 2 * more, h: b.h + 2 * more });
  }
  return out;
}

async function findText(img, find, ort) {
  const scale = Math.min(1, FIND_SIDE / Math.max(img.width, img.height));
  const w = Math.max(32, Math.round((img.width * scale) / 32) * 32), h = Math.max(32, Math.round((img.height * scale) / 32) * 32);
  const small = resize(img, w, h).data;
  const input = new Float32Array(3 * w * h);
  for (let i = 0, n = w * h; i < n; i++) {
    for (let c = 0; c < 3; c++) input[c * n + i] = (small[i * 4 + 2 - c] / 255 - MEAN[c]) / STD[c]; // blue first, as the model was taught
  }
  const res = await find.run({ [find.inputNames[0]]: new ort.Tensor("float32", input, [1, 3, h, w]) });
  const t = res[find.outputNames[0]];
  const kx = img.width / w, ky = img.height / h;
  const boxes = boxesFromMap(t.data, w, h).map((b) => {
    const ux = b.ux * kx, uy = b.uy * ky, l = Math.hypot(ux, uy);
    return { cx: b.cx * kx, cy: b.cy * ky, ux: ux / l, uy: uy / l, w: b.w * l, h: b.h * (kx * ky) / l };
  });
  t.dispose?.();
  return boxes;
}

/** One piece of text cut out straight, as the reading model wants it (left to right along `dir`). */
export function cutLine(img, b, flip = false) {
  const ux = flip ? -b.ux : b.ux, uy = flip ? -b.uy : b.uy;
  const w = Math.max(16, Math.min(MAX_LINE_W, Math.round((b.w * LINE_H) / b.h)));
  const out = new Float32Array(3 * LINE_H * w), n = LINE_H * w;
  const { data, width: W, height: H } = img;
  const su = b.w / w, sv = b.h / LINE_H;
  const x0 = b.cx - (ux * b.w) / 2 + (uy * b.h) / 2, y0 = b.cy - (uy * b.w) / 2 - (ux * b.h) / 2;
  for (let v = 0; v < LINE_H; v++) {
    for (let u = 0; u < w; u++) {
      const du = (u + 0.5) * su, dv = (v + 0.5) * sv;
      const x = Math.max(0, Math.min(W - 1.001, x0 + ux * du - uy * dv - 0.5));
      const y = Math.max(0, Math.min(H - 1.001, y0 + uy * du + ux * dv - 0.5));
      const xi = Math.floor(x), yi = Math.floor(y), fx = x - xi, fy = y - yi;
      const i = (yi * W + xi) * 4, r = i + 4, d = i + W * 4, k = d + 4;
      for (let c = 0; c < 3; c++) {
        const s = 2 - c;
        const val = (data[i + s] * (1 - fx) + data[r + s] * fx) * (1 - fy) + (data[d + s] * (1 - fx) + data[k + s] * fx) * fy;
        out[c * n + v * w + u] = val / 127.5 - 1;
      }
    }
  }
  return { input: out, w };
}

/** The model's answer -> { text, sure (0-1), low: the least sure letter, gap: the widest empty place between two
 *  letters, in letter widths (a space is about 2; more means something there may have been missed) }.
 *  letters[0] is "nothing here". */
export function lettersOf(data, steps, size, letters) {
  let text = "", last = 0, sum = 0, n = 0, low = 1;
  const at = [];
  for (let t = 0; t < steps; t++) {
    let k = 0, p = -Infinity;
    for (let i = 0, o = t * size; i < size; i++) if (data[o + i] > p) { p = data[o + i]; k = i; }
    if (k && k !== last) { text += letters[k] ?? ""; sum += p; n++; if (p < low) low = p; if (letters[k] !== " ") at.push(t); }
    last = k;
  }
  const between = at.slice(1).map((t, i) => t - at[i]).sort((a, b) => a - b);
  const gap = between.length > 4 ? between[between.length - 1] / Math.max(1, between[Math.floor(between.length / 2)]) : 0;
  return { text: text.trim(), gap, sure: n ? sum / n : 0, low: n ? low : 0 };
}

async function readLine(img, box, read, ort, letters, flip) {
  const { input, w } = cutLine(img, box, flip);
  const res = await read.run({ [read.inputNames[0]]: new ort.Tensor("float32", input, [1, 3, LINE_H, w]) });
  const t = res[read.outputNames[0]];
  const out = lettersOf(t.data, t.dims[1], t.dims[2], letters);
  t.dispose?.();
  return out;
}

const upright = (b) => Math.abs(b.uy) > Math.abs(b.ux);

/** Which way up is the photo? Quarter turns (clockwise) that make the text readable. */
async function wayUp(img, boxes, read, ort, letters) {
  const long = boxes.filter((b) => b.w > b.h * 3);
  const use = long.length > 4 ? long : boxes;
  const up = use.filter(upright).length > use.length / 2; // the lines run up or down
  const best = use.filter((b) => upright(b) === up).sort((a, b) => b.w - a.w).slice(0, 30)
    .filter((_, i, all) => i % Math.max(1, Math.floor(all.length / 8)) === 0).slice(0, 8);
  let a = 0, b = 0;
  for (const box of best) {
    const down = up && box.uy < 0 ? { ...box, ux: -box.ux, uy: -box.uy } : box; // read downwards first
    const one = await readLine(img, down, read, ort, letters, false), two = await readLine(img, down, read, ort, letters, true);
    a += one.sure * Math.min(one.text.length, 20); b += two.sure * Math.min(two.text.length, 20);
  }
  if (up) return a >= b ? 3 : 1;
  return a >= b ? 0 : 2;
}

/** Every piece of printed text in the photo: { img: the photo the right way up, turned, words: [{ text, sure, low, box }] }.
 *  models: { find, read, ort, letters }. onStep(0-1) for a progress bar; stop() true = leave off. */
export async function readText(photo, { find, read, ort, letters }, onStep = () => {}) {
  let img = photo;
  let boxes = await findText(img, find, ort);
  onStep(0.25);
  if (!boxes.length) return { img, turned: 0, words: [] };
  const turned = await wayUp(img, boxes, read, ort, letters);
  if (turned) {
    img = turn(img, turned);
    boxes = await findText(img, find, ort);
  }
  onStep(0.45);
  const words = [];
  for (let i = 0; i < boxes.length; i++) {
    if (!upright(boxes[i])) {
      const r = await readLine(img, boxes[i], read, ort, letters, false);
      if (r.text && r.sure > 0.4) words.push({ ...r, box: boxes[i] });
    }
    onStep(0.45 + (0.55 * (i + 1)) / boxes.length);
  }
  return { img, turned, words };
}

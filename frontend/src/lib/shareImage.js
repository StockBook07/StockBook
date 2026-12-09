// Makes a picture (1080 × 1920, for WhatsApp status) of today's shloka + health tip, or a festival
// greeting, and shares it: the phone app's share screen, the browser's share, or a download.
import { themeOf } from "./festivalThemes";
import { saveDownload } from "./device";

const W = 1080, H = 1920;
const LOGO = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512"><defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2DBBA8"/><stop offset="1" stop-color="#0B5E57"/></linearGradient></defs><rect width="512" height="512" rx="116" fill="url(#g)"/><path d="M86 168c62-26 122-22 166 12v222c-44-30-104-34-166-10z" fill="#fff"/><path d="M426 168c-62-26-122-22-166 12v222c44-30 104-34 166-10z" fill="#E6F6F3"/><g fill="none" stroke="#8FD3C8" stroke-width="12" stroke-linecap="round"><path d="M124 226c34-10 64-8 92 6"/><path d="M124 270c34-10 64-8 92 6"/><path d="M124 314c34-10 64-8 92 6"/></g><path d="M330 222h28v38h38v28h-38v38h-28v-38h-38v-28h38z" fill="#0F766E"/></svg>`;

const SANS = "'Plus Jakarta Sans', 'Manrope', sans-serif";
const BODY = "'Manrope', sans-serif";
const QUOTE = "'Cormorant Garamond', Georgia, serif";
const DEVA = "'Tiro Devanagari Sanskrit', 'Noto Serif Devanagari', serif";

const loadImg = (src) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });

async function fontsReady() {
  if (!document.fonts) return;
  await Promise.all([
    `64px ${DEVA}`, `italic 52px ${QUOTE}`, `600 italic 52px ${QUOTE}`, `700 60px ${SANS}`, `600 40px ${SANS}`, `500 38px ${BODY}`,
  ].map((f) => document.fonts.load(f, "कर्म Aa").catch(() => null)));
}

function wrap(ctx, text, max) {
  const words = String(text).split(/\s+/);
  const lines = [];
  let cur = "";
  for (const w of words) {
    const t = cur ? `${cur} ${w}` : w;
    if (ctx.measureText(t).width > max && cur) { lines.push(cur); cur = w; } else cur = t;
  }
  if (cur) lines.push(cur);
  return lines;
}

function lines(ctx, list, x, y, lh) { list.forEach((l, i) => ctx.fillText(l, x, y + i * lh)); return y + list.length * lh; }

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

function lotus(ctx, cx, cy, s, color) {
  ctx.save(); ctx.translate(cx, cy); ctx.scale(s, s); ctx.fillStyle = color;
  const petal = (path, a) => { ctx.globalAlpha = a; ctx.fill(new Path2D(path)); };
  petal("M0-36c12 14 16 30 0 60C-16-6-12-22 0-36z", 0.95);
  petal("M0 24C-20 16-36 0-40-24c20 4 34 18 40 48z", 0.7);
  petal("M0 24c20-8 36-24 40-48-20 4-34 18-40 48z", 0.7);
  petal("M0 26C-24 26-48 16-60 0c20-4 42 4 60 26z", 0.45);
  petal("M0 26c24 0 48-10 60-26-20-4-42 4-60 26z", 0.45);
  ctx.restore();
}

function plusPattern(ctx, color) {
  ctx.save(); ctx.fillStyle = color;
  for (let y = 40; y < H; y += 120) for (let x = (y / 120) % 2 ? 100 : 40; x < W; x += 120) {
    ctx.fillRect(x - 3, y - 11, 6, 22); ctx.fillRect(x - 11, y - 3, 22, 6);
  }
  ctx.restore();
}

function decorate(ctx, t) {
  ctx.save();
  if (t.deco === "diya") {
    for (let i = 0; i < 5; i++) {
      const x = 140 + i * 200, y = H - 150;
      ctx.fillStyle = "#C2410C"; ctx.beginPath(); ctx.ellipse(x, y, 62, 26, 0, 0, Math.PI); ctx.fill();
      const g = ctx.createRadialGradient(x, y - 50, 4, x, y - 50, 70); g.addColorStop(0, "rgba(255,214,102,0.9)"); g.addColorStop(1, "rgba(255,214,102,0)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y - 50, 70, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = "#FFB703"; ctx.beginPath(); ctx.moveTo(x, y - 82); ctx.quadraticCurveTo(x + 18, y - 40, x, y - 18); ctx.quadraticCurveTo(x - 18, y - 40, x, y - 82); ctx.fill();
    }
    for (let i = 0; i < 40; i++) { ctx.fillStyle = `rgba(255,215,130,${0.2 + (i % 5) / 10})`; ctx.beginPath(); ctx.arc((i * 263) % W, (i * 137) % (H - 400), 3 + (i % 3), 0, 7); ctx.fill(); }
  } else if (t.deco === "colours") {
    ["#FF4D9D", "#FFD43B", "#40C057", "#4DABF7", "#9775FA", "#FF922B"].forEach((c, i) => {
      ctx.fillStyle = c; ctx.globalAlpha = 0.28;
      ctx.beginPath(); ctx.arc([120, 960, 200, 900, 540, 80][i], [180, 260, 1700, 1600, 1820, 980][i], 160 + (i % 3) * 40, 0, 7); ctx.fill();
    });
  } else if (t.deco === "chakra") {
    ctx.strokeStyle = "#0B3D91"; ctx.globalAlpha = 0.12; ctx.lineWidth = 6;
    ctx.beginPath(); ctx.arc(W / 2, H / 2, 300, 0, 7); ctx.stroke();
    for (let i = 0; i < 24; i++) { const a = (i / 24) * Math.PI * 2; ctx.beginPath(); ctx.moveTo(W / 2, H / 2); ctx.lineTo(W / 2 + Math.cos(a) * 300, H / 2 + Math.sin(a) * 300); ctx.stroke(); }
  } else if (t.deco === "moon") {
    ctx.fillStyle = t.accent; ctx.globalAlpha = 0.9; ctx.beginPath(); ctx.arc(860, 220, 90, 0, 7); ctx.fill();
    ctx.globalCompositeOperation = "destination-out"; ctx.beginPath(); ctx.arc(900, 190, 84, 0, 7); ctx.fill();
  } else if (t.deco === "stars" || t.deco === "confetti" || t.deco === "kites" || t.deco === "flute" || t.deco === "plus" || t.deco === "lotus") {
    const cols = t.deco === "confetti" ? ["#F03E3E", "#FAB005", "#12B886", "#7950F2"] : [t.accent];
    for (let i = 0; i < 46; i++) {
      ctx.fillStyle = cols[i % cols.length]; ctx.globalAlpha = 0.18 + (i % 4) * 0.08;
      const x = (i * 211) % W, y = (i * 367) % H, r = 5 + (i % 4) * 3;
      if (t.deco === "kites") { ctx.beginPath(); ctx.moveTo(x, y - r * 3); ctx.lineTo(x + r * 2, y); ctx.lineTo(x, y + r * 3); ctx.lineTo(x - r * 2, y); ctx.fill(); }
      else { ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill(); }
    }
    if (t.deco === "lotus") lotus(ctx, W / 2, H - 170, 2.2, t.accent);
  }
  ctx.restore();
}

async function footer(ctx, y, shopName, color) {
  const logo = await loadImg(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(LOGO)}`).catch(() => null);
  ctx.textAlign = "left"; ctx.font = `700 44px ${SANS}`;
  const name = shopName || "Stockbook";
  const w = ctx.measureText(name).width + (logo ? 96 : 0);
  const x = (W - w) / 2;
  if (logo) ctx.drawImage(logo, x, y - 58, 76, 76);
  ctx.fillStyle = color; ctx.fillText(name, x + (logo ? 96 : 0), y);
  ctx.textAlign = "center"; ctx.font = `500 28px ${BODY}`; ctx.globalAlpha = 0.75;
  ctx.fillText("Health & happiness, with care", W / 2, y + 50); ctx.globalAlpha = 1;
}

/** Shloka + health tip picture. lang: "en" | "hi" for the meanings. */
export async function dailyImage({ shloka, thought, tip, lang = "en", shopName = "" }) {
  if (thought) { lang = "en"; shloka = { sa: [], en: thought.en, hi: thought.en, ref: "" }; }
  await fontsReady();
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const ctx = c.getContext("2d");
  const g = ctx.createLinearGradient(0, 0, W, H); g.addColorStop(0, "#FFF7EC"); g.addColorStop(0.55, "#FFFFFF"); g.addColorStop(1, "#DDF2EC");
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  plusPattern(ctx, "rgba(15,118,110,0.05)");
  ctx.textAlign = "center";
  // Measure first, so the whole block sits in the middle above the shop name
  const meaning = lang === "hi" ? shloka.hi : shloka.en;
  const tipText = tip ? (lang === "hi" ? tip.hi : tip.en) : "";
  const meanFont = lang === "hi" ? `50px ${DEVA}` : `italic 58px ${QUOTE}`, meanLh = lang === "hi" ? 78 : 72;
  const tipFont = lang === "hi" ? `40px ${DEVA}` : `500 40px ${BODY}`;
  ctx.font = `66px ${DEVA}`; const saLines = shloka.sa.flatMap((l) => wrap(ctx, l, W - 140));
  const quoteTop = thought ? -60 : 0; // no Sanskrit lines: the thought moves up
  ctx.font = meanFont; const meanLines = wrap(ctx, `“${meaning}”`, W - 180);
  ctx.font = tipFont; const tl = tip ? wrap(ctx, tipText, W - 280) : [];
  const boxH = tip ? 150 + tl.length * 58 : 0;
  const total = 240 + saLines.length * 96 + 40 + meanLines.length * meanLh + 80 + (tip ? 110 + boxH : 0);
  const top = Math.max(110, Math.round((H - 300 - total) / 2));
  lotus(ctx, W / 2, top + 120, 1.8, "#C9822B");
  ctx.fillStyle = "#9A6B1F"; ctx.font = `600 34px ${SANS}`;
  ctx.fillText(thought ? "T H O U G H T   O F   T H E   D A Y" : "S H L O K A   O F   T H E   D A Y", W / 2, top + 220);
  ctx.fillStyle = "rgba(201,130,43,0.10)"; ctx.font = `italic 420px ${QUOTE}`; ctx.fillText("”", W - 170, top + 510);
  ctx.fillStyle = "#1A2E2C"; ctx.font = `66px ${DEVA}`;
  let y = lines(ctx, saLines, W / 2, top + 340 + quoteTop, 96);
  y += 40;
  ctx.fillStyle = "#3E4F4C"; ctx.font = meanFont;
  y = lines(ctx, meanLines, W / 2, y, meanLh);
  if (!thought) { ctx.fillStyle = "#5B6F6B"; ctx.font = `600 36px ${SANS}`; y = lines(ctx, [`— Bhagavad Gita ${shloka.ref}`], W / 2, y + 30, 50); }
  if (tip) {
    const by = y + 70;
    ctx.fillStyle = "rgba(255,255,255,0.85)"; roundRect(ctx, 90, by, W - 180, boxH, 44); ctx.fill();
    ctx.strokeStyle = "rgba(15,118,110,0.18)"; ctx.lineWidth = 3; ctx.stroke();
    ctx.fillStyle = "#0F766E"; ctx.font = `700 32px ${SANS}`; ctx.fillText("♥  HEALTH TIP OF THE DAY", W / 2, by + 76);
    ctx.fillStyle = "#1A2E2C"; ctx.font = tipFont;
    lines(ctx, tl, W / 2, by + 140, 58);
  }
  await footer(ctx, H - 140, shopName, "#1A2E2C");
  return new Promise((res) => c.toBlob(res, "image/png"));
}

/** Festival greeting picture. */
export async function festivalImage({ festival, shopName = "", shloka }) {
  await fontsReady();
  const t = themeOf(festival.theme);
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const ctx = c.getContext("2d");
  const g = ctx.createLinearGradient(0, 0, 0, H); g.addColorStop(0, t.from); if (t.via) g.addColorStop(0.5, t.via); g.addColorStop(1, t.to);
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  decorate(ctx, t);
  ctx.textAlign = "center"; ctx.fillStyle = t.accent; ctx.font = `600 36px ${SANS}`;
  ctx.fillText((shopName ? `${shopName} wishes you` : "Wishing you").toUpperCase().split("").join(" "), W / 2, 520);
  ctx.fillStyle = t.text; ctx.font = `700 120px ${SANS}`;
  let y = lines(ctx, wrap(ctx, festival.name.toLowerCase().startsWith("happy") ? festival.name : `Happy ${festival.name}`, W - 140), W / 2, 680, 132);
  ctx.font = `italic 60px ${QUOTE}`;
  y = lines(ctx, wrap(ctx, festival.greeting || "", W - 200), W / 2, y + 50, 74);
  if (shloka) {
    ctx.globalAlpha = 0.9; ctx.font = `46px ${DEVA}`; y = lines(ctx, wrap(ctx, shloka.sa[0], W - 200), W / 2, y + 90, 70);
    ctx.font = `600 30px ${SANS}`; lines(ctx, [`— Bhagavad Gita ${shloka.ref}`], W / 2, y + 10, 40); ctx.globalAlpha = 1;
  }
  await footer(ctx, H - (t.deco === "diya" ? 330 : 160), shopName, t.text);
  return new Promise((res) => c.toBlob(res, "image/png"));
}

const toB64 = (blob) => new Promise((res, rej) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.onerror = rej; r.readAsDataURL(blob); });

/** Share a picture: phone app share screen → browser share → download. Returns how it went. */
export async function shareImage(blob, filename, text = "") {
  const a = window.StockbookAndroid;
  if (a && typeof a.shareImage === "function") { a.shareImage(await toB64(blob), filename, text); return "shared"; }
  try {
    const file = new File([blob], filename, { type: "image/png" });
    if (navigator.canShare && navigator.canShare({ files: [file] })) { await navigator.share({ files: [file], text }); return "shared"; }
  } catch (e) { if (e && e.name === "AbortError") return "cancelled"; }
  await saveDownload(blob, filename, "image/png");
  return "saved";
}

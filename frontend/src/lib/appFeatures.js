import { useEffect, useState } from "react";
import { NotebookPen, Truck, Undo2, Users, BarChart3, PlugZap, ShieldCheck, Sparkles } from "lucide-react";
import { api } from "./api";
import { saveDownload, whatsappUrl, openExternal } from "./device";

// The Features list (backend/app_features.json): Settings → Features, the public /features page and the brochure PDF.
export const GROUP_ICONS = { notebook: NotebookPen, truck: Truck, undo: Undo2, users: Users, chart: BarChart3, plug: PlugZap, shield: ShieldCheck, sparkles: Sparkles };

let cache = null;
let inFlight = null;
const listeners = new Set();

export function loadAppFeatures() {
  if (!inFlight) {
    inFlight = api.get("/app-features").then(({ data }) => {
      cache = data;
      listeners.forEach((fn) => fn(data));
      return data;
    }).finally(() => { inFlight = null; });
  }
  return inFlight;
}

/** null while loading, then { name, tagline, intro, highlights, groups, closing, count, contact, site } */
export function useAppFeatures() {
  const [data, setData] = useState(cache);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    listeners.add(setData);
    loadAppFeatures().catch(() => setFailed(true));
    return () => listeners.delete(setData);
  }, []);
  const patch = (bits) => { cache = { ...cache, ...bits }; listeners.forEach((fn) => fn(cache)); };
  return { data, failed, setContact: (contact) => patch({ contact }), setReviews: (reviews) => patch({ reviews }) };
}

export const featuresLink = () => `${window.location.origin}/features`;

export const PDF_NAME = "Stockbook-Features.pdf";

export async function brochurePdf() {
  const res = await api.get("/app-features/pdf", { responseType: "blob" });
  return res.data.type === "application/pdf" ? res.data : new Blob([res.data], { type: "application/pdf" });
}

const toB64 = (blob) => new Promise((resolve, reject) => {
  const r = new FileReader();
  r.onload = () => resolve(String(r.result).split(",")[1]);
  r.onerror = reject;
  r.readAsDataURL(blob);
});

/** Share the brochure PDF (WhatsApp etc.). Where a phone can't share files, it is saved instead. */
export async function shareBrochure(text) {
  const blob = await brochurePdf();
  const a = window.StockbookAndroid;
  if (a && typeof a.shareFile === "function") {
    a.shareFile(await toB64(blob), PDF_NAME, "application/pdf", text);
    return "shared";
  }
  const file = new File([blob], PDF_NAME, { type: "application/pdf" });
  if (navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file], text });
      return "shared";
    } catch (e) {
      if (e && e.name === "AbortError") return "cancelled";
    }
  }
  await saveDownload(blob, PDF_NAME, "application/pdf");
  return "saved";
}

export const downloadBrochure = async () => saveDownload(await brochurePdf(), PDF_NAME, "application/pdf");

export function shareFeaturesLink(data) {
  const text = `${data?.name || "Stockbook"} — ${data?.tagline || ""}\nSee everything it can do: ${featuresLink()}`;
  openExternal(whatsappUrl("", text));
}

/** The phone number inside the contact line ("Ravi · 98765 43210" → "9876543210"), or "". */
export const contactPhone = (contact) => ((contact || "").match(/\+?\d[\d\s-]{8,}\d/) || [""])[0].replace(/[\s-]/g, "");
/** Same number for a WhatsApp link (India: 10 digits get 91 in front). */
export const contactWhatsapp = (contact) => {
  const p = contactPhone(contact).replace(/^\+/, "");
  return p.length === 10 ? `91${p}` : p;
};

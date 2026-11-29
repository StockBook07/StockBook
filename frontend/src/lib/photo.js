import { api } from "./api";

// Phone photos are often 3–8 MB. Shrink to at most 1600px on the long side as JPEG
// (~200–400 KB) so uploads are quick on shop Wi-Fi. Falls back to the original file.
export async function shrinkPhoto(file, maxSide = 1600, quality = 0.82) {
  try {
    const url = URL.createObjectURL(file);
    const img = await new Promise((resolve, reject) => {
      const i = new Image();
      i.onload = () => resolve(i);
      i.onerror = reject;
      i.src = url;
    });
    const scale = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(img.naturalWidth * scale);
    canvas.height = Math.round(img.naturalHeight * scale);
    canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
    URL.revokeObjectURL(url);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
    return blob && blob.size < file.size ? blob : file;
  } catch {
    return file;
  }
}

export async function uploadLogPhoto(logId, fileOrBlob) {
  const fd = new FormData();
  const name = fileOrBlob.name || "photo.jpg";
  fd.append("file", fileOrBlob, name);
  await api.post(`/logs/${logId}/photo`, fd, { headers: { "Content-Type": "multipart/form-data" } });
}

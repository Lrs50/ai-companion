import type { ImageAttachment } from "../../api/chat";

export const MAX_IMAGE_ATTACHMENTS = 4;
export const ACCEPTED_IMAGE_TYPES = "image/png,image/jpeg,image/webp,image/gif";

const MAX_IMAGE_BYTES = 4 * 1024 * 1024;

type AllowedImageMime = ImageAttachment["mime_type"];

const ALLOWED_IMAGE_MIMES = new Set<string>([
  "image/png",
  "image/jpeg",
  "image/webp",
  "image/gif",
]);

function isAllowedImageMime(mime: string): mime is AllowedImageMime {
  return ALLOWED_IMAGE_MIMES.has(mime);
}

export function readImageFileToAttachment(
  file: File,
): Promise<ImageAttachment | null> {
  if (!isAllowedImageMime(file.type) || file.size > MAX_IMAGE_BYTES) {
    return Promise.resolve(null);
  }

  const mimeType: AllowedImageMime = file.type;
  const fallbackExt = mimeType.split("/")[1] ?? "png";
  const fileName = file.name.trim() || `image.${fallbackExt}`;

  return new Promise((resolve) => {
    const reader = new FileReader();
    reader.onerror = () => resolve(null);
    reader.onload = () => {
      if (typeof reader.result !== "string") {
        resolve(null);
        return;
      }
      const marker = ";base64,";
      const markerIndex = reader.result.indexOf(marker);
      if (markerIndex === -1) {
        resolve(null);
        return;
      }
      const dataBase64 = reader.result.slice(markerIndex + marker.length);
      if (!dataBase64) {
        resolve(null);
        return;
      }
      resolve({
        name: fileName,
        mime_type: mimeType,
        data_base64: dataBase64,
      });
    };
    reader.readAsDataURL(file);
  });
}

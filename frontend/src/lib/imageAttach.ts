/**
 * Turning a picked, pasted or dropped file into an image the AI chat can send.
 *
 * The server's contract (api/chat.py, ai/gateway/client.py::ImageRef):
 *   - image/png, image/jpeg, image/webp or image/gif only;
 *   - at most 5 MB decoded, at most four per message;
 *   - `data_b64` is base64 — a data-URL prefix is tolerated but not needed.
 *
 * Everything that can be refused is refused HERE, before an upload: a PDF
 * picked by mistake should cost the person nothing and tell them why.
 *
 * Large frames are downscaled in the browser to MAX_EDGE on the long side. A
 * 4K phone screenshot costs several times the vision tokens of a downscaled
 * copy and gives the model nothing it can use — the same reasoning the camera
 * panel (VisualIntelligenceWorkspaces) already applies. A GIF is sent as-is,
 * because re-encoding it to a still would change what it shows.
 */

export const MAX_ATTACHMENTS = 4;
export const MAX_IMAGE_BYTES = 5 * 1024 * 1024;
export const ACCEPTED_IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'] as const;
/** Long edge in pixels. Vision models read charts well well below this. */
export const MAX_EDGE = 1568;

export interface ChatAttachment {
  id: string;
  name: string;
  media_type: string;
  /** Base64, no data-URL prefix — exactly what the server takes. */
  data_b64: string;
  /** A data URL for the preview <img>. */
  preview: string;
  bytes: number;
}

export class AttachmentError extends Error {}

function readAsDataUrl(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ''));
    reader.onerror = () => reject(new AttachmentError('That file could not be read.'));
    reader.readAsDataURL(file);
  });
}

function splitDataUrl(dataUrl: string): { type: string; b64: string } {
  const m = /^data:([^;,]+)?(?:;[^,]*)?,(.*)$/s.exec(dataUrl);
  return { type: (m?.[1] ?? '').toLowerCase(), b64: m?.[2] ?? '' };
}

/** Downscale in a canvas when the browser can; return null when it cannot. */
async function downscale(file: File): Promise<string | null> {
  if (typeof createImageBitmap !== 'function' || typeof document === 'undefined') return null;
  try {
    const bitmap = await createImageBitmap(file);
    const longEdge = Math.max(bitmap.width, bitmap.height);
    if (!longEdge || longEdge <= MAX_EDGE) {
      bitmap.close?.();
      return null;
    }
    const scale = MAX_EDGE / longEdge;
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    bitmap.close?.();
    // PNG keeps sharp chart lines and text; JPEG is far smaller for photos.
    return file.type === 'image/png' ? canvas.toDataURL('image/png') : canvas.toDataURL('image/jpeg', 0.85);
  } catch {
    // A canvas the browser considers tainted, or a format it cannot decode:
    // fall back to the original bytes, which the server still size-checks.
    return null;
  }
}

let counter = 0;

/** Validate and prepare one file. Throws AttachmentError with a sentence for the user. */
export async function readImageForUpload(file: File): Promise<ChatAttachment> {
  const type = (file.type || '').toLowerCase();
  if (!(ACCEPTED_IMAGE_TYPES as readonly string[]).includes(type)) {
    throw new AttachmentError(
      `${file.name || 'That file'} is not supported — only images (PNG, JPEG, WebP or GIF) can be attached.`,
    );
  }
  const scaled = type === 'image/gif' ? null : await downscale(file);
  const dataUrl = scaled ?? (await readAsDataUrl(file));
  const { type: encodedType, b64 } = splitDataUrl(dataUrl);
  const bytes = Math.floor((b64.length * 3) / 4);
  if (!b64) throw new AttachmentError(`${file.name || 'That image'} is empty.`);
  if (bytes > MAX_IMAGE_BYTES) {
    throw new AttachmentError(`${file.name || 'That image'} is larger than 5 MB even after resizing.`);
  }
  counter += 1;
  return {
    id: `att-${Date.now()}-${counter}`,
    name: file.name || `image-${counter}`,
    media_type: encodedType && encodedType.startsWith('image/') ? encodedType : type,
    data_b64: b64,
    preview: dataUrl,
    bytes,
  };
}

/** Images from a paste or drop event's DataTransfer, in order. */
export function imageFilesFrom(data: DataTransfer | null | undefined): File[] {
  if (!data) return [];
  const out: File[] = [];
  const items = Array.from((data.items ?? []) as ArrayLike<DataTransferItem>);
  for (const item of items) {
    if (item.kind === 'file') {
      const f = item.getAsFile();
      if (f) out.push(f);
    }
  }
  if (out.length === 0) out.push(...Array.from((data.files ?? []) as ArrayLike<File>));
  return out;
}

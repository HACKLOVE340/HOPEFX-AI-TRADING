/**
 * Which kind of media a source names, and why — or `null` when it will not guess.
 *
 * "show /assets/gold.mp4" is not a harder question than "show video
 * /assets/gold.mp4"; it is the same question with the answer left implicit, and
 * refusing it makes the operator repeat themselves. The extension is read, the
 * inference is **named in the surface label** (`inferred from .mp4`), and an
 * extension this workspace cannot state a kind for is a refusal rather than a
 * coin toss — a panel opened as the wrong kind renders as a failure the operator
 * cannot explain.
 *
 * The operator's explicit word always wins over the extension: `show image
 * /a.mp4` opens an image panel, because the instruction is the operator's and the
 * extension is only ever a hint. Deliberately no MIME sniffing, no HEAD request,
 * and no attempt to distinguish a stream from a file — the browser reports the
 * truth when it tries to play, and that is where the truth is displayed.
 */
export function mediaKindFromSource(value: unknown): { kind: 'image' | 'video'; reason: string } | null {
  if (typeof value !== 'string') return null;
  const path = value.trim().toLowerCase().split(/[?#]/)[0] ?? '';
  const image = /\.(png|jpe?g|gif|webp|avif|bmp|svg|ico)$/.exec(path);
  if (image) return { kind: 'image', reason: `inferred from ${image[0]}` };
  const video = /\.(mp4|m4v|webm|ogv|ogg|mov|m3u8|mpd|mkv)$/.exec(path);
  if (video) return { kind: 'video', reason: `inferred from ${video[0]}` };
  return null;
}

/** The extensions `mediaKindFromSource` can state a kind for, for refusal copy. */
export const MEDIA_EXTENSIONS: readonly string[] = [
  'png', 'jpg', 'jpeg', 'gif', 'webp', 'avif', 'bmp', 'svg',
  'mp4', 'webm', 'mov', 'm4v', 'ogv', 'm3u8', 'mpd',
];

/** Browser media only; no server fetch, credentials, executable URL, or camera capture. */
export function mediaSource(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  const src = value.trim();
  if (!src || src.length > 8192 || /[\s\\]/.test(src) || src.startsWith('//')) return null;
  if (!src.startsWith('/') && !/^https?:\/\//i.test(src)) return null;
  try {
    const parsed = new URL(src, 'https://hub.invalid');
    if (!['https:', 'http:'].includes(parsed.protocol) || parsed.username || parsed.password) return null;
    return src;
  } catch { return null; }
}

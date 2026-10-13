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
  const match = /\.([a-z0-9]{2,5})$/.exec(path);
  const ext = match?.[1];
  if (!ext) return null;
  const kind = EXTENSION_KINDS[ext];
  if (!kind) return null;
  return { kind, reason: `inferred from .${ext}` };
}

/**
 * The one list of extensions this workspace recognises, and the kind each maps to.
 *
 * The parser and the refusal copy are both derived from this object, because
 * they had drifted: `mediaKindFromSource` accepted `.ico`, `.ogg` and `.mkv`
 * while the advertised list omitted all three, so a refusal told an operator
 * that a source it would have accepted was not recognised. Two hand-maintained
 * lists of the same thing is the defect; this is one list read twice.
 */
export const EXTENSION_KINDS: Readonly<Record<string, 'image' | 'video'>> = {
  // images
  png: 'image', jpg: 'image', jpeg: 'image', gif: 'image', webp: 'image',
  avif: 'image', bmp: 'image', svg: 'image', ico: 'image',
  // video and stream manifests
  mp4: 'video', m4v: 'video', webm: 'video', ogv: 'video', ogg: 'video',
  mov: 'video', m3u8: 'video', mpd: 'video', mkv: 'video',
};

/** The extensions `mediaKindFromSource` can state a kind for, for refusal copy. */
export const MEDIA_EXTENSIONS: readonly string[] = Object.keys(EXTENSION_KINDS).sort();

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

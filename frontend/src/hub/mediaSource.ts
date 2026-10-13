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

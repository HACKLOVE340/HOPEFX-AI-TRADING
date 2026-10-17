/**
 * lastBodies.ts — the body the page already received, held once so a board can open it.
 *
 * The provenance ledger records every exchange's method, path, status, duration, size and shape —
 * and deliberately never its body, because a ledger that stores bodies would be a store of
 * credentials and personal data. That rule is right, and it left a gap: a page could show a figure
 * and still not let the reader open the record the figure came from, because the board had no
 * payload to draw. The usual workaround is a second request, which doubles the load on a dashboard
 * and can answer with different numbers than the ones on screen.
 *
 * So the body is kept here, once, for the surface that already has it. Rules:
 *
 *  · **GET only.** A login or order POST response is never held — those carry tokens and ids.
 *  · **2xx only.** A refusal or a failure is described from the ledger; there is no body to keep.
 *  · **`/auth/*` is never held**, even on success: that is where credentials live.
 *  · **Bounded.** A fixed number of paths and a per-body byte ceiling, so a long session cannot
 *    grow the tab's memory without limit.
 *  · **Never written from a request.** Only the response interceptor records, so this cannot be
 *    used to make a surface claim a payload it did not receive.
 */
const MAX_PATHS = 48;
const MAX_BYTES = 512 * 1024;

export interface HeldBody {
  readonly at: number;
  readonly body: unknown;
}

const held = new Map<string, HeldBody>();
const listeners = new Set<() => void>();


/** Paths whose responses are never held, whatever the status. */
const NEVER = ['/auth/', '/api/auth/', '/admin/secrets', '/api/admin/secrets', '/billing/payment-methods', '/api/billing/payment-methods'];

/** Key a body by the exchange's own path — no host, no query — so it matches the ledger entry. */
export function bodyKey(path: string): string {
  const withoutHost = path.replace(/^https?:\/\/[^/]+/i, '');
  const bare = (withoutHost.split('?')[0] ?? withoutHost) || '/';
  // A trailing slash is not a different endpoint. `/alerts/` and `/alerts` are the same route, and
  // a board that declared the second used to say "not asked yet" about the first — which the page
  // had in fact just received.
  return bare.length > 1 ? bare.replace(/\/+$/, '') : bare;
}

export function recordBody(path: string, body: unknown): void {
  if (body === undefined) return;
  const key = bodyKey(path);
  if (NEVER.some((prefix) => key.startsWith(prefix))) return;
  // A body that cannot be serialised is not openable. Refuse it rather than hold a half-value.
  let size = 0;
  try {
    const json = JSON.stringify(body);
    if (json === undefined) return;
    size = json.length;
  } catch {
    return;
  }
  if (size > MAX_BYTES) return;
  if (!held.has(key) && held.size >= MAX_PATHS) {
    // Oldest key out. Map preserves insertion order, so the first key is the oldest write.
    const oldest = held.keys().next();
    if (!oldest.done) held.delete(oldest.value);
  }
  held.set(key, { at: Date.now(), body });
  listeners.forEach((fn) => fn());
}

/** The last successful body for `path`, or `null` when the page never received one. */
/** The newest held body whose path starts with `prefix` — for a detail route whose id varies. */
export function lastBodyLike(prefix: string): { readonly path: string; readonly held: HeldBody } | null {
  let best: { path: string; held: HeldBody } | null = null;
  held.forEach((value, key) => {
    if (!key.startsWith(prefix)) return;
    if (!best || value.at >= best.held.at) best = { path: key, held: value };
  });
  return best;
}

export function lastBody(path: string): HeldBody | null {
  return held.get(bodyKey(path)) ?? null;
}

/** Subscribe to arrivals. Returns the unsubscribe function. */
export function subscribeBodies(fn: () => void): () => void {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}

/** Tests only: forget everything held. */
export function resetLastBodies(): void {
  held.clear();
  listeners.clear();
}


/**
 * One Idempotency-Key per order ticket (CLAUDE.md "An ambiguous broker outcome
 * keeps the Idempotency-Key reserved"; MASTER_OUTSTANDING §A31 item 7).
 *
 * The order route has supported `Idempotency-Key` since 2026-11-11, but the
 * ticket never sent one, so its protection did not reach anyone using the app:
 * a timeout followed by a second click placed a second order on top of a first
 * one the venue may already have filled.
 *
 * The rule here:
 *   - the same ticket (same symbol, side, type, size, prices) reuses its key
 *     until its outcome is KNOWN, so a retry after a timeout reaches the
 *     server's "outcome UNKNOWN, do not retry" answer instead of the broker;
 *   - a known outcome (the server answered 2xx, or refused the order for a
 *     reason other than an unknown outcome) forgets the key, so placing the
 *     same order again on purpose is a new order;
 *   - a changed ticket is a new order with a new key.
 *
 * Keys live in memory only. They are never written to browser storage
 * (lib/continuity.ts refuses an idempotency field), so a reload forgets them;
 * the server still holds the reservation for 24 hours.
 */

const pending = new Map<string, string>();

function newKey(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto;
  if (c && typeof c.randomUUID === 'function') return `ticket-${c.randomUUID()}`;
  // Fallback where randomUUID is missing (insecure origin): 128 random bits.
  const bytes = new Uint8Array(16);
  c!.getRandomValues(bytes);
  return `ticket-${Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('')}`;
}

/** The key for this ticket: the pending one if its outcome is unknown, else a new one. */
export function orderKeyFor(ticket: string): string {
  const existing = pending.get(ticket);
  if (existing) return existing;
  const key = newKey();
  pending.set(ticket, key);
  return key;
}

/** Was the last attempt for this ticket left with an unknown outcome? */
export function ticketOutcomeUnknown(ticket: string): boolean {
  return pending.has(ticket);
}

/**
 * Whether a failed submit leaves the outcome UNKNOWN (keep the key) or KNOWN
 * (forget it). Unknown: no answer at all (timeout, dropped connection), or the
 * server's own unknown-outcome answers (502, 504, and the 409 it gives a retry
 * of a key it holds as unknown).
 */
export function submitOutcomeUnknown(err: unknown): boolean {
  const e = err as { response?: { status?: number; data?: { detail?: unknown } }; request?: unknown } | null;
  if (!e) return false;
  if (!e.response) return Boolean(e.request);
  const status = e.response.status;
  if (status === 502 || status === 504) return true;
  if (status === 409) {
    const d = e.response.data?.detail;
    const text = typeof d === 'string' ? d : JSON.stringify(d ?? '');
    return /unknown/i.test(text);
  }
  return false;
}

/** Record how the attempt ended. */
export function settleOrderKey(ticket: string, outcomeUnknown: boolean): void {
  if (!outcomeUnknown) pending.delete(ticket);
}

/** Test seam only. */
export function _resetOrderKeys(): void {
  pending.clear();
}

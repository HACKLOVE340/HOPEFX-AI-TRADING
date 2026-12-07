/**
 * PORT_PLAN step 2: one shared poll of `GET /api/ai/presence/signals`.
 *
 * The face (PresenceStage, PresenceAnywhere) and the presence world all read
 * the signals route. Each mount used to start its own poller, so two readers
 * doubled the load on a superadmin-only, rate-limited route (B-5). The store
 * fetches once for every subscriber, re-reads on the `presence_signals_changed`
 * push, and keeps the HTTP outcome so a 429 is shown as "rate limited", never
 * as data or as an empty list.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  PRESENCE_SIGNALS_EVENT, SIGNALS_URL, readSignalsSnapshot, resetSignalsStoreForTests, subscribeSignals,
} from '../hub/presenceSignals';

const flush = () => new Promise((r) => setTimeout(r, 0));

function fetcherReturning(status: number, body: unknown) {
  return vi.fn(async () => ({ ok: status >= 200 && status < 300, status, json: async () => body }) as unknown as Response);
}

afterEach(() => resetSignalsStoreForTests());

describe('presence signals: one shared poll for every reader', () => {
  it('two subscribers cause one fetch, and both see the same snapshot', async () => {
    const f = fetcherReturning(200, { visible_to_role: 'superadmin' });
    const a = vi.fn();
    const b = vi.fn();
    const offA = subscribeSignals(a, f as unknown as typeof fetch);
    const offB = subscribeSignals(b, f as unknown as typeof fetch);
    await flush();
    expect(f).toHaveBeenCalledTimes(1);
    expect((f.mock.calls[0] as unknown[] | undefined)?.[0]).toBe(SIGNALS_URL);
    expect(a).toHaveBeenCalled();
    expect(b).toHaveBeenCalled();
    expect(readSignalsSnapshot()?.status).toBe(200);
    offA();
    offB();
  });

  it('a push frame re-reads once for all subscribers', async () => {
    const f = fetcherReturning(200, {});
    const off1 = subscribeSignals(() => {}, f as unknown as typeof fetch);
    const off2 = subscribeSignals(() => {}, f as unknown as typeof fetch);
    await flush();
    window.dispatchEvent(new Event(PRESENCE_SIGNALS_EVENT));
    await flush();
    expect(f).toHaveBeenCalledTimes(2);
    off1();
    off2();
  });

  it('a 429 is kept as an outcome with no body, never as data', async () => {
    const f = fetcherReturning(429, { detail: 'slow down' });
    const off = subscribeSignals(() => {}, f as unknown as typeof fetch);
    await flush();
    const snap = readSignalsSnapshot();
    expect(snap?.status).toBe(429);
    expect(snap?.body).toBeNull();
    off();
  });

  it('a network failure is recorded as such', async () => {
    const f = vi.fn(async () => { throw new Error('offline'); });
    const off = subscribeSignals(() => {}, f as unknown as typeof fetch);
    await flush();
    expect(readSignalsSnapshot()?.network).toBe(true);
    expect(readSignalsSnapshot()?.body).toBeNull();
    off();
  });

  it('the last unsubscribe stops the poll', async () => {
    vi.useFakeTimers();
    try {
      const f = fetcherReturning(200, {});
      const off = subscribeSignals(() => {}, f as unknown as typeof fetch);
      await vi.advanceTimersByTimeAsync(0);
      off();
      await vi.advanceTimersByTimeAsync(60_000);
      expect(f).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});

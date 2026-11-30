/**
 * The presence world's adapter (PORT_PLAN step 1): the 22 checks of the
 * prototype's `source/proto/test_adapter.cjs`, ported to vitest against the
 * same REAL route output (`fixtures/presence_route_fixtures.json`, produced by
 * running the routes; see its `_provenance`).
 *
 * One deliberate change from the prototype (directive 50: everything the world
 * shows is real and measured). The prototype marked the market and the unbound
 * panels `mock` with a MOCK marker. A production screen may not show a mock, so
 * those checks keep their invariant (value null, never a quote, a reason shown)
 * but expect `unavailable` / `unmeasured` with an "Unavailable: ..." or
 * "Unmeasured: ..." reason, and the market now reads the measured block of
 * `GET /api/ai-core/presence`, which the shipped presence already reads.
 */
import { describe, expect, it } from 'vitest';

import F from './fixtures/presence_route_fixtures.json';
import {
  httpOutcome, mapBlock, mapChatStatus, mapMarket, mapNotices, mapSignals, notBound, toPanels,
  UNBOUND_PANELS,
} from '../hub/presenceAdapter';

const now = (iso: string) => Date.parse(iso) + 1000;

describe('presence world adapter: signals route (real output)', () => {
  const e = mapSignals(F.signals_empty_process, now(F.signals_empty_process.observed_at));

  it('1. empty process: refusals is a LIVE empty list, not absent', () => {
    expect(e.denied).toBeUndefined();
    expect(e.refusals?.state).toBe('live');
    expect(e.refusals?.value).toEqual([]);
    expect(e.refusals?.atKnown).toBe(false);
  });

  it('2. empty process: latest_event and learning_loop are unmeasured with null value and a reason (never 0)', () => {
    for (const k of ['latest_event', 'learning_loop'] as const) {
      expect(e[k]?.state).toBe('unmeasured');
      expect(e[k]?.value).toBeNull();
      expect(e[k]?.reason.length).toBeGreaterThan(0);
    }
  });

  it('3. empty process: vision is measured "no provider", not a detection', () => {
    expect(e.vision?.state).toBe('live');
    expect((e.vision?.value as { available: boolean }).available).toBe(false);
    expect(e.vision?.reason.length).toBeGreaterThan(0);
  });

  it('4. empty process: risk is unmeasured', () => {
    expect(e.risk?.state).toBe('unmeasured');
    expect(e.risk?.value).toBeNull();
  });

  it('5. unrecorded refusal sources stay "unrecorded", two rows, never zero', () => {
    expect(e.unrecorded).toHaveLength(2);
    for (const r of e.unrecorded ?? []) {
      expect(r.state).toBe('unrecorded');
      expect(r.reason.length).toBeGreaterThan(0);
    }
  });

  const r = mapSignals(F.signals_one_refusal, now(F.signals_one_refusal.observed_at));

  it('6. one refusal: refusals live with the item, source ai.ledger.decisions and age kept', () => {
    expect(r.refusals?.state).toBe('live');
    expect((r.refusals?.value as Array<{ refused_by: string }>)[0]?.refused_by).toBe('daily_loss_limit');
    expect(r.refusals?.source).toBe('ai.ledger.decisions');
    expect(r.refusals?.age_ms).toBeGreaterThanOrEqual(0);
  });

  it('7. one refusal: latest_event is a refusal by risk.manager', () => {
    const v = r.latest_event?.value as { kind: string; actor: string };
    expect(v.kind).toBe('refusal');
    expect(v.actor).toBe('risk.manager');
  });

  it('8. a measured block older than the adapter ttl becomes stale (the route supplies no ttl)', () => {
    const late = mapSignals(F.signals_one_refusal, Date.parse(F.signals_one_refusal.observed_at) + 10 * 60 * 1000);
    expect(late.refusals?.state).toBe('stale');
    expect(late.refusals?.value).not.toBeNull();
  });

  it('9. risk measured block: live with headroom 0.4 and nested status ok', () => {
    const rb = mapBlock(F.risk_measured_block, F.risk_measured_block.at, Date.parse(F.risk_measured_block.at), 30);
    expect(rb.state).toBe('live');
    expect((rb.value as { headroom: number }).headroom).toBe(0.4);
    expect((rb.value as { status: string }).status).toBe('ok');
  });

  it('10. risk absent block: unmeasured, null, reason shown verbatim', () => {
    const ra = mapBlock(F.risk_absent_block, null, Date.now(), 30);
    expect(ra.state).toBe('unmeasured');
    expect(ra.value).toBeNull();
    expect(ra.reason).toBe('no equity');
  });

  it('11. vision with a provider: live, available true, provider list kept', () => {
    const vb = mapBlock(F.vision_available_block, null, Date.now(), 30);
    expect(vb.state).toBe('live');
    expect((vb.value as { available: boolean; providers: string[] }).available).toBe(true);
    expect((vb.value as { providers: string[] }).providers[0]).toBe('ocr');
  });

  it('12. a body not visible to superadmin is treated as denied, no data', () => {
    const den = mapSignals({ ...F.signals_one_refusal, visible_to_role: 'admin' }, Date.now());
    expect(den.denied?.state).toBe('denied');
    expect(den.refusals).toBeUndefined();
  });
});

describe('presence world adapter: freshness is the age of the READ, not of the event', () => {
  it('a refusal recorded 10 minutes ago, read just now, is live (a quiet ledger is not a stale one)', () => {
    const readAt = '2026-11-30T12:00:00+00:00';
    const body = {
      ...F.signals_one_refusal,
      observed_at: readAt,
      refusals: { ...F.signals_one_refusal.refusals, at: '2026-11-30T11:50:00+00:00', age_ms: 600_000 },
      latest_event: { ...F.signals_one_refusal.latest_event, at: '2026-11-30T11:50:00+00:00', age_ms: 600_000 },
    };
    const s = mapSignals(body, Date.parse(readAt) + 1000);
    expect(s.refusals?.state).toBe('live');
    expect(s.latest_event?.state).toBe('live');
    expect(s.refusals?.age_ms).toBe(600_000);
  });
});

describe('presence world adapter: HTTP outcomes', () => {
  it('13. 401/403 denied; 404, 429, 5xx unavailable; never live', () => {
    const codes = Object.fromEntries([401, 403, 404, 429, 500, 503].map((s) => [s, httpOutcome({ status: s }, 'x')]));
    expect(codes[401]?.state).toBe('denied');
    expect(codes[403]?.state).toBe('denied');
    for (const s of [404, 429, 500, 503]) expect(codes[s]?.state).toBe('unavailable');
    for (const c of Object.values(codes)) expect(c?.value).toBeNull();
  });

  it('14. HTTP 200 is not mapped by httpOutcome (the body is)', () => {
    expect(httpOutcome({ status: 200 }, 'x')).toBeNull();
  });

  it('15. network failure and timeout are unavailable with their own text', () => {
    expect(httpOutcome({ network: true }, 'x')?.state).toBe('unavailable');
    expect(httpOutcome({ network: true }, 'x')?.reason).toMatch(/cannot reach/);
    expect(httpOutcome({ timeout_s: 5 }, 'x')?.reason).toMatch(/no answer in 5 s/);
  });
});

describe('presence world adapter: chat status and notices (real output)', () => {
  it('16. chat status, no model reachable: live, ready false, a detail is carried, the fallback is not a language model', () => {
    const c = mapChatStatus(F.chat_status_default_environment, now(F.chat_status_default_environment.checked_at));
    expect(c.state).toBe('live');
    const v = c.value as { ready: boolean; detail: string; fallback_is_language_model: boolean };
    expect(v.ready).toBe(false);
    expect(v.detail).toBeTruthy();
    expect(v.fallback_is_language_model).toBe(false);
  });

  it('17. chat status without a boolean "ready" is unavailable', () => {
    expect(mapChatStatus({}, Date.now()).state).toBe('unavailable');
  });

  it('18. notices: one amber notice with its figures', () => {
    const n = mapNotices(F.chat_notices_one_amber);
    expect(n.state).toBe('live');
    const v = n.value as unknown as Array<{ level: string; figures: { limit_pct: number } }>;
    expect(v).toHaveLength(1);
    expect(v[0]?.level).toBe('amber');
    expect(v[0]?.figures.limit_pct).toBe(5);
  });

  it('19. notices: an empty list is live-empty with a reason', () => {
    const n = mapNotices({ notices: [] });
    expect(n.state).toBe('live');
    expect(n.value).toEqual([]);
    expect(n.reason.length).toBeGreaterThan(0);
  });
});

describe('presence world adapter: market and unbound panels (directive 50: no mock on screen)', () => {
  it('20. MARKET without a measured symbol: unmeasured, value null, never a quote, never MOCK', () => {
    for (const block of [undefined, null, { status: 'measured', value: { symbol: null } }, { status: 'absent', value: null, reason: 'x' }]) {
      const m = mapMarket(block);
      expect(m.state).not.toBe('live');
      expect(m.value).toBeNull();
      expect(m.reason).toMatch(/^(Unmeasured|Unavailable): /);
      expect(JSON.stringify(m)).not.toMatch(/MOCK/);
    }
    const live = mapMarket({ status: 'measured', value: { symbol: 'XAUUSD', freshness: 'live', live_count: 1, universe_size: 8 } });
    expect(live.state).toBe('live');
    expect((live.value as { symbol: string }).symbol).toBe('XAUUSD');
  });

  it('21. toPanels: every panel without a real source is unavailable with a reason and a null value, never mock', () => {
    const P = toPanels({ signals: F.signals_one_refusal, chat: F.chat_status_default_environment, notices: F.chat_notices_one_amber }, now(F.signals_one_refusal.observed_at));
    for (const k of UNBOUND_PANELS) {
      expect(P[k].state).toBe('unavailable');
      expect(P[k].value).toBeNull();
      expect(P[k].reason).toMatch(/^Unavailable: /);
    }
    expect(JSON.stringify(P)).not.toMatch(/MOCK|"mock"/);
    expect(notBound('attacks').reason).toMatch(/^Unavailable: /);
  });

  it('22. toPanels: a denied signals body denies every signals panel and the market still says why it has no value', () => {
    const P = toPanels({ signals: { visible_to_role: 'user' } }, Date.now());
    for (const k of ['presence', 'refusals', 'risk', 'learning'] as const) expect(P[k].state).toBe('denied');
    expect(P.market.state).not.toBe('live');
    expect(P.market.value).toBeNull();
  });
});

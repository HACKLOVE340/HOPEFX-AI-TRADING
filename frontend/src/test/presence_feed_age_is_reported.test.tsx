/**
 * A stale plane says how stale, because the store already knows.
 *
 * `PlaneFacts.feedAgeSeconds` was the third field of that interface nothing
 * supplied, so `stateReason` fell through to its honest fallback — *"This feed
 * has stopped updating; the time of the last update was not recorded."* — while
 * `store.lastDataAt` was holding the timestamp the whole time. Being honest
 * about not knowing is right; not looking is not.
 *
 * The other half is the rule the fallback exists for: with no timestamp, the
 * panel still must not say "0s ago".
 */

import { describe, expect, it, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';

import { humanAge, sourcesFromPlane, stateReason } from '../hub/presence/panelField';

vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
    speaking: false, listening: false, sttSupported: false, transcript: '', status: null,
  }),
}));

beforeEach(() => {
  localStorage.clear();
  vi.useRealTimers();
  Object.defineProperty(window, 'innerWidth', { value: 1600, configurable: true, writable: true });
});

async function renderStale(lastDataAt: number | null, feedFreshness: string | null = null) {
  const { useStore } = await import('../store');
  useStore.setState({ wsStatus: 'connected', feedStale: true, lastDataAt, aiJobs: {} } as never);
  const { PresencePanel } = await import('../components/ai/PresencePanel');
  // The ambient field is the command_center composition (ADR 0045); the
  // default face is the artwork.
  return render(<PresencePanel ready composition="command_center" providersReachable={1} riskHeadroom={0.7} feedFreshness={feedFreshness} />);
}

describe('an age with a timestamp behind it', () => {
  it('renders the measured age in the operator’s units', async () => {
    await renderStale(Date.now() - 125_000);
    expect(screen.getAllByText(/Last refreshed 2m ago\. Values are old\./).length).toBeGreaterThan(0);
  });

  it('says the time was not recorded when there is no timestamp', async () => {
    await renderStale(null);
    expect(screen.getAllByText(/the time of the last update was not recorded/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/Last refreshed 0s ago/)).toBeNull();
  });

  it('never turns an absent or nonsense age into a number', () => {
    const stale = { state: 'stale' as const };
    expect(stateReason(stale, 'Presence')).toMatch(/not recorded/);
    expect(stateReason({ state: 'stale', ageSeconds: Number.NaN }, 'Presence')).toMatch(/an unknown time/);
    expect(stateReason({ state: 'stale', ageSeconds: -5 }, 'Presence')).toMatch(/an unknown time/);
  });

  it('formats the age it was given, including ages past an hour', () => {
    expect(humanAge(12)).toBe('12s');
    expect(humanAge(600)).toBe('10m');
    expect(humanAge(7200)).toBe('2h');
  });

  it('takes the data layer’s word for the feed when the client watchdog has none', async () => {
    // `feedStale` is the client's own comparison and needs a tick to compare
    // against. A process that has never received one reads as fresh; the server
    // does not. The plane must believe the server.
    const { useStore } = await import('../store');
    useStore.setState({ wsStatus: 'connected', feedStale: false, lastDataAt: null, aiJobs: {} } as never);
    const { PresencePanel } = await import('../components/ai/PresencePanel');
    render(<PresencePanel ready composition="command_center" providersReachable={1} riskHeadroom={0.7} feedFreshness="outage" />);
    expect(screen.getAllByText(/The data layer reports the feed as outage\./).length).toBeGreaterThan(0);
  });

  it('leaves a healthy feed alone', () => {
    const facts = { feedStale: false, feedFreshness: 'healthy', marketSymbol: 'XAUUSD' };
    expect(sourcesFromPlane(facts).presence).toEqual({ state: 'ok' });
    expect(sourcesFromPlane(facts).market).toEqual({ state: 'ok' });
  });

  it('reads degraded and outage as stale, and an unread verdict as neither', () => {
    for (const verdict of ['degraded', 'outage']) {
      expect(sourcesFromPlane({ feedFreshness: verdict }).presence.state).toBe('stale');
    }
    expect(sourcesFromPlane({ feedFreshness: undefined }).presence.state).toBe('ok');
    expect(sourcesFromPlane({}).presence.state).toBe('ok');
  });

  it('prefers a measured age to the server’s reason, and an outage to a missing symbol', () => {
    const aged = sourcesFromPlane({ feedFreshness: 'outage', feedAgeSeconds: 90 });
    expect(aged.presence).toMatchObject({ state: 'stale', ageSeconds: 90 });
    expect(stateReason({ state: 'stale', ageSeconds: 90 }, 'Presence')).toMatch(/Last refreshed 2m ago/);
    // No quote and an outage: the operator is told why, not that nothing arrived.
    expect(sourcesFromPlane({ feedFreshness: 'outage' }).market).toMatchObject({ state: 'stale' });
    expect(sourcesFromPlane({ feedFreshness: 'healthy', marketSymbol: null }).market).toMatchObject({ state: 'empty' });
  });

  it('keeps a stale plane stale, whatever the age says', () => {
    expect(sourcesFromPlane({ feedStale: true, feedAgeSeconds: 30 }).presence).toEqual({ state: 'stale', ageSeconds: 30 });
    expect(sourcesFromPlane({ feedStale: false, feedAgeSeconds: 30 }).presence).toEqual({ state: 'ok' });
  });
});

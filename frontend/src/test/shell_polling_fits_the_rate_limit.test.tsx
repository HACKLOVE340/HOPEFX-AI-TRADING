/**
 * The app shell's background polling fits inside the per-user rate limit
 * (audit T-02, 2026-12-07).
 *
 * Measured on a live server: every authenticated page made 74-79 API calls a
 * minute while idle, against a 120/minute/user limit, so a second tab or a few
 * clicks produced 429s on the trading and risk reads the page needs. Nearly all
 * of it is `useBootstrapData`, mounted once by the shell, so this mounts exactly
 * that and counts the calls a real minute of fake time makes.
 *
 * It also pins that polling stops while the tab is hidden, and that the shell
 * does not poll the security self-healer for a trader (that route is an
 * operator's, audit S-01).
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, act } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const calls: string[] = [];

vi.mock('../lib/api', () => {
  // Every API object is a proxy whose every method records its call and
  // answers an empty success, so whatever the shell polls is counted.
  const apiObject = (name: string) => new Proxy({}, {
    get: (_t, method: string) => async () => {
      calls.push(`${name}.${method}`);
      return { data: {} };
    },
  });
  const names = [
    'dataLayerApi', 'performanceApi', 'tradingApi', 'signalsApi', 'mlExtendedApi', 'calendarApi',
    'newsApi', 'regimeApi', 'positionSizingApi', 'drawdownApi', 'allocatorApi',
    'signalEngineApi', 'llmApi', 'securityHealingApi', 'profilesListApi',
  ];
  return Object.fromEntries(names.map((n) => [n, apiObject(n)]));
});

// Rehydration from browser storage is what flips this in the app; the test
// starts after it, as the shell does on every page after the first.
vi.mock('../store', async (orig) => ({ ...(await orig<typeof import('../store')>()), useHasHydrated: () => true }));

import { useBootstrapData } from '../hooks/useOrchestratorData';
import { useStore } from '../store';

function Shell() {
  useBootstrapData();
  return null;
}

function signIn(role: string) {
  useStore.setState({
    isAuthenticated: true,
    token: 't',
    user: { id: 'u1', username: role, role, plan: 'elite' } as never,
  } as never);
}

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><Shell /></QueryClientProvider>);
}

async function advance(ms: number) {
  // Step in small slices so query timers and the promises they start settle.
  for (let t = 0; t < ms; t += 1_000) {
    await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
  }
}

let hidden = false;

beforeEach(() => {
  calls.length = 0;
  hidden = false;
  vi.useFakeTimers({ shouldAdvanceTime: false });
  Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => (hidden ? 'hidden' : 'visible') });
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => hidden });
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the shell polls within the rate limit', () => {
  it('a trader idle for a minute makes well under half the 120/minute allowance', async () => {
    signIn('user');
    const view = mount();
    await advance(10_000); // let the bootstrap burst finish
    calls.length = 0;
    await advance(60_000);
    view.unmount();
    // Under 60 leaves room for a second tab of the same user plus the page's
    // own reads; the shell made about 75 before this change.
    expect(calls.length, `per-minute calls: ${calls.length}`).toBeLessThanOrEqual(50);
  });

  it('a trader does not poll the security self-healer', async () => {
    signIn('user');
    const view = mount();
    await advance(70_000);
    view.unmount();
    expect(calls.filter((c) => c.startsWith('securityHealingApi.'))).toEqual([]);
  });

  it('nothing polls while the tab is hidden', async () => {
    signIn('user');
    const view = mount();
    await advance(10_000);
    hidden = true;
    document.dispatchEvent(new Event('visibilitychange'));
    calls.length = 0;
    await advance(60_000);
    view.unmount();
    expect(calls).toEqual([]);
  });
});

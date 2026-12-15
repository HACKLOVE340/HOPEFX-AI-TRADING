/**
 * The global status strip (INSTITUTIONAL_PAGE_STANDARD §C, batch 0) shows
 * only what its routes measured.
 *
 * Before this change there was no strip: a trader on any page outside
 * /trading-terminal could not see whether the deployment was paper or live,
 * whether the kill switch was on, or how old the feed and model were. These
 * cases pin that each item reads its own route, that a missing answer is
 * "Unavailable" (never a green default), and that live mode gets a loud banner.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

const killSwitchStatus = vi.fn();
const mlHealth = vi.fn();

vi.mock('../hooks/useApi', () => ({
  botApi: { killSwitchStatus: () => killSwitchStatus() },
  mlApi: { health: () => mlHealth() },
}));

import { StatusStrip } from '../components/system/StatusStrip';
import {
  engineItem, killSwitchItem, modelItem, feedItem, modeItem, connectionItem,
} from '../lib/statusStrip';
import { useStore } from '../store';

type FetchAnswer = { ok: boolean; status: number; body: unknown };
let answers: Record<string, FetchAnswer> = {};

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><StatusStrip /></QueryClientProvider>);
}

beforeEach(() => {
  answers = {
    '/api/health/live': { ok: true, status: 200, body: { trading_mode: 'paper' } },
    '/health': { ok: true, status: 200, body: { components: { engine: 'stopped' } } },
  };
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const a = answers[url];
    if (!a) throw new Error(`unexpected fetch ${url}`);
    return { ok: a.ok, status: a.status, json: async () => a.body } as Response;
  }));
  killSwitchStatus.mockResolvedValue({ data: { active: false, reason: null } });
  mlHealth.mockResolvedValue({ data: { model_loaded: true, last_trained_at: new Date(Date.now() - 151 * 86_400_000).toISOString() } });
  useStore.setState({
    isAuthenticated: true, token: 't', wsStatus: 'connected', lastDataAt: Date.now(), feedStale: false,
    user: { id: 'u1', username: 'trader', role: 'user', plan: 'elite' },
  } as never);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('the status strip', () => {
  it('shows every item from its own route', async () => {
    mount();
    await waitFor(() => expect(screen.getByTestId('status-strip-mode').textContent).toContain('Paper'));
    await waitFor(() => expect(screen.getByTestId('status-strip-engine').textContent).toContain('Idle'));
    await waitFor(() => expect(screen.getByTestId('status-strip-kill-switch').textContent).toContain('Off'));
    await waitFor(() => expect(screen.getByTestId('status-strip-model').textContent).toContain('151 days'));
    expect(screen.getByTestId('status-strip-model').getAttribute('data-tone')).toBe('warn');
    expect(screen.getByTestId('status-strip-connection').textContent).toContain('Connected');
    expect(screen.getByTestId('status-strip-kill-switch').getAttribute('title')).toContain('/api/kill-switch/status');
    expect(screen.queryByTestId('live-mode-banner')).toBeNull();
  });

  it('says Unavailable, not a green default, when the routes do not answer', async () => {
    answers['/health'] = { ok: false, status: 503, body: {} };
    killSwitchStatus.mockRejectedValue({ response: { status: 500 } });
    mlHealth.mockRejectedValue({ response: { status: 503 } });
    mount();
    await waitFor(() => expect(screen.getByTestId('status-strip-engine').textContent).toContain('Unavailable — HTTP 503'));
    await waitFor(() => expect(screen.getByTestId('status-strip-kill-switch').textContent).toContain('Unavailable — HTTP 500'));
    await waitFor(() => expect(screen.getByTestId('status-strip-model').textContent).toContain('Unavailable — HTTP 503'));
    for (const k of ['engine', 'kill-switch', 'model']) {
      expect(screen.getByTestId(`status-strip-${k}`).getAttribute('data-tone')).toBe('unknown');
    }
  });

  it('an active kill switch is shown with its reason', async () => {
    killSwitchStatus.mockResolvedValue({ data: { active: true, reason: 'drawdown breach' } });
    mount();
    await waitFor(() => expect(screen.getByTestId('status-strip-kill-switch').textContent).toContain('ACTIVE — drawdown breach'));
    expect(screen.getByTestId('status-strip-kill-switch').getAttribute('data-tone')).toBe('alert');
  });

  it('live mode puts up a loud banner', async () => {
    answers['/api/health/live'] = { ok: true, status: 200, body: { trading_mode: 'live' } };
    mount();
    await waitFor(() => expect(screen.getByTestId('live-mode-banner')).toBeTruthy());
    expect(screen.getByTestId('status-strip-mode').textContent).toContain('LIVE');
  });

  it('shows nothing to a signed-out visitor', () => {
    useStore.setState({ isAuthenticated: false, token: null } as never);
    mount();
    expect(screen.queryByTestId('status-strip')).toBeNull();
  });
});

describe('status strip readings', () => {
  const now = Date.parse('2026-12-14T10:00:00Z');

  it('an unknown mode is never paper', () => {
    expect(modeItem(null, null).tone).toBe('unknown');
    expect(modeItem(null, null).value).toMatch(/^Unavailable/);
  });

  it('engine states map to words, an unreported engine is unavailable', () => {
    expect(engineItem('healthy', null).value).toBe('Running');
    expect(engineItem('degraded', null).tone).toBe('alert');
    expect(engineItem(undefined, 'HTTP 503').value).toBe('Unavailable — HTTP 503');
  });

  it('a kill-switch answer without a boolean is not read as off', () => {
    expect(killSwitchItem({ active: 'no' }, null).tone).toBe('unknown');
    expect(killSwitchItem({}, null).value).toMatch(/^Unavailable/);
  });

  it('a model with no training date is unavailable, not zero days old', () => {
    expect(modelItem({ model_loaded: true, last_trained_at: null }, null, now).value)
      .toBe('Unavailable — no training date recorded');
    expect(modelItem({ model_loaded: false }, null, now).value).toBe('No model loaded');
    expect(modelItem({ last_trained_at: '2026-12-01T10:00:00Z' }, null, now)).toMatchObject({ value: '13 days', tone: 'ok' });
  });

  it('a feed with no frame is not live, an old frame is stale', () => {
    expect(feedItem(null, false, now).tone).toBe('unknown');
    expect(feedItem(now - 45_000, true, now)).toMatchObject({ value: 'Stale · 45s', tone: 'warn' });
    expect(feedItem(now - 3_000, true, now)).toMatchObject({ value: 'Live · 3s', tone: 'ok' });
  });

  it('a socket that is not connected is not green', () => {
    expect(connectionItem('reconnecting').tone).toBe('warn');
    expect(connectionItem(null).value).toBe('Offline');
  });
});

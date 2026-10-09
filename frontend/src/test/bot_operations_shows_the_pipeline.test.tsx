/**
 * Bot Operations must show the bot operating, and must not pretend.
 *
 * Measured 2026-10-08 against the running stack: every market and trade table
 * is empty, the engine reports `standby` / `mode: paper` / `auto_trade: false`,
 * and the live gate blocks on its first failing check —
 * `model_eligibility: XAUUSD: LEAKAGE_CONTAMINATED`. The page has to render
 * exactly that state: a pipeline whose blocked and idle stages name their
 * reasons, and empty states that say why they are empty.
 *
 * A page that fell back to "Loading…" or showed a zero without explanation
 * would be the same defect the owner reported on the landing page — a number
 * with nothing behind it.
 */

import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const engineMock = vi.fn();
const gateMock = vi.fn();
const killMock = vi.fn();
const accountMock = vi.fn();
const positionsMock = vi.fn();
const ordersMock = vi.fn();
const tradesMock = vi.fn();
const pricesMock = vi.fn();
const latestMock = vi.fn();
const engineStatusMock = vi.fn();
const pauseMock = vi.fn();
const resumeMock = vi.fn();
const killSwitchMock = vi.fn();
const startPaperMock = vi.fn();

vi.mock('../hooks/useApi', () => ({
  botApi: {
    engine: (...a: unknown[]) => engineMock(...a),
    gate: (...a: unknown[]) => gateMock(...a),
    killSwitchStatus: (...a: unknown[]) => killMock(...a),
    engineStatus: (...a: unknown[]) => engineStatusMock(...a),
    pauseTrading: (...a: unknown[]) => pauseMock(...a),
    resumeTrading: (...a: unknown[]) => resumeMock(...a),
    killSwitch: (...a: unknown[]) => killSwitchMock(...a),
    startPaper: (...a: unknown[]) => startPaperMock(...a),
  },
  signalsApi: {
    engine: (...a: unknown[]) => engineMock(...a),
    latest: (...a: unknown[]) => latestMock(...a),
  },
  tradingApi: {
    account: (...a: unknown[]) => accountMock(...a),
    positions: (...a: unknown[]) => positionsMock(...a),
    orders: (...a: unknown[]) => ordersMock(...a),
    trades: (...a: unknown[]) => tradesMock(...a),
    prices: (...a: unknown[]) => pricesMock(...a),
  },
}));

import BotOperations from '../pages/BotOperations';
import { useStore } from '../store';

const ok = (data: unknown) => Promise.resolve({ data });

function setRole(role: string | null) {
  useStore.setState({
    token: role ? 't' : null,
    isAuthenticated: !!role,
    user: role ? ({ id: 'u', email: 'a@b.c', username: 'x', role } as never) : (null as never),
  });
}

function renderPage() {
  return render(
    <MemoryRouter>
      <BotOperations />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  [engineMock, gateMock, killMock, accountMock, positionsMock, ordersMock, tradesMock,
    pricesMock, latestMock, engineStatusMock, pauseMock, resumeMock, killSwitchMock, startPaperMock]
    .forEach((m) => m.mockReset());

  // The measured live state, verbatim where it matters.
  engineMock.mockImplementation(() => ok({
    engine: {
      ml_available: true, symbols: ['XAUUSD'], interval_seconds: 60, auto_trade: false,
      phase1_mtf: { is_ready: false, h4_bars: 0, d1_bars: 0 }, phase2_anomaly: { fitted: false },
    },
  }));
  gateMock.mockImplementation(() => ok({
    allowed: false,
    reason: '[model_eligibility] Live model eligibility BLOCKED: XAUUSD: LEAKAGE_CONTAMINATED — active model is explicitly marked as trained/evaluated on leakage-contaminated evidence',
    checked_at: new Date().toISOString(),
    checks: {
      config_consistency: { passed: true, message: 'Trading-mode config consistent' },
      kill_switch: { passed: true, message: 'Kill-switch inactive' },
      paper_clock: { passed: false, message: 'Paper clock incomplete: 0/30 days' },
      model_eligibility: {
        passed: false,
        message: 'Live model eligibility BLOCKED: XAUUSD: LEAKAGE_CONTAMINATED — active model is explicitly marked as trained/evaluated on leakage-contaminated evidence',
      },
    },
  }));
  killMock.mockImplementation(() => ok({ active: false, reason: '', deactivation_token_configured: true }));
  pricesMock.mockImplementation(() => ok({
    XAUUSD: { bid: 3299.85, ask: 3300.15, last: 3300.0, timestamp: Date.now() / 1000 },
  }));
  accountMock.mockImplementation(() => ok({
    account_id: 'a', balance: 100000, equity: 100000, margin_free: 100000,
    daily_pnl: 0, total_pnl: 0, open_trades: 0, win_rate: null,
  }));
  positionsMock.mockImplementation(() => ok([]));
  ordersMock.mockImplementation(() => ok({ orders: [], count: 0, total: 0, offset: 0, limit: 20 }));
  tradesMock.mockImplementation(() => ok({ trades: [], count: 0, offset: 0, limit: 20 }));
  latestMock.mockImplementation(() => ok({ signals: [], count: 0 }));
  engineStatusMock.mockImplementation(() => ok({
    status: 'standby', running: false, mode: 'paper', uptime_seconds: 381,
    last_signal_at: null, positions_open: 0, heartbeat_ok: true, kill_switch_active: false,
  }));
});

afterEach(() => { cleanup(); setRole(null); });

describe('Bot Operations', () => {
  it('shows the pipeline idle, with each stage saying why', async () => {
    setRole('trader');
    renderPage();

    // The feed is live — the one stage that is.
    expect(await screen.findByText(/XAUUSD \$3,300\.00/)).toBeTruthy();

    // Signals publish, nothing auto-executes, and the page says so in words.
    expect(screen.getAllByText('Off').length).toBeGreaterThan(0);
    expect(screen.getByText(/signals published, not auto-executed/i)).toBeTruthy();

    // The gate is blocked and names the failing check — in the pipeline stage
    // and again in the checks list, which is why these are AllBy queries.
    expect(screen.getByText('Blocked')).toBeTruthy();
    expect(screen.getAllByText(/Model eligibility/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/LEAKAGE_CONTAMINATED/).length).toBeGreaterThanOrEqual(1);

    // Empty book, honestly explained — no zero dressed as a result.
    await waitFor(() => expect(screen.getByText(/Nothing settled yet/i)).toBeTruthy());
    expect(screen.getByText(/Flat\. No open positions/i)).toBeTruthy();
    expect(screen.getByText(/No orders\. With auto-trade off/i)).toBeTruthy();
  });

  it('offers engine controls only to a superadmin', async () => {
    setRole('trader');
    renderPage();
    await screen.findByText(/Flat\. No open positions/i);
    // A trader gets the explanation and the paper-account action, not the engine.
    expect(screen.getByText(/superadmin operations/i)).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Kill switch/i })).toBeNull();

    cleanup();
    setRole('superadmin');
    renderPage();
    await screen.findByText(/Flat\. No open positions/i);
    expect(screen.getByRole('button', { name: /Pause/i })).toBeTruthy();
    expect(screen.getByRole('button', { name: /Kill switch/i })).toBeTruthy();
  });

  it('reports the kill switch when it is active', async () => {
    setRole('superadmin');
    killMock.mockImplementation(() => ok({
      active: true,
      reason: 'risk_manager:OS_signal:SIGTERM',
      activated_at: new Date().toISOString(),
      deactivation_token_configured: true,
    }));
    renderPage();

    expect(await screen.findByText('Halted')).toBeTruthy();
    expect(screen.getAllByText(/risk_manager:OS_signal:SIGTERM/).length).toBeGreaterThan(0);
  });
});

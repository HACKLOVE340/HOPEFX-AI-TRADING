/**
 * The chat assistant can now look things up (Tier 3.1): the chart, the user's
 * risk snapshot, the user's balance — each through the platform's own endpoint,
 * as the user. The reply carries `tools: [{tool, ok, data, error}]`, and the
 * page renders each lookup inline under the answer, so the user sees the
 * numbers the model was given rather than only the model's sentence about them.
 *
 * What must hold: a chart says how old its last bar is (committed history is
 * months old); a refused lookup says it was refused and why, and shows no
 * numbers; nothing renders when no tool was called.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import React from 'react';

const send = vi.fn();
vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: {
    send: (...a: unknown[]) => send(...a),
    clearHistory: vi.fn().mockResolvedValue({}),
    status: vi.fn().mockResolvedValue({ data: {} }),
  },
}));
vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    sttSupported: false, ttsSupported: false, listening: false, transcript: '',
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: vi.fn(), stopListening: vi.fn(),
  }),
}));
vi.mock('../hub/presenceSummons', () => ({ summonPresence: vi.fn(), dismissPresence: vi.fn() }));

import AIChat from '../components/ai/AIChat';

// jsdom has no layout, so no scrollIntoView; the chat scrolls to its newest turn.
Element.prototype.scrollIntoView = vi.fn();

const ask = async (text: string) => {
  render(<AIChat sessionId="t" />);
  fireEvent.change(screen.getByLabelText('Message'), { target: { value: text } });
  fireEvent.click(screen.getByLabelText('Send'));
};

const bars = Array.from({ length: 30 }, (_, i) => ({ timestamp: 1_700_000_000 + i * 86400, open: 4000 + i, high: 4010 + i, low: 3990 + i, close: 4005 + i }));

describe('AIChat shows what the assistant looked up', () => {
  beforeEach(() => send.mockReset());

  it('renders a chart with its age', async () => {
    send.mockResolvedValue({ data: {
      response: 'Gold rose over the month.', provider: 'p', model: 'm',
      tools: [{ tool: 'assistant.market_chart', ok: true, error: null, data: {
        endpoint: '/api/trading/ohlcv/XAUUSD', bars,
        summary: { symbol: 'XAUUSD', timeframe: '1d', bars: 30, last_close: 4034, change_pct: 0.72, high: 4039, low: 3990, as_of: '2026-03-25T00:00:00+00:00', stale: true },
      } }],
    } });
    await ask('show me gold');
    const card = await screen.findByRole('region', { name: /XAUUSD/ });
    expect(within(card).getByRole('img', { name: /XAUUSD 1d closes/ })).toBeTruthy();
    expect(within(card).getByText(/4,034/)).toBeTruthy();
    expect(within(card).getAllByText(/2026-03-25/).length).toBeGreaterThan(0);
    expect(within(card).getByText(/not a live price/i)).toBeTruthy();
  });

  it('renders the risk snapshot the endpoint returned', async () => {
    send.mockResolvedValue({ data: {
      response: 'You have one position open.',
      tools: [{ tool: 'assistant.risk_status', ok: true, error: null, data: {
        endpoint: '/api/trading/risk', available: true,
        result: { equity: 4900, balance: 5000, daily_pnl: -100, max_drawdown: 1.2, open_positions: 1, open_risk_pct: 5, kill_switch: false, available: true },
      } }],
    } });
    await ask('what is my risk');
    const card = await screen.findByRole('region', { name: /risk/i });
    expect(within(card).getByText(/4,900/)).toBeTruthy();
    expect(within(card).getByText(/Open positions/)).toBeTruthy();
  });

  it('says a refused lookup was refused, and shows no numbers', async () => {
    send.mockResolvedValue({ data: {
      response: 'Your plan does not include the balance view.',
      tools: [{ tool: 'assistant.account_balance', ok: false, error: 'PLAN_LIMIT_EXCEEDED', data: {
        endpoint: '/api/billing/balance', status: 403, available: false,
        reason: { error: 'PLAN_LIMIT_EXCEEDED', message: 'This feature requires a Starter subscription or above.' },
      } }],
    } });
    await ask('balance?');
    const card = await screen.findByRole('region', { name: /balance/i });
    expect(within(card).getByText(/requires a Starter subscription/)).toBeTruthy();
    expect(within(card).queryByText(/\$|USD/)).toBeNull();
  });

  it('says when the balance was shown from a source the ledger cannot vouch for', async () => {
    // ADR 0028: the wallet ledger is authoritative, and an account it holds no
    // rows for is shown from the legacy source and labelled. The label must reach
    // the page, not stop at the API response.
    send.mockResolvedValue({ data: {
      response: 'Here is the balance.',
      tools: [{ tool: 'assistant.account_balance', ok: true, data: {
        endpoint: '/api/billing/balance', status: 200,
        result: {
          balance: 500, currency: 'USD', source: 'broker', balance_known: true,
          ledger_balance: null, ledger_authoritative: false, needs_reconciliation: true,
          sources_agree: null,
        },
      } }],
    } });
    await ask('balance?');
    const card = await screen.findByRole('region', { name: /balance/i });
    expect(within(card).getByText(/shown from the legacy source/)).toBeTruthy();
    expect(within(card).getByText('broker')).toBeTruthy();
  });

  it('does not label a reconciled account', async () => {
    send.mockResolvedValue({ data: {
      response: 'Here is the balance.',
      tools: [{ tool: 'assistant.account_balance', ok: true, data: {
        endpoint: '/api/billing/balance', status: 200,
        result: {
          balance: 120, currency: 'USD', source: 'wallet_ledger', balance_known: true,
          ledger_balance: 120, ledger_authoritative: true, needs_reconciliation: false,
          sources_agree: true,
        },
      } }],
    } });
    await ask('balance?');
    const card = await screen.findByRole('region', { name: /balance/i });
    expect(within(card).getByText(/^no$/)).toBeTruthy();
    expect(within(card).queryByText(/legacy source/)).toBeNull();
  });

  it('renders nothing extra when no tool was called', async () => {
    send.mockResolvedValue({ data: { response: 'Gold is a metal.', tools: [] } });
    await ask('what is gold');
    await screen.findByText('Gold is a metal.');
    expect(screen.queryByRole('region', { name: /Looked up/i })).toBeNull();
  });
});

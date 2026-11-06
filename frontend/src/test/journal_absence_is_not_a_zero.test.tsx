/**
 * F-49, the display half: an absent value is absent, not a zero.
 *
 * The API answers with one model for two kinds of row — a trade snapshot and a
 * note with no trade — so `symbol`, `side`, `entry_price`, `size`, `opened_at`
 * and `followed_rules` can each be `null`. Three render paths read them as if
 * they could not be:
 *
 *   * `{!entry.followed_rules && <Rule deviation>}` — `null` is falsy, so an
 *     entry whose trader never recorded a self-assessment was labelled as a
 *     rule deviation. That is the worst direction to be wrong in: the platform
 *     accused the trader of the thing the journal exists to review.
 *   * `new Date(entry.opened_at).toLocaleDateString()` — a null timestamp
 *     rendered as 1 January 1970, which is a measurement where there is none.
 *   * `entry.side.toUpperCase()` and the Inspect link — would throw, or point
 *     at `/journal/null`.
 *
 * These tests hand the page a note-shaped row and assert what a reader sees.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const trades = vi.fn();
const stats  = vi.fn();
const mistakes = vi.fn();

vi.mock('../hooks/useApi', () => ({
  journalApi: {
    trades: (...a: unknown[]) => trades(...a),
    stats: (...a: unknown[]) => stats(...a),
    mistakes: (...a: unknown[]) => mistakes(...a),
    updateTrade: vi.fn(),
    emotionStats: vi.fn(),
    weeklyReport: vi.fn(),
    export: vi.fn(),
  },
}));

import TradeJournal from '../pages/TradeJournal';

const ok = (data: unknown) => Promise.resolve({ data });

/** A stored free-text note: the journal's original shape, no trade attached. */
const NOTE_ROW = {
  trade_id: 'note-1',
  symbol: null,
  side: null,
  entry_price: null,
  exit_price: null,
  size: null,
  pnl: null,
  opened_at: null,
  closed_at: null,
  notes: 'watching the open',
  tags: ['swing'],
  emotion: 'patient',
  followed_rules: null,
  rule_deviation: null,
};

const EMPTY_STATS = {
  total_trades: 0, win_rate: 0, avg_pnl: 0, best_trade_pnl: 0, worst_trade_pnl: 0,
  by_tag: [], by_emotion: [], rule_deviation_count: 0,
};

const renderPage = () =>
  render(
    <MemoryRouter>
      <TradeJournal />
    </MemoryRouter>,
  );

beforeEach(() => {
  trades.mockReset().mockImplementation(() => ok([NOTE_ROW]));
  stats.mockReset().mockImplementation(() => ok(EMPTY_STATS));
  mistakes.mockReset().mockImplementation(() => ok([]));
});

describe('F-49 — the journal renders absence as absence', () => {
  it('does not label a note as a rule deviation', async () => {
    renderPage();
    await screen.findByText('watching the open');

    // `followed_rules: null` means the trader recorded nothing. Only an explicit
    // false is a deviation.
    expect(screen.queryByText(/rule deviation/i)).toBeNull();
  });

  it('does not turn a missing timestamp into a date', async () => {
    renderPage();
    await screen.findByText('watching the open');

    expect(screen.queryByText(/1970/)).toBeNull();
    expect(screen.getByText(/Opened: —/)).toBeInTheDocument();
  });

  it('says there is no trade rather than rendering an empty symbol', async () => {
    renderPage();
    await screen.findByText('watching the open');

    expect(screen.getByText('No trade')).toBeInTheDocument();
  });

  it('still shows what the note does carry', async () => {
    renderPage();
    await screen.findByText('watching the open');

    // Both words also appear as <option>s in the filter selects, so the
    // assertion is about the chip, not about any element with that text.
    const chip = (text: string) => screen.getAllByText(text).find((el) => el.tagName !== 'OPTION');
    expect(chip('swing')).toBeTruthy();
    expect(chip('patient')).toBeTruthy();
  });

  it('marks a recorded deviation when there is one', async () => {
    trades.mockImplementation(() =>
      ok([{ ...NOTE_ROW, symbol: 'EURUSD', side: 'BUY', entry_price: 1.0865, size: 10_000,
            opened_at: '2026-10-13T09:30:00+00:00', followed_rules: false, rule_deviation: 'moved the stop' }]),
    );
    renderPage();
    await waitFor(() => expect(screen.getByText(/rule deviation/i)).toBeInTheDocument());
  });

  it('renders nullable trade details in the Mistakes view without crashing', async () => {
    mistakes.mockImplementation(() => ok([{ ...NOTE_ROW, followed_rules: false }]));
    renderPage();
    await screen.findByText('watching the open');
    await screen.findByRole('button', { name: /mistakes/i }).then((button) => button.click());

    expect(screen.getByText('Rule deviation')).toBeInTheDocument();
    expect(screen.getByText('—')).toBeInTheDocument();
    expect(screen.queryByText(/1970/)).toBeNull();
  });
});

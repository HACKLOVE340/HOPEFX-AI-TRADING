/**
 * WP-03 — the profile page reads the contract it is actually sent.
 *
 * The page used to read `profile.user_id`, `profile.followers_count`,
 * `profile.following_count`, `profile.display_name` and a required
 * `profile.joined_at` — none of which `GET /api/profiles/{id}` sent. What
 * rendered was: a link to `/profile/undefined`, an `undefined` follower count,
 * and "Joined Invalid Date". It also rendered a stats grid from
 * `profile.stats ?? {zeros}`, so an unmeasured profile looked like a flat,
 * measured one.
 *
 * The fixtures below are the *shape the API sends* (canonical names, nullable
 * relation counts, an absent stats block), so a page that reads a name the
 * server does not send cannot pass. The negative control — the old payload
 * against the old page, which produced `/profile/undefined` — is recorded in
 * the WP-03 evidence row, not reproducible from this file alone because it
 * needs the pre-fix page.
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import React from 'react';
import { useStore } from '../store';

// ─── Fixtures (the API's shape, not the page's hopes) ─────────────────────────

const CONTRACT_PROFILE = {
  trader_id: 'trader-42',
  username: 'ada',
  display_name: 'Ada L.',
  bio: 'Systematic gold trader.',
  avatar_url: null,
  country: 'NG',
  website: null,
  verified: false,
  is_public: true,
  joined_at: '2025-03-04T10:00:00+00:00',
  created_at: '2025-03-04T10:00:00+00:00',
  total_followers: 1234,
  total_following: 7,
  is_following: false,
  stats: {
    total_trades: 42,
    win_rate: 61.9,
    avg_win: 120.5,
    avg_loss: -80.25,
    sharpe_ratio: 1.7,
    total_pnl: 4200,
    avg_trade_pnl: 100,
  },
};

const UNMEASURED_PROFILE = {
  ...CONTRACT_PROFILE,
  total_followers: null,   // the relation table could not be read
  total_following: null,
  is_following: null,      // nobody signed in to ask
  joined_at: null,         // the server held no account date
  stats: null,             // no recorded closed trades
};

// ─── Mocks ────────────────────────────────────────────────────────────────────

const api = vi.hoisted(() => ({
  get: vi.fn(),
  signals: vi.fn(),
  strategies: vi.fn(),
  follow: vi.fn(),
  unfollow: vi.fn(),
  update: vi.fn(),
  uploadAvatar: vi.fn(),
}));

vi.mock('../hooks/useWebSocket', () => ({
  useWebSocket: vi.fn(() => ({ send: vi.fn() })),
}));

vi.mock('../hooks/useApi', () => ({
  profileApi: {
    get: api.get,
    signals: api.signals,
    strategies: api.strategies,
    follow: api.follow,
    unfollow: api.unfollow,
    update: api.update,
    uploadAvatar: api.uploadAvatar,
  },
}));

function wrap(element: React.ReactElement, own: boolean) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const router = own ? (
    <MemoryRouter initialEntries={['/profile']}>
      <Routes>
        <Route path="/profile" element={element} />
      </Routes>
    </MemoryRouter>
  ) : (
    <MemoryRouter initialEntries={['/profile/trader-42']}>
      <Routes>
        <Route path="/profile/:id" element={element} />
      </Routes>
    </MemoryRouter>
  );
  return render(<QueryClientProvider client={qc}>{router}</QueryClientProvider>);
}

/** The public view of another trader (`/profile/:id`). */
async function renderProfile() {
  const Profile = (await import('../pages/Profile')).default;
  return wrap(<Profile />, false);
}

/** The signed-in trader's own view (`/profile`) — where the edit form lives. */
async function renderOwnProfile() {
  const Profile = (await import('../pages/Profile')).default;
  return wrap(<Profile />, true);
}

beforeEach(() => {
  vi.clearAllMocks();
  api.get.mockResolvedValue({ data: CONTRACT_PROFILE });
  api.signals.mockResolvedValue({ data: { signals: [], total: 0 } });
  api.strategies.mockResolvedValue({ data: { strategies: [], total: 0 } });
  api.follow.mockResolvedValue({
    data: { followed: true, created: true, trader_id: 'trader-42', total_followers: 1235, total_following: 7 },
  });
  api.unfollow.mockResolvedValue({
    data: { unfollowed: true, removed: true, trader_id: 'trader-42', total_followers: 1234, total_following: 6 },
  });
  api.update.mockResolvedValue({ data: CONTRACT_PROFILE });
  useStore.setState({
    token: 'tok',
    user: { id: 'me-1', email: 'me@example.com', username: 'me', role: 'trader' } as never,
    isAuthenticated: true,
  });
});

// ─── The contract ─────────────────────────────────────────────────────────────

describe('Profile page reads the contract it is sent', () => {
  it('renders the display name, the join date, the counts and a real profile link', async () => {
    await renderProfile();

    await waitFor(() => expect(screen.getByText('Ada L.')).toBeInTheDocument());

    // A date, not "Invalid Date": the page reads `joined_at`, which the server
    // derives and always sends for a real account.
    expect(screen.getByText(/Joined/)).toBeInTheDocument();
    expect(document.body.innerHTML).not.toMatch(/Invalid Date/);

    // Counts, formatted, from the canonical names — read from the count's own line, not from the
    // document. A bare `getByText('7')` stopped being a statement about this page when the page
    // grew a board: the inspector's header prints "7 records at this level", and the assertion
    // matched that instead (2026-10-17). Scoped here so the test says what it means.
    expect(screen.getByText('1,234')).toBeInTheDocument();
    expect(screen.getByText(/following$/)).toHaveTextContent('7');

    expect(document.querySelector('a[href*="undefined"]')).toBeNull();
  });

  it('links to its own public page by the trader id the server sent', async () => {
    await renderOwnProfile();

    // "View Public Profile" is only offered on the own-profile view, and it is
    // where `/profile/undefined` came from: the page read `profile.user_id`,
    // which the API has never sent.
    const link = await waitFor(() => {
      const found = document.querySelector('a[href="/profile/trader-42"]');
      expect(found).not.toBeNull();
      return found;
    });
    expect(link).toHaveAttribute('href', '/profile/trader-42');
    expect(document.querySelector('a[href*="undefined"]')).toBeNull();
  });

  it('never renders the word undefined, whatever the server omits', async () => {
    api.get.mockResolvedValueOnce({ data: UNMEASURED_PROFILE });
    await renderProfile();

    await waitFor(() => expect(screen.getAllByText(/@ada/).length).toBeGreaterThan(0));
    expect(document.body.innerHTML).not.toMatch(/undefined/);
    expect(document.body.innerHTML).not.toMatch(/Invalid Date/);
    // No join date to show, so the page says nothing rather than "Joined —".
    expect(screen.queryByText(/Joined/)).toBeNull();
  });

  it('shows an em dash for counts the server could not measure', async () => {
    api.get.mockResolvedValueOnce({ data: UNMEASURED_PROFILE });
    await renderProfile();

    await waitFor(() => expect(screen.getAllByText(/@ada/).length).toBeGreaterThan(0));
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(2);
    expect(document.body.innerHTML).not.toMatch(/(^|\D)0 followers/);
  });

  it('reports an unmeasured stats block as unmeasured, not as zeros', async () => {
    api.get.mockResolvedValueOnce({ data: UNMEASURED_PROFILE });
    await renderProfile();

    await waitFor(() => expect(screen.getByText(/Not measured yet/)).toBeInTheDocument());
    expect(screen.getAllByText('—').length).toBeGreaterThanOrEqual(7);
    for (const ghost of ['$0.00', '+$0.00', '0.0%', '0.00']) {
      expect(screen.queryByText(ghost)).toBeNull();
    }
  });

  it('renders measured statistics with their units', async () => {
    await renderProfile();

    await waitFor(() => expect(screen.getByText('61.9%')).toBeInTheDocument());
    expect(screen.getByText('42')).toBeInTheDocument();
    expect(screen.getByText('1.70')).toBeInTheDocument();
    expect(screen.getByText('+$4,200.00')).toBeInTheDocument();
    expect(screen.getByText('+$120.50')).toBeInTheDocument();
    expect(screen.getByText('-$80.25')).toBeInTheDocument();
    expect(screen.queryByText(/Not measured yet/)).toBeNull();
  });
});

// ─── Follow is a relation, and the server's count is the answer ───────────────

describe('Profile page follow control', () => {
  it('follows with the canonical id and takes the new count from the response', async () => {
    await renderProfile();
    const button = await screen.findByRole('button', { name: /^follow$/i });

    fireEvent.click(button);

    await waitFor(() => expect(api.follow).toHaveBeenCalledWith('trader-42'));
    await waitFor(() => expect(screen.getByText('1,235')).toBeInTheDocument());
    expect(screen.getByRole('button', { name: /unfollow/i })).toBeInTheDocument();
  });

  it('surfaces a failed follow instead of pretending it worked', async () => {
    api.follow.mockRejectedValueOnce(new Error('503 Service Unavailable'));
    await renderProfile();
    const button = await screen.findByRole('button', { name: /^follow$/i });

    fireEvent.click(button);

    await waitFor(() => expect(screen.getByText(/503 Service Unavailable/)).toBeInTheDocument());
    // The page must not have claimed the follow happened.
    expect(screen.getByRole('button', { name: /^follow$/i })).toBeInTheDocument();
    expect(screen.getByText('1,234')).toBeInTheDocument();
  });

  it('starts from Unfollow when the server says the viewer follows this trader', async () => {
    api.get.mockResolvedValueOnce({ data: { ...CONTRACT_PROFILE, is_following: true } });
    await renderProfile();

    await waitFor(() => expect(screen.getByRole('button', { name: /unfollow/i })).toBeInTheDocument());
    fireEvent.click(screen.getByRole('button', { name: /unfollow/i }));
    await waitFor(() => expect(api.unfollow).toHaveBeenCalledWith('trader-42'));
    await waitFor(() => expect(screen.getByText('1,234')).toBeInTheDocument());
  });
});

// ─── The two sections that could never render ────────────────────────────────

describe('Profile page sub-collections', () => {
  it('renders strategies and signals fetched from their own endpoints', async () => {
    api.signals.mockResolvedValueOnce({
      data: {
        signals: [
          { signal_id: 's1', symbol: 'XAU/USD', direction: 'BUY', confidence: 70, pnl: 125, created_at: '2026-01-02T00:00:00Z' },
        ],
        total: 1,
      },
    });
    api.strategies.mockResolvedValueOnce({
      data: { strategies: [{ strategy_id: 'st1', name: 'Momentum', subscribers: 12, rating: 4.5 }], total: 1 },
    });
    await renderProfile();

    // Confidence is a percentage in the feed (70.0) and P&L is money; the old
    // cells formatted the first as a fraction (7000%) and the second as a
    // percentage ("+125.00%").
    await waitFor(() => expect(screen.getByText('Momentum')).toBeInTheDocument());
    expect(screen.getByText('12 subscribers')).toBeInTheDocument();
    expect(screen.getByText('+70%')).toBeInTheDocument();
    expect(screen.getByText('+$125.00')).toBeInTheDocument();
    expect(screen.queryByText('+7000%')).toBeNull();
  });

  it('says so when a sub-collection could not be loaded', async () => {
    api.signals.mockRejectedValueOnce(new Error('feed unavailable'));
    await renderProfile();

    await waitFor(() => expect(screen.getByText(/feed unavailable/)).toBeInTheDocument());
  });
});

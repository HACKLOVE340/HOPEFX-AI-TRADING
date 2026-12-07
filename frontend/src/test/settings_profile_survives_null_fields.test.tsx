/**
 * Owner report 2026-11-30: "the settings page doesn't show, it just crashed out".
 *
 * Reproduced in Chromium against the real API: GET /api/profiles/me returns
 * `"bio": null, "website": null, "avatar_url": null` for a fresh account, and
 * ProfileSection spread that over its defaults, so `form.bio.length` threw
 * "Cannot read properties of null (reading 'length')" on the first render of
 * /settings — the default tab.
 */
import React from 'react';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import ProfileSection from '../pages/settings/ProfileSection';
import { api } from '../hooks/useApi';

vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));
afterEach(cleanup);
beforeEach(() => vi.clearAllMocks());

// The exact shape the API returned for the dev trader account.
const LIVE_PROFILE = {
  trader_id: '3d1c1ce2', username: 'trader', display_name: 'trader',
  bio: null, avatar_url: null, website: null, verified: false, is_public: true,
  country: null, joined_at: '2026-11-30T15:37:24', total_followers: 0,
  total_following: 0, is_following: null, stats: null, email: 'trader@hopefx.io',
};

describe('settings profile tab with null profile fields', () => {
  it('renders instead of throwing when bio, website and avatar_url are null', async () => {
    vi.mocked(api.get).mockResolvedValue({ data: LIVE_PROFILE } as never);
    render(<MemoryRouter><ProfileSection /></MemoryRouter>);
    expect(await screen.findByText('0/500')).toBeInTheDocument();
    expect(screen.getByDisplayValue('trader')).toBeInTheDocument();
  });

  it('keeps the defaults for timezone and language when the API sends null', async () => {
    vi.mocked(api.get).mockResolvedValue({
      data: { ...LIVE_PROFILE, bio: 'gold', timezone: null, language: null },
    } as never);
    render(<MemoryRouter><ProfileSection /></MemoryRouter>);
    expect(await screen.findByText('4/500')).toBeInTheDocument();
  });
});

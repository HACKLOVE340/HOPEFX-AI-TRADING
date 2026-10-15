/**
 * Settings forms must survive the nulls the server honestly sends.
 *
 * GET /api/profiles/me answers `bio: null, avatar_url: null, website: null`
 * for every account that never set them (confirmed live 2026-10-15). The
 * sections merged that payload with `{ ...DEFAULT, ...r.data }`, so explicit
 * nulls overwrote the string defaults — and the bio counter's `form.bio.length`
 * crashed ProfileSection, which took the WHOLE Settings page down through the
 * ErrorBoundary for every user without a bio. The live page sweep caught it.
 *
 * Three pins:
 *   1. the raw spread-over-DEFAULT pattern must not come back to any section
 *      (it arrived by copy-paste once; it can again);
 *   2. mergeOverDefaults keeps null/undefined out and unknown keys out;
 *   3. ProfileSection renders the exact live payload — counter reads 0/500,
 *      the form is editable, nothing crashes.
 */
import React from 'react';
import { describe, expect, it, vi } from 'vitest';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { mergeOverDefaults } from '../pages/settings/types';

const SETTINGS = join(__dirname, '..', 'pages', 'settings');

// The exact body GET /api/profiles/me returned live for a fresh superadmin.
const LIVE_PROFILES_ME = {
  trader_id: '29ccaae0-494a-4641-b364-3353299b308c',
  username: 'superadmin',
  display_name: 'superadmin',
  bio: null,
  avatar_url: null,
  website: null,
  verified: false,
  is_public: true,
  country: null,
  joined_at: '2026-10-15T18:53:33.774300',
  created_at: '2026-10-15T18:53:33.774300',
  total_followers: 0,
  total_following: 0,
  is_following: null,
  stats: null,
  email: 'superadmin@hopefx.io',
};

const { get, put } = vi.hoisted(() => ({ get: vi.fn(), put: vi.fn() }));

vi.mock('../hooks/useApi', () => ({
  api: { get, put },
}));

describe('settings sections survive null server fields', () => {
  it('no section merges a payload over DEFAULT with a raw spread', () => {
    const offenders: string[] = [];
    for (const f of readdirSync(SETTINGS).filter((f) => f.endsWith('.tsx'))) {
      const src = readFileSync(join(SETTINGS, f), 'utf8');
      if (/\{\s*\.\.\.DEFAULTS?,\s*\.\.\./.test(src)) offenders.push(f);
    }
    expect(offenders, `raw null-poisoning spreads in: ${offenders.join(', ')} — use mergeOverDefaults`).toEqual([]);
  });

  it('mergeOverDefaults keeps nulls, undefineds and unknown keys out', () => {
    const DEFAULT = { bio: '', website: '', is_public: true, timezone: 'UTC' };
    const merged = mergeOverDefaults(DEFAULT, {
      bio: null,
      website: 'https://x.dev',
      is_public: undefined,
      timezone: 'Europe/London',
      injected: 'nope',
    });
    expect(merged).toEqual({ bio: '', website: 'https://x.dev', is_public: true, timezone: 'Europe/London' });
    // null/absent payloads fall back to the defaults untouched
    expect(mergeOverDefaults(DEFAULT, null)).toEqual(DEFAULT);
    expect(mergeOverDefaults(DEFAULT, undefined)).toEqual(DEFAULT);
  });

  it('ProfileSection renders the live null payload without crashing', async () => {
    get.mockResolvedValue({ data: LIVE_PROFILES_ME });
    const ProfileSection = (await import('../pages/settings/ProfileSection')).default;

    render(
      <MemoryRouter>
        <ProfileSection />
      </MemoryRouter>,
    );

    // the bio counter is the line that used to read null.length
    await waitFor(() => expect(screen.getByText('0/500')).toBeInTheDocument());
    // real values still populate
    const username = screen.getByDisplayValue('superadmin');
    expect(username).toBeInTheDocument();
    // and the null website/bio came back as empty defaults, still editable
    expect(screen.getByPlaceholderText('https://yoursite.com')).toHaveValue('');
    expect(screen.getByPlaceholderText('Tell other traders about yourself…')).toHaveValue('');
  });
});

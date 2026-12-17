/**
 * Settings forms must survive the nulls a server honestly sends.
 *
 * Ported from arena/340fc2bc (2026-10-15). There, `{ ...DEFAULT, ...r.data }`
 * let an explicit null replace a string default, and ProfileSection's
 * `form.bio.length` took the whole Settings page down. main fixed Profile by
 * another route (`withProfileDefaults`, 2026-11-30) and the null-payload
 * sweep in settings_sections_survive_null_and_failed_loads.test.tsx; that sweep
 * nulls only the keys in each captured live payload, and the admin capture has
 * no `ip_whitelist`, so the admin section's `form.ip_whitelist.length` was
 * never fed a null.
 *
 * Pins:
 *   1. no section merges a payload over DEFAULT with a raw spread, except the
 *      named risk-bearing sections below (reason beside each);
 *   2. mergeOverDefaults keeps null, undefined, wrong-typed and unknown keys out;
 *   3. a null that is merged in stays out of the next save (it would 422);
 *   4. the admin section renders an enabled whitelist whose list is null;
 *   5. ProfileSection renders the live null payload (passes on main already).
 */
import React from 'react';
import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

import { mergeOverDefaults } from '../pages/settings/types';

const { get, post, put } = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock('../hooks/useApi', () => ({ api: { get, post, put } }));
afterEach(cleanup);
beforeEach(() => { vi.clearAllMocks(); localStorage.clear(); });

const SETTINGS = join(__dirname, '..', 'pages', 'settings');

// Risk-bearing forms keep their spread: substituting a default for a null there
// would show an unread risk figure as a real one (kill switch off, 1.0% risk)
// and Save would write it. A change there needs the owner's sign-off.
const RISK_BEARING: Record<string, string> = {
  'TradingSection.tsx': 'max_risk_per_trade, max_daily_drawdown, kill_switch_enabled, auto_trade_enabled',
  'SystemSection.tsx': 'enable_live_trading, max_open_positions',
  'AdminSettingsSection.tsx': 'global_kill_switch and the risk keys the endpoint returns',
};

class Boundary extends React.Component<{ children: React.ReactNode }, { err: string | null }> {
  state = { err: null as string | null };
  static getDerivedStateFromError(e: Error) { return { err: e.message }; }
  render() { return this.state.err ? <div>BOUNDARY: {this.state.err}</div> : this.props.children; }
}

describe('settings sections survive null server fields', () => {
  it('no section merges a payload over DEFAULT with a raw spread', () => {
    const offenders: string[] = [];
    for (const f of readdirSync(SETTINGS).filter((n) => n.endsWith('.tsx'))) {
      if (f in RISK_BEARING) continue;
      const src = readFileSync(join(SETTINGS, f), 'utf8');
      if (/\{\s*\.\.\.DEFAULTS?,\s*\.\.\./.test(src)) offenders.push(f);
    }
    expect(offenders, `raw null-poisoning spreads in: ${offenders.join(', ')} — use mergeOverDefaults`).toEqual([]);
    // the exemption list cannot go stale: each named file still exists
    const present = new Set(readdirSync(SETTINGS));
    for (const f of Object.keys(RISK_BEARING)) expect(present.has(f), f).toBe(true);
  });

  it('mergeOverDefaults keeps nulls, undefineds, wrong types and unknown keys out', () => {
    const DEFAULT = { bio: '', website: '', is_public: true, timezone: 'UTC', retention: 365 };
    const merged = mergeOverDefaults(DEFAULT, {
      bio: null,
      website: 'https://x.dev',
      is_public: undefined,
      timezone: 'Europe/London',
      retention: '30',
      injected: 'nope',
    });
    expect(merged).toEqual({ bio: '', website: 'https://x.dev', is_public: true, timezone: 'Europe/London', retention: 365 });
    expect(mergeOverDefaults(DEFAULT, null)).toEqual(DEFAULT);
    expect(mergeOverDefaults(DEFAULT, undefined)).toEqual(DEFAULT);
    expect(mergeOverDefaults(DEFAULT, 'not an object')).toEqual(DEFAULT);
  });

  it('a null from the integrations load is not posted back on save', async () => {
    get.mockResolvedValue({ data: { webhook_url: null, zapier_webhook_url: null, webhook_enabled: true } });
    post.mockResolvedValue({ data: { status: 'saved' } });
    const IntegrationsSection = (await import('../pages/settings/IntegrationsSection')).default;
    render(<MemoryRouter><Boundary><IntegrationsSection /></Boundary></MemoryRouter>);
    const save = await screen.findByRole('button', { name: /save/i });
    fireEvent.click(save);
    await waitFor(() => expect(post).toHaveBeenCalled());
    const body = post.mock.calls[0]?.[1] as Record<string, unknown>;
    expect(body.webhook_url).toBe('');
    expect(body.zapier_webhook_url).toBe('');
    expect(Object.values(body)).not.toContain(null);
  });

  it('the admin section renders an enabled IP whitelist whose list is null', async () => {
    get.mockResolvedValue({ data: { ip_whitelist_enabled: true, ip_whitelist: null } });
    const AdminSettingsSection = (await import('../pages/settings/AdminSettingsSection')).default;
    render(<MemoryRouter><Boundary><AdminSettingsSection /></Boundary></MemoryRouter>);
    expect(await screen.findByText(/No IPs added/)).toBeInTheDocument();
    expect(screen.queryByText(/BOUNDARY/)).toBeNull();
  });

  it('ProfileSection renders the live null payload without crashing', async () => {
    get.mockResolvedValue({ data: {
      username: 'superadmin', display_name: 'superadmin', bio: null, avatar_url: null,
      website: null, is_public: true, country: null, email: 'superadmin@hopefx.io',
    } });
    const ProfileSection = (await import('../pages/settings/ProfileSection')).default;
    render(<MemoryRouter><Boundary><ProfileSection /></Boundary></MemoryRouter>);
    await waitFor(() => expect(screen.getByText('0/500')).toBeInTheDocument());
    expect(screen.getByDisplayValue('superadmin')).toBeInTheDocument();
    expect(screen.queryByText(/BOUNDARY/)).toBeNull();
  });
});

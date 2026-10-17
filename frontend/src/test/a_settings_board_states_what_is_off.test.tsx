/**
 * Settings, as a statement of what the account is.
 *
 * The live account is unremarkable and that is the point: two-factor off, no API keys, no
 * notification channel, a free plan with one granted feature. A settings page that renders these as
 * neutral rows has told the reader nothing. This file pins what the board must say instead — and that
 * every record acts by opening its own tab **on this page**, not by navigating.
 */
import React from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { DrilldownInspector } from '../hub/spatial/DrilldownInspector';
import {
  drillFromSettings,
  sceneFromSettings,
  type SettingsActions,
  type SettingsSources,
} from '../hub/spatial/settingsScene';
import type { DrillNode } from '../hub/spatial/drill';
import { tokenColor } from '../lib/tokenColor';

afterEach(cleanup);

const live: SettingsSources = {
  profile: { username: 'superadmin', display_name: 'superadmin', verified: false, is_public: true, joined_at: '2026-10-17' },
  sessions: [{ session_id: 's1', ip_address: '127.0.0.1', device_info: 'HeadlessChrome/138', created_at: '2026-10-17T09:00:00' }],
  twoFactor: { enabled: false, backup_codes_remaining: 0 },
  subscription: { tier: 'free', plan: 'free', status: 'active', auto_renew: false, features: ['paper_trading'], upgrade_url: '/checkout' },
  broker: { type: 'paper', account_id: '', practice: true, api_key_set: false, api_key_last4: '' },
  trading: { default_symbol: 'XAU_USD', default_timeframe: '1h', default_lot_size: 0.01, max_risk_per_trade: 1, max_daily_drawdown: 5, auto_trade_enabled: false, kill_switch_enabled: false, slippage_tolerance: 3 },
  notifications: { discord_enabled: false, slack_enabled: false, telegram_enabled: false, email_enabled: false, email_address: '' },
  keys: [],
  integrations: {},
  privacy: { share_performance: false, share_trades: false, share_signals: false, allow_copy_trading: false, show_in_leaderboard: true, analytics_opt_in: true, data_retention_days: 365 },
  // The accent a user could pick is arbitrary data, and a second copy of the
  // palette in a fixture is exactly the literal the colour ratchet blocks: read
  // the app's own accent instead.
  appearance: { theme: 'dark', accent_color: tokenColor('--accent'), chart_style: 'candles', number_format: 'standard', currency_display: 'USD' },
  accessibility: { reduce_motion: false, high_contrast: false, keyboard_shortcuts: true, color_blind_mode: 'none', font_size: 'medium' },
};

const actions = (): SettingsActions => ({ refresh: async () => {}, openTab: vi.fn() });

describe('the settings board states what is on and what is off', () => {
  it('draws twelve records and no edge the server never stated', () => {
    const scene = sceneFromSettings(live);
    expect(scene.nodes).toHaveLength(12);
    expect(scene.edges).toEqual([]);
  });

  it('marks the three silent switches as risk, and the configured ones as ordinary', () => {
    const scene = sceneFromSettings(live);
    const kind = (id: string) => scene.nodes.find((n) => n.id === id)?.kind;
    expect(kind('settings:two-factor')).toBe('risk');
    expect(kind('settings:api-keys')).toBe('risk');
    expect(kind('settings:notifications')).toBe('risk');
    expect(kind('settings:trading')).toBe('agent');
    expect(kind('settings:appearance')).toBe('agent');
  });

  it('states an unanswered source as an unanswered source, not as off', () => {
    const scene = sceneFromSettings({ ...live, twoFactor: undefined, sessions: undefined });
    const twoFactor = scene.nodes.find((n) => n.id === 'settings:two-factor');
    expect(twoFactor?.measured).toBe(false);
    expect(twoFactor?.kind).toBe('dept');
    const tree = drillFromSettings({ ...live, twoFactor: undefined }, actions());
    const record = tree.children!.find((g) => g.id === 'settings:access')!.children!.find((c) => c.id === 'settings:two-factor')!;
    const enabled = record.fields!.find((f) => f.key === 'enabled')!;
    expect(enabled.value).toBeNull();
  });
});

describe('settings drills to a value or to the reason there is none', () => {
  const tree = () => drillFromSettings(live, actions());

  it('reaches five levels from the root to the two-factor boolean', () => {
    let node: DrillNode = tree();
    const path: string[] = [node.title];
    for (const id of ['settings:access', 'settings:two-factor', 'settings:two-factor/raw', 'settings:two-factor/raw/enabled']) {
      node = node.children!.find((c) => c.id === id)!;
      expect(node, id).toBeTruthy();
      path.push(node.title);
    }
    expect(path).toHaveLength(5);
    expect(path[4]).toBe('enabled');
    expect(node.subtitle).toBe('boolean · false');
  });

  it('opens the plan’s granted feature, and says when there is none', () => {
    const plan = tree().children!.find((g) => g.id === 'settings:account')!.children!.find((c) => c.id === 'settings:plan')!;
    const raw = plan.children!.find((c) => c.id === 'settings:plan/raw')!;
    const features = raw.children!.find((c) => c.id === 'settings:plan/raw/features')!;
    const first = features.children!.find((c) => c.id === 'settings:plan/raw/features/0')!;
    expect(first.subtitle).toBe('string · paper_trading');

    const bare = drillFromSettings({ ...live, subscription: { tier: 'free', status: 'active', features: [] } }, actions());
    const planBare = bare.children!.find((g) => g.id === 'settings:account')!.children!.find((c) => c.id === 'settings:plan')!;
    expect(planBare.leafReason).toMatch(/grants no features/i);
  });

  it('acts in place: the record’s action opens its tab, and nothing navigates', () => {
    const a = actions();
    render(<DrilldownInspector root={drillFromSettings(live, a)} />);
    fireEvent.click(screen.getByRole('button', { name: /Access/i }));
    fireEvent.click(screen.getByRole('button', { name: /Two-factor/i }));
    fireEvent.click(screen.getByRole('button', { name: /Open Security — on this page/i }));
    expect(a.openTab).toHaveBeenCalledWith('security');
    expect(screen.queryByRole('link')).toBeNull();
  });
});

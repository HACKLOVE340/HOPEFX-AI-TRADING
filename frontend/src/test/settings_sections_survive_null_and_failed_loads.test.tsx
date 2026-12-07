/**
 * Follow-up to the 2026-11-30 Settings crash (Profile: `form.bio.length` on a
 * null bio). Each settings section is fed:
 *   1. the payload captured from the live API on 2026-11-30 (admin account),
 *   2. that same payload with every field null (the shape that crashed Profile),
 *   3. a 500 from its load endpoint.
 * A section must never throw to the boundary; on a failed load it must show its
 * own error banner.
 */
import React from 'react';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../hooks/useApi';
import AdminSettingsSection from '../pages/settings/AdminSettingsSection';
import IntegrationsSection from '../pages/settings/IntegrationsSection';
import SystemSection from '../pages/settings/SystemSection';
import TradingSection from '../pages/settings/TradingSection';
import PrivacySection from '../pages/settings/PrivacySection';
import AppearanceSection from '../pages/settings/AppearanceSection';
import NotificationsSection from '../pages/settings/NotificationsSection';

vi.mock('../hooks/useApi', () => ({ api: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));
afterEach(cleanup);
beforeEach(() => vi.clearAllMocks());

class Boundary extends React.Component<{ children: React.ReactNode }, { err: string | null }> {
  state = { err: null as string | null };
  static getDerivedStateFromError(e: Error) { return { err: e.message }; }
  render() { return this.state.err ? <div>BOUNDARY: {this.state.err}</div> : this.props.children; }
}

// Live payloads, GET as admin@hopefx.io, 2026-11-30.
const LIVE: Record<string, Record<string, unknown>> = {
  '/admin/settings': { max_risk_per_trade: 1.0, max_open_positions: 5, paper_trading_mode: true, max_daily_loss: 5.0, max_drawdown: 10.0 },
  // Live answer was {} for every account; the keys are IntegrationsPayload's.
  '/settings/integrations': {
    tradingview_enabled: false, tradingview_webhook_secret: '', zapier_enabled: false, zapier_webhook_url: '',
    google_sheets_enabled: false, google_sheets_id: '', mt4_enabled: false, mt4_server: '', mt4_login: '',
    mt4_password: '', mt5_enabled: false, mt5_server: '', mt5_login: '', mt5_password: '',
    ctrader_enabled: false, ctrader_client_id: '', ctrader_client_secret: '',
    webhook_enabled: false, webhook_url: '', webhook_secret: '',
  },
  '/admin/settings/system': {
    maintenance_mode: false, maintenance_message: '', rate_limit_enabled: true, rate_limit_requests_per_minute: 60,
    max_concurrent_users: 10000, session_timeout_minutes: 60, log_level: 'INFO', debug_mode: false,
    enable_paper_trading: true, enable_live_trading: false, max_open_positions: 10, data_refresh_interval: 30,
    cache_ttl_seconds: 300, backup_enabled: true, backup_frequency: 'daily',
  },
  '/settings/trading': {
    default_symbol: 'XAU_USD', default_timeframe: '1h', default_lot_size: 0.01, max_risk_per_trade: 1.0,
    max_daily_drawdown: 5.0, auto_trade_enabled: false, kill_switch_enabled: false, slippage_tolerance: 3, default_leverage: 50,
  },
  '/settings/privacy': {
    share_performance: false, share_trades: false, share_signals: false, allow_copy_trading: false,
    show_in_leaderboard: true, analytics_opt_in: true, marketing_emails: false, data_retention_days: 365,
  },
  '/settings/appearance': {
    theme: 'dark', accent_color: 'var(--link)' /* live: a hex literal the colour ratchet bars from source */, chart_style: 'candles', compact_sidebar: false,
    show_pnl_in_header: true, number_format: 'standard', currency_display: 'USD',
  },
  '/settings/notifications': {
    discord_enabled: false, discord_webhook_url: '', slack_enabled: false, slack_webhook_url: '',
    telegram_enabled: false, telegram_bot_token: '', telegram_chat_id: '', email_enabled: false, email_address: '',
    notify_on_trade: true, notify_on_signal: true, notify_on_error: true, notify_on_daily_summary: true,
  },
};

const SECTIONS: [string, React.FC, string][] = [
  ['/admin/settings', AdminSettingsSection, "Couldn't load admin settings"],
  ['/settings/integrations', IntegrationsSection, "Couldn't load your integration settings"],
  ['/admin/settings/system', SystemSection, "Couldn't load the system configuration"],
  ['/settings/trading', TradingSection, "Couldn't load your trading preferences"],
  ['/settings/privacy', PrivacySection, "Couldn't load your privacy settings"],
  ['/settings/appearance', AppearanceSection, "Couldn't load your appearance settings"],
  ['/settings/notifications', NotificationsSection, "Couldn't load your notification settings"],
];

const nulled = (o: Record<string, unknown>) => Object.fromEntries(Object.keys(o).map((k) => [k, null]));

function mockGet(endpoint: string, answer: 'ok' | 'null' | 'fail') {
  vi.mocked(api.get).mockImplementation(async (url: string) => {
    if (url === endpoint) {
      if (answer === 'fail') throw Object.assign(new Error('Request failed with status code 500'), { response: { status: 500, data: { detail: 'boom' } } });
      return { data: answer === 'null' ? nulled(LIVE[endpoint] ?? {}) : LIVE[endpoint] } as never;
    }
    return { data: {} } as never;
  });
}

function mount(C: React.FC) {
  return render(<MemoryRouter><Boundary><C /></Boundary></MemoryRouter>);
}

const settle = () => new Promise((r) => setTimeout(r, 50));

describe.each(SECTIONS)('settings section %s', (endpoint, Section, banner) => {
  it('renders the live payload', async () => {
    mockGet(endpoint, 'ok');
    mount(Section);
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await settle();
    expect(screen.queryByText(/BOUNDARY/)).toBeNull();
  });

  it('renders when every field of the live payload is null', async () => {
    mockGet(endpoint, 'null');
    mount(Section);
    await waitFor(() => expect(api.get).toHaveBeenCalled());
    await settle();
    expect(screen.queryByText(/BOUNDARY/)).toBeNull();
  });

  it('shows its own error banner, not the boundary, when the load returns 500', async () => {
    mockGet(endpoint, 'fail');
    mount(Section);
    expect(await screen.findByText(new RegExp(banner))).toBeInTheDocument();
    expect(screen.queryByText(/BOUNDARY/)).toBeNull();
  });
});

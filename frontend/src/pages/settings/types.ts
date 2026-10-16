// settings/types.ts — shared types for all Settings sections

/**
 * Merge a server (or localStorage) payload over a section's DEFAULT without
 * letting explicit nulls poison it. /profiles/me answers bio:null,
 * avatar_url:null, website:null for every account that never set them, and
 * `{ ...DEFAULT, ...r.data }` overwrote the string defaults with those nulls —
 * the first `.length` (the bio counter) then crashed the WHOLE Settings page
 * for every such user. Found by the live page sweep, 2026-10-15. Only
 * non-null values that exist in the defaults may override.
 */
export function mergeOverDefaults<T extends object>(defaults: T, data: unknown): T {
  const out = { ...defaults } as Record<string, unknown>;
  if (data && typeof data === 'object') {
    for (const [k, v] of Object.entries(data as Record<string, unknown>)) {
      if (v !== null && v !== undefined && k in out) out[k] = v;
    }
  }
  return out as T;
}

export type SettingsTab =
  // User-facing
  | 'profile'
  | 'security'
  | 'broker'
  | 'trading'
  | 'appearance'
  | 'notifications'
  | 'api-keys'
  | 'billing'
  | 'integrations'
  | 'system'
  | 'performance'
  | 'privacy'
  | 'accessibility'
  | 'admin'
  | 'danger'
  // Professional control plane
  | 'control-overview'
  | 'control-brain'
  | 'control-models'
  | 'control-agents'
  | 'control-connectors'
  | 'control-sandbox'
  | 'control-startup'
  | 'control-audit'
  | 'safe-supervisor'
  | 'safe-agents'
  | 'safe-models'
  | 'safe-integrations'
  | 'safe-repairs'
  | 'safe-chat'
  // SA — Overview
  | 'sa-overview'
  // SA — Users & Access
  | 'sa-users'
  | 'sa-feature-flags'
  | 'sa-audit-trail'
  | 'sa-logs'
  // SA — Platform
  | 'sa-platform'
  | 'platform-config'
  | 'sa-rate-limiting'
  | 'sa-alerting'
  | 'sa-whitelabel'
  | 'sa-reporting'
  // SA — Trading Engine
  | 'sa-trading-engine'
  | 'sa-ml-ai'
  | 'sa-risk'
  | 'sa-broker-mgmt'
  | 'sa-nuclear'
  // SA — Finance & Compliance
  | 'sa-financial'
  | 'sa-compliance'
  | 'sa-gdpr'
  // SA — Security & Infra
  | 'sa-security'
  | 'sa-security-infra'
  | 'sa-auto-healing'
  | 'sa-system-health'
  | 'sa-reliability';

export interface ProfileSettings {
  username: string;
  email: string;
  bio: string;
  avatar_url: string;
  website: string;
  is_public: boolean;
  timezone: string;
  language: string;
}

export interface SecuritySettings {
  two_fa_enabled: boolean;
  sessions: SessionInfo[];
}

export interface SessionInfo {
  session_id: string;
  device_info: string;
  ip_address: string;
  created_at: string;
  last_active: string;
  current: boolean;
}

export interface BrokerSettings {
  type: 'paper' | 'oanda' | 'alpaca';
  api_key: string;
  account_id: string;
  practice: boolean;
  connected: boolean;
  balance?: number;
  currency?: string;
}

export interface TradingPreferences {
  default_symbol: string;
  default_timeframe: string;
  default_lot_size: number;
  max_risk_per_trade: number;
  max_daily_drawdown: number;
  auto_trade_enabled: boolean;
  kill_switch_enabled: boolean;
  slippage_tolerance: number;
  default_leverage: number;
}

export interface AppearanceSettings {
  theme: 'dark' | 'light' | 'system';
  accent_color: string;
  chart_style: 'candles' | 'bars' | 'line' | 'area';
  compact_sidebar: boolean;
  show_pnl_in_header: boolean;
  number_format: 'standard' | 'compact';
  currency_display: 'USD' | 'EUR' | 'GBP';
}

export interface NotificationSettings {
  discord_enabled: boolean;
  discord_webhook_url: string;
  slack_enabled: boolean;
  slack_webhook_url: string;
  telegram_enabled: boolean;
  telegram_bot_token: string;
  telegram_chat_id: string;
  email_enabled: boolean;
  email_address: string;
  notify_on_trade: boolean;
  notify_on_signal: boolean;
  notify_on_error: boolean;
  notify_on_daily_summary: boolean;
}

export interface ApiKey {
  key_id: string;
  name: string;
  scopes: string[];
  key_prefix: string;
  created_at: string;
  last_used: string | null;
  revoked: boolean;
}

export interface BillingInfo {
  plan: string;
  status: string;
  renewal_date: string | null;
  features: string[];
  balance: number;
  currency: string;
}

export interface IntegrationSettings {
  tradingview_enabled: boolean;
  tradingview_webhook_secret: string;
  zapier_enabled: boolean;
  zapier_webhook_url: string;
  google_sheets_enabled: boolean;
  google_sheets_id: string;
  mt4_enabled: boolean;
  mt4_server: string;
  mt4_login: string;
  mt4_password: string;
  mt5_enabled: boolean;
  mt5_server: string;
  mt5_login: string;
  mt5_password: string;
  ctrader_enabled: boolean;
  ctrader_client_id: string;
  ctrader_client_secret: string;
  webhook_enabled: boolean;
  webhook_url: string;
  webhook_secret: string;
}

export interface SystemSettings {
  data_refresh_interval: number;
  max_open_positions: number;
  session_timeout_minutes: number;
  log_level: 'debug' | 'info' | 'warning' | 'error';
  enable_paper_trading: boolean;
  enable_live_trading: boolean;
  maintenance_mode: boolean;
  rate_limit_per_minute: number;
  cache_ttl_seconds: number;
  backup_enabled: boolean;
  backup_frequency: 'hourly' | 'daily' | 'weekly';
}

export interface PrivacySettings {
  share_performance: boolean;
  share_trades: boolean;
  share_signals: boolean;
  allow_copy_trading: boolean;
  show_in_leaderboard: boolean;
  analytics_opt_in: boolean;
  marketing_emails: boolean;
  data_retention_days: number;
}

export interface AccessibilitySettings {
  reduce_motion: boolean;
  high_contrast: boolean;
  large_text: boolean;
  keyboard_shortcuts: boolean;
  screen_reader_hints: boolean;
  color_blind_mode: 'none' | 'deuteranopia' | 'protanopia' | 'tritanopia';
  font_size: 'small' | 'medium' | 'large' | 'xlarge';
}

export interface AdminSettings {
  allow_new_registrations: boolean;
  require_email_verification: boolean;
  default_new_user_plan: string;
  max_users: number;
  force_2fa_for_admins: boolean;
  ip_whitelist_enabled: boolean;
  ip_whitelist: string[];
  global_kill_switch: boolean;
  announcement_banner: string;
  announcement_enabled: boolean;
  smtp_host: string;
  smtp_port: number;
  smtp_user: string;
  smtp_password: string;
  smtp_from: string;
  smtp_tls: boolean;
}

export const TIMEZONES = [
  'UTC', 'America/New_York', 'America/Chicago', 'America/Los_Angeles',
  'Europe/London', 'Europe/Paris', 'Europe/Berlin', 'Asia/Tokyo',
  'Asia/Singapore', 'Asia/Dubai', 'Australia/Sydney',
];

export const LANGUAGES = [
  { code: 'en', label: 'English' },
  { code: 'es', label: 'Español' },
  { code: 'fr', label: 'Français' },
  { code: 'de', label: 'Deutsch' },
  { code: 'zh', label: '中文' },
  { code: 'ja', label: '日本語' },
  { code: 'ar', label: 'العربية' },
];

// The symbol list that used to live here (six of the seventeen traded
// instruments) moved to the catalogue: `useTradeableSymbols()`. The settings
// pages render it in the underscore spelling the server's own default uses —
// `toUnderscore()` — instead of a literal that nobody compared to the catalogue.
export const TIMEFRAMES = ['1m', '5m', '15m', '30m', '1h', '4h', '1d', '1w'];
// Six swatches, six distinct hues, every one a token — the last two were
// theme-blind literals and the sixth repeated the first.
export const ACCENT_COLORS = ['var(--link)', 'var(--accent)', 'var(--gain)', 'var(--warn)', 'var(--loss)', 'var(--ai-model)'];

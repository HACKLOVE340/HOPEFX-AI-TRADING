/**
 * settingsScene.ts — the settings page as a statement of what this account actually is.
 *
 * `/settings` is 39 tabs and twelve stored objects. Read as a page, it says "manage things". Read as a
 * board, it says what is **set**, what is **off**, and what is **gated** — which is the only useful
 * question a settings surface answers at a glance:
 *
 *   /api/profiles/me              who the account is
 *   /api/auth/sessions            where it is signed in
 *   /api/2fa/status               whether a password is the only factor
 *   /api/billing/subscription     the plan in force and the features it grants
 *   /api/settings/broker          paper or live, and whether a key is present
 *   /api/settings/trading         the risk limits the desk will enforce
 *   /api/settings/notifications   whether anything can reach the operator
 *   /api/settings/api-keys        automation credentials
 *   /api/settings/integrations    the webhook shelf
 *   /api/settings/privacy         what is shared
 *   /api/settings/appearance      the declared theme
 *   /api/settings/accessibility   motion, contrast, text size
 *
 * Every record opens its own payload and ends on a value or on the reason there is none. Every record
 * also carries the **tab it belongs to**, and that action switches the panel on this page — no route
 * change, no second screen.
 *
 * No edges are drawn. Nothing in this payload records one section delegating to another; the gate
 * between a plan and a tab is computed in the client, and a drawn edge would assert a relation the
 * server never stated. The root record says `relations drawn 0` in as many words.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';
import type { ApiSubscription } from './walletScene';

export interface ApiProfile {
  readonly trader_id?: string | null;
  readonly username?: string | null;
  readonly display_name?: string | null;
  readonly bio?: string | null;
  readonly avatar_url?: string | null;
  readonly website?: string | null;
  readonly verified?: boolean | null;
  readonly is_public?: boolean | null;
  readonly country?: string | null;
  readonly joined_at?: string | null;
  readonly created_at?: string | null;
  readonly total_followers?: number | null;
  readonly total_following?: number | null;
}

export interface ApiSessionRow {
  readonly session_id?: string | null;
  readonly ip_address?: string | null;
  readonly device_info?: string | null;
  readonly created_at?: string | null;
  readonly last_seen_at?: string | null;
  readonly is_current?: boolean | null;
}

export interface ApiTwoFactor {
  readonly user_id?: string | null;
  readonly enabled?: boolean | null;
  readonly backup_codes_remaining?: number | null;
}

export interface ApiBroker {
  readonly type?: string | null;
  readonly account_id?: string | null;
  readonly practice?: boolean | null;
  readonly api_key_set?: boolean | null;
  readonly api_key_last4?: string | null;
}

export interface ApiTradingPrefs {
  readonly default_symbol?: string | null;
  readonly default_timeframe?: string | null;
  readonly default_lot_size?: number | null;
  readonly max_risk_per_trade?: number | null;
  readonly max_daily_drawdown?: number | null;
  readonly auto_trade_enabled?: boolean | null;
  readonly kill_switch_enabled?: boolean | null;
  readonly slippage_tolerance?: number | null;
  readonly default_leverage?: number | string | null;
}

export interface ApiNotificationPrefs {
  readonly discord_enabled?: boolean | null;
  readonly discord_webhook_url?: string | null;
  readonly slack_enabled?: boolean | null;
  readonly slack_webhook_url?: string | null;
  readonly telegram_enabled?: boolean | null;
  readonly telegram_bot_token?: string | null;
  readonly telegram_chat_id?: string | null;
  readonly email_enabled?: boolean | null;
  readonly email_address?: string | null;
  readonly notify_on_trade?: boolean | null;
  readonly notify_on_signal?: boolean | null;
  readonly notify_on_error?: boolean | null;
  readonly notify_on_daily_summary?: boolean | null;
}

export interface ApiApiKey {
  readonly key_id?: string | null;
  readonly id?: string | null;
  readonly name?: string | null;
  readonly scopes?: readonly string[] | null;
  readonly created_at?: string | null;
  readonly last_used_at?: string | null;
}

export interface ApiPrivacy {
  readonly share_performance?: boolean | null;
  readonly share_trades?: boolean | null;
  readonly share_signals?: boolean | null;
  readonly allow_copy_trading?: boolean | null;
  readonly show_in_leaderboard?: boolean | null;
  readonly analytics_opt_in?: boolean | null;
  readonly marketing_emails?: boolean | null;
  readonly data_retention_days?: number | null;
}

export interface ApiAppearance {
  readonly theme?: string | null;
  readonly accent_color?: string | null;
  readonly chart_style?: string | null;
  readonly compact_sidebar?: boolean | null;
  readonly show_pnl_in_header?: boolean | null;
  readonly number_format?: string | null;
  readonly currency_display?: string | null;
}

export interface ApiAccessibility {
  readonly reduce_motion?: boolean | null;
  readonly high_contrast?: boolean | null;
  readonly large_text?: boolean | null;
  readonly keyboard_shortcuts?: boolean | null;
  readonly screen_reader_hints?: boolean | null;
  readonly color_blind_mode?: string | null;
  readonly font_size?: string | null;
}

export interface SettingsActions {
  readonly refresh: () => Promise<void>;
  /** Switch the settings panel **on this page**. Never a route change. */
  readonly openTab: (tab: string) => void;
}

export interface SettingsSources {
  readonly profile?: ApiProfile | null;
  readonly sessions?: readonly ApiSessionRow[] | null;
  readonly twoFactor?: ApiTwoFactor | null;
  readonly subscription?: ApiSubscription | null;
  readonly broker?: ApiBroker | null;
  readonly trading?: ApiTradingPrefs | null;
  readonly notifications?: ApiNotificationPrefs | null;
  readonly keys?: readonly ApiApiKey[] | null;
  readonly integrations?: Record<string, unknown> | null;
  readonly privacy?: ApiPrivacy | null;
  readonly appearance?: ApiAppearance | null;
  readonly accessibility?: ApiAccessibility | null;
}

const isOn = (value: unknown): boolean => value === true;

const asDrillValue = (value: unknown): string | number | boolean | null =>
  typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean' ? value : null;

const channelsOn = (n: ApiNotificationPrefs | null | undefined): number =>
  [n?.discord_enabled, n?.slack_enabled, n?.telegram_enabled, n?.email_enabled].filter(isOn).length;

const features = (s: ApiSubscription | null | undefined): readonly string[] =>
  Array.isArray(s?.features) ? (s.features as readonly string[]) : [];

/** What this account needs a reader to notice. A setting that is off is not an error — silence is. */
interface Attention {
  readonly key: string;
  readonly why: string;
}

function attentionFor(src: SettingsSources): Attention[] {
  const out: Attention[] = [];
  if (src.twoFactor && src.twoFactor.enabled !== true) {
    out.push({ key: 'two-factor', why: 'Two-factor is off: a password is the only factor on this account.' });
  }
  if (src.notifications && channelsOn(src.notifications) === 0) {
    out.push({ key: 'notifications', why: 'No notification channel is enabled: a refusal or an incident cannot reach the operator.' });
  }
  if (src.keys && src.keys.length === 0) {
    out.push({ key: 'api-keys', why: 'No API key exists: nothing outside this browser can act for this account.' });
  }
  return out;
}

const attentionForId = (all: readonly Attention[], id: string): string | undefined =>
  all.find((a) => a.key === id)?.why;

/** One record: state, the endpoint it came from, the tab it belongs to, and its payload. */
function record(args: {
  id: string;
  title: string;
  subtitle: string;
  kind: string;
  fields: DrillField[];
  payload: unknown;
  tab: string;
  tabLabel: string;
  actions: SettingsActions;
  why?: string;
  measured: boolean;
}): DrillNode {
  return {
    id: args.id,
    title: args.title,
    subtitle: args.subtitle,
    kind: args.kind === 'risk' ? 'risk' : 'record',
    measured: args.measured,
    fields: args.why
      ? [...args.fields, { key: 'note', label: 'note', value: args.why, tone: 'muted' as const }]
      : args.fields,
    actions: [
      {
        id: `${args.id}/open`,
        label: `Open ${args.tabLabel} — on this page`,
        run: () => args.actions.openTab(args.tab),
      },
    ],
    children: [payloadTree('as recorded', args.payload ?? { value: null }, `${args.id}/raw`)],
    leafReason: args.why,
  };
}

const endpointField = (path: string): DrillField => ({
  key: 'endpoint',
  label: 'endpoint',
  value: path,
  mono: true,
  source: path,
});

/**
 * The scene. Four columns, one per domain — Account, Access, Desk, Preferences — three plates deep.
 * A plate is large when its record holds many fields, red when it is on the attention list, and
 * faint when the source did not answer.
 */
export function sceneFromSettings(src: SettingsSources): { nodes: SpatialNode[]; edges: SpatialEdge[] } {
  const attention = attentionFor(src);
  const cols = [-2.4, -0.8, 0.8, 2.4];
  const rows = [-2.1, 0, 2.1];

  // Four domains recede in depth (0.35 of a column) so the matrix reads as a room, not a chart.
  const place = (column: number, row: number) => ({ x: cols[column] ?? 0, y: rows[row] ?? 0, z: 0.35 * column - 0.5 });

  const plate = (
    id: string,
    column: number,
    row: number,
    label: string,
    metric: string,
    fields: number,
    measured: boolean,
  ): SpatialNode => {
    const flagged = attention.some((a) => a.key === id);
    return {
      id: `settings:${id}`,
      label,
      kind: flagged ? 'risk' : measured ? 'agent' : 'dept',
      position: place(column, row),
      size: 10 + Math.min(10, fields * 0.6),
      metric,
      measured,
    };
  };

  const sessions = src.sessions ?? [];
  const keys = src.keys ?? [];
  const plan = src.subscription?.tier ?? src.subscription?.plan ?? null;

  const nodes: SpatialNode[] = [
    plate('profile', 0, 0, 'Account', src.profile?.username ?? 'no answer', 8, Boolean(src.profile)),
    plate('two-factor', 1, 0, 'Two-factor', isOn(src.twoFactor?.enabled) ? 'on' : 'off', 3, Boolean(src.twoFactor)),
    plate('broker', 2, 0, 'Broker', `${src.broker?.type ?? '—'} · ${src.broker?.practice ? 'paper' : 'live?'}`, 5, Boolean(src.broker)),
    plate('appearance', 3, 0, 'Appearance', src.appearance?.theme ?? '—', 7, Boolean(src.appearance)),

    plate('plan', 0, 1, 'Plan', `${plan ?? '—'} · ${features(src.subscription).length} feature${features(src.subscription).length === 1 ? '' : 's'}`, 9, Boolean(src.subscription)),
    plate('sessions', 1, 1, 'Sessions', `${sessions.length} signed in`, 4, Array.isArray(src.sessions)),
    plate('trading', 2, 1, 'Risk limits', `${src.trading?.max_risk_per_trade ?? '—'}% / trade`, 9, Boolean(src.trading)),
    plate('privacy', 3, 1, 'Privacy', `${sharedCount(src.privacy)} of 6 shared`, 8, Boolean(src.privacy)),

    plate('integrations', 0, 2, 'Integrations', `${Object.keys(src.integrations ?? {}).length} configured`, 2, Boolean(src.integrations)),
    plate('api-keys', 1, 2, 'API keys', `${keys.length} issued`, 3, Array.isArray(src.keys)),
    plate('notifications', 2, 2, 'Notifications', `${channelsOn(src.notifications)} of 4 channels`, 6, Boolean(src.notifications)),
    plate('accessibility', 3, 2, 'Accessibility', src.accessibility?.reduce_motion ? 'motion reduced' : 'motion on', 7, Boolean(src.accessibility)),
  ];

  // No edges: the payload records no delegation between settings, and the plan→tab gate is computed
  // in this client. An edge would be this adapter's opinion, not the server's statement.
  return { nodes, edges: [] };
}

function sharedCount(p: ApiPrivacy | null | undefined): number {
  return [p?.share_performance, p?.share_trades, p?.share_signals, p?.allow_copy_trading, p?.show_in_leaderboard, p?.analytics_opt_in].filter(isOn).length;
}

/** The whole account as a drill tree. Root → domain → record → payload → field. */
export function drillFromSettings(src: SettingsSources, actions: SettingsActions, readAt?: number | null): DrillNode {
  const attention = attentionFor(src);
  const sessions = src.sessions ?? [];
  const keys = src.keys ?? [];
  const integrations = src.integrations ?? {};
  const plan = src.subscription?.tier ?? src.subscription?.plan ?? null;
  const grants = features(src.subscription);

  const account: DrillNode = {
    id: 'settings:account',
    title: 'Account',
    subtitle: '3 records · who this is, what it pays for, what it is wired to',
    kind: 'group',
    measured: Boolean(src.profile || src.subscription || src.integrations),
    fields: [
      { key: 'records', label: 'records', value: 3 },
      { key: 'relations', label: 'relations drawn', value: 0, tone: 'muted' },
    ],
    actions: [{ id: 'settings:account/open', label: 'Open Profile — on this page', run: () => actions.openTab('profile') }],
    children: [
      record({
        id: 'settings:profile',
        title: 'Account',
        subtitle: src.profile ? `${src.profile.username ?? 'unnamed'} · ${src.profile.verified ? 'verified' : 'unverified'}` : 'the profile endpoint did not answer',
        kind: src.profile ? 'record' : 'dept',
        measured: Boolean(src.profile),
        fields: [
          { key: 'username', label: 'username', value: asDrillValue(src.profile?.username), mono: true },
          { key: 'display_name', label: 'display name', value: asDrillValue(src.profile?.display_name) },
          { key: 'verified', label: 'verified', value: asDrillValue(src.profile?.verified), tone: src.profile?.verified ? 'ok' : 'muted' },
          { key: 'is_public', label: 'public', value: asDrillValue(src.profile?.is_public) },
          { key: 'country', label: 'country', value: asDrillValue(src.profile?.country) },
          { key: 'joined_at', label: 'joined', value: asDrillValue(src.profile?.joined_at), mono: true },
          { key: 'followers', label: 'followers', value: asDrillValue(src.profile?.total_followers) },
          endpointField('/api/profiles/me'),
        ],
        payload: src.profile ?? null,
        tab: 'profile',
        tabLabel: 'Profile',
        actions,
        why: src.profile ? undefined : 'The profile endpoint did not answer, so there is no value to open. Nothing is shown as a default.',
      }),
      record({
        id: 'settings:plan',
        title: 'Plan',
        subtitle: src.subscription ? `${plan ?? '—'} · ${grants.length} granted feature${grants.length === 1 ? '' : 's'}` : 'the subscription endpoint did not answer',
        kind: 'record',
        measured: Boolean(src.subscription),
        fields: [
          { key: 'tier', label: 'tier', value: asDrillValue(src.subscription?.tier), mono: true },
          { key: 'status', label: 'status', value: asDrillValue(src.subscription?.status), tone: src.subscription?.status === 'active' ? 'ok' : 'warn' },
          { key: 'features', label: 'granted features', value: grants.length },
          { key: 'renews', label: 'auto renew', value: asDrillValue(src.subscription?.auto_renew) },
          { key: 'ends', label: 'ends', value: asDrillValue(src.subscription?.end_date), mono: true },
          { key: 'upgrade', label: 'upgrade path', value: asDrillValue(src.subscription?.upgrade_url), mono: true },
          endpointField('/api/billing/subscription'),
        ],
        payload: src.subscription ?? null,
        tab: 'billing',
        tabLabel: 'Billing',
        actions,
        why: grants.length
          ? undefined
          : 'The plan grants no features at all. That is a statement about the entitlement, not evidence of a free tier.',
      }),
      record({
        id: 'settings:integrations',
        title: 'Integrations',
        subtitle: Object.keys(integrations).length
          ? `${Object.keys(integrations).length} configured`
          : 'nothing configured',
        kind: 'record',
        measured: Boolean(src.integrations),
        fields: [
          { key: 'configured', label: 'configured keys', value: Object.keys(integrations).length },
          { key: 'keys', label: 'names', value: Object.keys(integrations).slice(0, 6).join(', ') || '—', mono: true },
          endpointField('/api/settings/integrations'),
        ],
        payload: Object.keys(integrations).length ? integrations : { configured: 0 },
        tab: 'integrations',
        tabLabel: 'Integrations',
        actions,
        why: Object.keys(integrations).length
          ? undefined
          : 'The integrations endpoint answered with an empty object: there is no webhook, no bridge and no third-party connection on this account.',
      }),
    ],
  };

  const access: DrillNode = {
    id: 'settings:access',
    title: 'Access',
    subtitle: '3 records · the factors, the places, the credentials',
    kind: 'group',
    measured: Boolean(src.twoFactor || src.sessions || src.keys),
    fields: [
      { key: 'records', label: 'records', value: 3 },
      { key: 'attention', label: 'need attention', value: attention.filter((a) => ['two-factor', 'api-keys'].includes(a.key)).length },
    ],
    actions: [{ id: 'settings:access/open', label: 'Open Security — on this page', run: () => actions.openTab('security') }],
    children: [
      record({
        id: 'settings:two-factor',
        title: 'Two-factor',
        subtitle: isOn(src.twoFactor?.enabled) ? `on · ${src.twoFactor?.backup_codes_remaining ?? 0} backup codes` : 'off',
        kind: isOn(src.twoFactor?.enabled) ? 'record' : 'risk',
        measured: Boolean(src.twoFactor),
        fields: [
          { key: 'enabled', label: 'enabled', value: asDrillValue(src.twoFactor?.enabled), tone: isOn(src.twoFactor?.enabled) ? 'ok' : 'bad' },
          { key: 'backup_codes', label: 'backup codes left', value: asDrillValue(src.twoFactor?.backup_codes_remaining), tone: (src.twoFactor?.backup_codes_remaining ?? 0) > 0 ? 'ok' : 'warn' },
          { key: 'user_id', label: 'for user', value: asDrillValue(src.twoFactor?.user_id), mono: true },
          endpointField('/api/2fa/status'),
        ],
        payload: src.twoFactor ?? null,
        tab: 'security',
        tabLabel: 'Security',
        actions,
        why: attentionForId(attention, 'two-factor'),
      }),
      record({
        id: 'settings:sessions',
        title: 'Sessions',
        subtitle: sessions.length ? `${sessions.length} signed in · first ${sessions[0]?.ip_address ?? 'no address'}` : 'no sessions listed',
        kind: 'record',
        measured: Array.isArray(src.sessions),
        fields: [
          { key: 'count', label: 'sessions', value: sessions.length },
          { key: 'first_ip', label: 'first from', value: asDrillValue(sessions[0]?.ip_address), mono: true },
          { key: 'first_device', label: 'first device', value: sessions[0]?.device_info ? String(sessions[0].device_info).slice(0, 48) : null, mono: true },
          { key: 'last_seen', label: 'last seen', value: asDrillValue(sessions[0]?.last_seen_at ?? sessions[0]?.created_at), mono: true },
          endpointField('/api/auth/sessions'),
        ],
        payload: src.sessions ?? null,
        tab: 'security',
        tabLabel: 'Security',
        actions,
        why: sessions.length
          ? undefined
          : 'The endpoint returned no session rows. An empty list is a real answer: nothing is signed in that this account can see.',
      }),
      record({
        id: 'settings:api-keys',
        title: 'API keys',
        subtitle: keys.length ? `${keys.length} issued` : 'none issued',
        kind: keys.length ? 'record' : 'risk',
        measured: Array.isArray(src.keys),
        fields: [
          { key: 'count', label: 'keys', value: keys.length },
          { key: 'first', label: 'first key', value: keys[0]?.name ?? keys[0]?.key_id ?? keys[0]?.id ?? null, mono: true },
          { key: 'scopes', label: 'first scopes', value: keys[0]?.scopes?.join(', ') ?? null, mono: true },
          endpointField('/api/settings/api-keys'),
        ],
        payload: src.keys ?? null,
        tab: 'api-keys',
        tabLabel: 'API keys',
        actions,
        why: attentionForId(attention, 'api-keys'),
      }),
    ],
  };

  const desk: DrillNode = {
    id: 'settings:desk',
    title: 'Desk',
    subtitle: '2 records · the broker this page would trade through, and the limits it promises',
    kind: 'group',
    measured: Boolean(src.broker || src.trading),
    fields: [
      { key: 'records', label: 'records', value: 2 },
      { key: 'kill_switch', label: 'kill switch default', value: asDrillValue(src.trading?.kill_switch_enabled), tone: src.trading?.kill_switch_enabled ? 'ok' : 'warn' },
    ],
    actions: [{ id: 'settings:desk/open', label: 'Open Broker — on this page', run: () => actions.openTab('broker') }],
    children: [
      record({
        id: 'settings:broker',
        title: 'Broker',
        subtitle: `${src.broker?.type ?? '—'} · ${src.broker?.practice ? 'practice' : 'not marked practice'}`,
        kind: 'record',
        measured: Boolean(src.broker),
        fields: [
          { key: 'type', label: 'type', value: asDrillValue(src.broker?.type), mono: true },
          { key: 'practice', label: 'practice', value: asDrillValue(src.broker?.practice), tone: src.broker?.practice ? 'ok' : 'bad' },
          { key: 'account', label: 'account id', value: src.broker?.account_id ? src.broker.account_id : null, mono: true },
          { key: 'api_key_set', label: 'API key set', value: asDrillValue(src.broker?.api_key_set), tone: src.broker?.api_key_set ? 'ok' : 'muted' },
          { key: 'last4', label: 'key last 4', value: src.broker?.api_key_last4 || null, mono: true },
          endpointField('/api/settings/broker'),
        ],
        payload: src.broker ?? null,
        tab: 'broker',
        tabLabel: 'Broker',
        actions,
        why: src.broker?.api_key_set
          ? undefined
          : 'No broker API key is stored. The paper account is the only path this desk can reach.',
      }),
      record({
        id: 'settings:trading',
        title: 'Risk limits',
        subtitle: `${src.trading?.max_risk_per_trade ?? '—'}% per trade · ${src.trading?.max_daily_drawdown ?? '—'}% daily`,
        kind: 'record',
        measured: Boolean(src.trading),
        fields: [
          { key: 'symbol', label: 'default symbol', value: asDrillValue(src.trading?.default_symbol), mono: true },
          { key: 'timeframe', label: 'timeframe', value: asDrillValue(src.trading?.default_timeframe), mono: true },
          { key: 'lot', label: 'lot size', value: asDrillValue(src.trading?.default_lot_size) },
          { key: 'risk', label: 'max risk / trade %', value: asDrillValue(src.trading?.max_risk_per_trade), tone: 'warn' },
          { key: 'drawdown', label: 'max daily drawdown %', value: asDrillValue(src.trading?.max_daily_drawdown), tone: 'warn' },
          { key: 'auto', label: 'auto trade', value: asDrillValue(src.trading?.auto_trade_enabled), tone: src.trading?.auto_trade_enabled ? 'bad' : 'ok' },
          { key: 'kill', label: 'kill switch', value: asDrillValue(src.trading?.kill_switch_enabled) },
          { key: 'slippage', label: 'slippage tolerance', value: asDrillValue(src.trading?.slippage_tolerance) },
          { key: 'leverage', label: 'default leverage', value: asDrillValue(src.trading?.default_leverage) },
          endpointField('/api/settings/trading'),
        ],
        payload: src.trading ?? null,
        tab: 'trading',
        tabLabel: 'Trading',
        actions,
        why: src.trading?.auto_trade_enabled
          ? 'Auto-trade is enabled in the stored preferences. The board states it; it does not start or stop it.'
          : 'Auto-trade is off in the stored preferences. No order path is opened by this board.',
      }),
    ],
  };

  const prefs: DrillNode = {
    id: 'settings:prefs',
    title: 'Preferences',
    subtitle: '4 records · what is seen, what is shared, what can reach the operator',
    kind: 'group',
    measured: Boolean(src.notifications || src.privacy || src.appearance || src.accessibility),
    fields: [
      { key: 'records', label: 'records', value: 4 },
      { key: 'channels', label: 'channels on', value: channelsOn(src.notifications) },
      { key: 'shared', label: 'privacy switches on', value: sharedCount(src.privacy) },
    ],
    actions: [{ id: 'settings:prefs/open', label: 'Open Notifications — on this page', run: () => actions.openTab('notifications') }],
    children: [
      record({
        id: 'settings:notifications',
        title: 'Notifications',
        subtitle: `${channelsOn(src.notifications)} of 4 channels`,
        kind: channelsOn(src.notifications) ? 'record' : 'risk',
        measured: Boolean(src.notifications),
        fields: [
          { key: 'discord', label: 'discord', value: asDrillValue(src.notifications?.discord_enabled) },
          { key: 'slack', label: 'slack', value: asDrillValue(src.notifications?.slack_enabled) },
          { key: 'telegram', label: 'telegram', value: asDrillValue(src.notifications?.telegram_enabled) },
          { key: 'email', label: 'email', value: asDrillValue(src.notifications?.email_enabled), tone: src.notifications?.email_enabled ? 'ok' : 'muted' },
          { key: 'address', label: 'email address', value: src.notifications?.email_address || null, mono: true },
          { key: 'on_error', label: 'notify on error', value: asDrillValue(src.notifications?.notify_on_error) },
          endpointField('/api/settings/notifications'),
        ],
        payload: src.notifications ?? null,
        tab: 'notifications',
        tabLabel: 'Notifications',
        actions,
        why: attentionForId(attention, 'notifications'),
      }),
      record({
        id: 'settings:privacy',
        title: 'Privacy',
        subtitle: `${sharedCount(src.privacy)} of 6 switches on`,
        kind: 'record',
        measured: Boolean(src.privacy),
        fields: [
          { key: 'performance', label: 'share performance', value: asDrillValue(src.privacy?.share_performance) },
          { key: 'trades', label: 'share trades', value: asDrillValue(src.privacy?.share_trades) },
          { key: 'signals', label: 'share signals', value: asDrillValue(src.privacy?.share_signals) },
          { key: 'copy', label: 'allow copy trading', value: asDrillValue(src.privacy?.allow_copy_trading), tone: src.privacy?.allow_copy_trading ? 'warn' : 'ok' },
          { key: 'leaderboard', label: 'leaderboard', value: asDrillValue(src.privacy?.show_in_leaderboard) },
          { key: 'analytics', label: 'analytics opt-in', value: asDrillValue(src.privacy?.analytics_opt_in) },
          { key: 'retention', label: 'retention days', value: asDrillValue(src.privacy?.data_retention_days) },
          endpointField('/api/settings/privacy'),
        ],
        payload: src.privacy ?? null,
        tab: 'privacy',
        tabLabel: 'Privacy',
        actions,
      }),
      record({
        id: 'settings:appearance',
        title: 'Appearance',
        subtitle: `${src.appearance?.theme ?? '—'} · ${src.appearance?.chart_style ?? '—'}`,
        kind: 'record',
        measured: Boolean(src.appearance),
        fields: [
          { key: 'theme', label: 'theme', value: asDrillValue(src.appearance?.theme), mono: true },
          { key: 'accent', label: 'accent', value: asDrillValue(src.appearance?.accent_color), mono: true },
          { key: 'chart', label: 'chart style', value: asDrillValue(src.appearance?.chart_style) },
          { key: 'compact', label: 'compact sidebar', value: asDrillValue(src.appearance?.compact_sidebar) },
          { key: 'pnl_header', label: 'P&L in header', value: asDrillValue(src.appearance?.show_pnl_in_header) },
          { key: 'numbers', label: 'number format', value: asDrillValue(src.appearance?.number_format) },
          { key: 'currency', label: 'currency', value: asDrillValue(src.appearance?.currency_display) },
          endpointField('/api/settings/appearance'),
        ],
        payload: src.appearance ?? null,
        tab: 'appearance',
        tabLabel: 'Appearance',
        actions,
        why: src.appearance?.theme === 'dark'
          ? 'The stored theme is dark. This board is drawn in the shell\u2019s current theme; the stored value is the fact, not this screenshot.'
          : undefined,
      }),
      record({
        id: 'settings:accessibility',
        title: 'Accessibility',
        subtitle: src.accessibility?.reduce_motion ? 'motion reduced' : 'motion on',
        kind: 'record',
        measured: Boolean(src.accessibility),
        fields: [
          { key: 'reduce_motion', label: 'reduce motion', value: asDrillValue(src.accessibility?.reduce_motion) },
          { key: 'contrast', label: 'high contrast', value: asDrillValue(src.accessibility?.high_contrast) },
          { key: 'large_text', label: 'large text', value: asDrillValue(src.accessibility?.large_text) },
          { key: 'shortcuts', label: 'keyboard shortcuts', value: asDrillValue(src.accessibility?.keyboard_shortcuts) },
          { key: 'screen_reader', label: 'screen reader hints', value: asDrillValue(src.accessibility?.screen_reader_hints) },
          { key: 'colour_blind', label: 'colour-blind mode', value: asDrillValue(src.accessibility?.color_blind_mode) },
          { key: 'font', label: 'font size', value: asDrillValue(src.accessibility?.font_size) },
          endpointField('/api/settings/accessibility'),
        ],
        payload: src.accessibility ?? null,
        tab: 'accessibility',
        tabLabel: 'Accessibility',
        actions,
      }),
    ],
  };

  return {
    id: 'settings',
    title: 'Settings',
    subtitle: `${12} sources · ${attention.length} need attention · practice only`,
    kind: 'root',
    measured: true,
    fields: [
      { key: 'sources', label: 'sources read', value: 12 },
      { key: 'attention', label: 'need attention', value: attention.length, tone: attention.length ? 'warn' : 'ok' },
      { key: 'two_factor', label: 'two-factor', value: asDrillValue(src.twoFactor?.enabled), tone: isOn(src.twoFactor?.enabled) ? 'ok' : 'bad' },
      { key: 'sessions', label: 'sessions', value: sessions.length },
      { key: 'keys', label: 'API keys', value: keys.length },
      { key: 'plan', label: 'plan', value: asDrillValue(plan), mono: true },
      { key: 'features', label: 'features granted', value: grants.length },
      { key: 'channels', label: 'notification channels', value: channelsOn(src.notifications) },
      { key: 'theme', label: 'stored theme', value: asDrillValue(src.appearance?.theme), mono: true },
      { key: 'relations', label: 'relations drawn', value: 0, tone: 'muted' },
      { key: 'read_at', label: 'read at', value: readAt ? new Date(readAt).toISOString() : null, mono: true },
    ],
    actions: [{ id: 'settings/refresh', label: 'Re-read the twelve sources', run: () => actions.refresh() }],
    children: [account, access, desk, prefs],
    leafReason: undefined,
  };
}

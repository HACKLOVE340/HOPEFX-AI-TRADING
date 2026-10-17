/**
 * watchScene.ts — the watchlist as a working board, not a table of symbols.
 *
 *   /api/watchlist          the symbols, in the order this account set
 *   /api/watchlist/prices   whatever quotes the server actually has (often none)
 *   /api/alerts/            the alert rules, each carrying the symbol it watches
 *
 * Depth: watchlist → symbol → quote / alerts on that symbol → rule → the payload.
 *
 * The rule this adapter keeps: **a missing quote is a stated absence, not a zero price**. The prices
 * endpoint returns `[]` on a deployment with no feed, and a page that rendered `0.00` beside XAUUSD
 * would be inventing a market. The node goes flat, dashed and says *no quote published*.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiWatchlist {
  readonly symbols?: readonly string[];
  readonly items?: readonly { symbol?: string; price?: number; bid?: number; ask?: number; change_pct?: number }[];
}

export interface ApiQuote {
  readonly symbol?: string;
  readonly price?: number;
  readonly bid?: number;
  readonly ask?: number;
  readonly change_pct?: number;
  readonly timestamp?: string;
}

export interface ApiAlert {
  readonly id: string;
  readonly name?: string;
  readonly symbol?: string;
  readonly status?: string;
  readonly priority?: string;
  readonly conditions?: readonly { type?: string; threshold?: number; threshold_2?: number | null }[];
  readonly trigger_count?: number;
  readonly last_triggered_at?: string | null;
  readonly created_at?: string;
  readonly is_active?: boolean;
  readonly cooldown_minutes?: number;
  readonly expires_at?: string | null;
  readonly notification_channels?: readonly string[];
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

const quoteFor = (symbol: string, quotes: readonly ApiQuote[]): ApiQuote | undefined =>
  quotes.find((q) => String(q.symbol ?? '').toUpperCase() === symbol.toUpperCase());

const priceOf = (q: ApiQuote | undefined): number | null => {
  const raw = q?.price ?? q?.bid ?? q?.ask;
  return typeof raw === 'number' && Number.isFinite(raw) && raw > 0 ? raw : null;
};

export function sceneFromWatch(
  watchlist: ApiWatchlist | undefined,
  quotes: readonly ApiQuote[],
  alerts: readonly ApiAlert[],
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const symbols = watchlist?.symbols ?? [];
  if (!symbols.length) return { nodes: [], edges: [] };

  const nodes: SpatialNode[] = symbols.map((symbol, index) => {
    const quote = quoteFor(symbol, quotes);
    const price = priceOf(quote);
    const change = typeof quote?.change_pct === 'number' ? quote.change_pct : null;
    const alertCount = alerts.filter((a) => String(a.symbol ?? '').toUpperCase() === symbol.toUpperCase()).length;
    return {
      id: `watch:${symbol}`,
      label: symbol,
      kind: price === null ? 'dept' : change !== null && change < 0 ? 'risk' : 'action',
      position: {
        x: index * 0.62 - (symbols.length - 1) * 0.31,
        y: 0,
        // Height is a measured change where one exists. No quote, no height — never a flat zero
        // that reads as "unchanged".
        z: change === null ? 0 : Math.min(1, Math.abs(change) / 3) * 0.7,
      },
      size: 13,
      metric: price === null ? 'no quote' : `${price.toFixed(price > 100 ? 2 : 4)}${alertCount ? ` · ${alertCount} alerts` : ''}`,
      measured: price !== null,
    };
  });

  // An alert is drawn only when it names a symbol on this board, and the edge is only drawn when the
  // alert names that symbol — the one relation the payload states.
  const edges: SpatialEdge[] = [];
  symbols.forEach((symbol, index) => {
    alerts
      .filter((a) => String(a.symbol ?? '').toUpperCase() === symbol.toUpperCase())
      .slice(0, 3)
      .forEach((alert, offset) => {
        const id = `watch:${symbol}:alert:${alert.id}`;
        nodes.push({
          id,
          label: alert.status === 'paused' ? 'paused' : 'alert',
          kind: alert.status === 'paused' ? 'risk' : 'action',
          position: { x: index * 0.62 - (symbols.length - 1) * 0.31 + (offset - 1) * 0.22, y: -1.5, z: 0.15 },
          size: 7,
          metric: alert.conditions?.[0]?.type?.replace(/_/g, ' ') ?? 'rule',
          measured: true,
        });
        edges.push({ from: id, to: `watch:${symbol}`, kind: 'watches' });
      });
  });

  return { nodes, edges };
}

export interface WatchActions {
  readonly add: (symbol: string) => Promise<void>;
  readonly remove: (symbol: string) => Promise<void>;
  readonly createAlert: (symbol: string, type: string, threshold: number) => Promise<void>;
  readonly pauseAlert: (id: string) => Promise<void>;
  readonly resumeAlert: (id: string) => Promise<void>;
  readonly deleteAlert: (id: string) => Promise<void>;
  readonly canEdit: boolean;
  readonly whyNot: string | null;
}

export const ALERT_TYPES = [
  { id: 'price_above', label: 'price rises above' },
  { id: 'price_below', label: 'price falls below' },
  { id: 'price_cross_above', label: 'crosses above' },
  { id: 'price_cross_below', label: 'crosses below' },
] as const;

export function drillFromWatch(
  watchlist: ApiWatchlist | undefined,
  quotes: readonly ApiQuote[],
  alerts: readonly ApiAlert[],
  actions: WatchActions,
): DrillNode {
  const symbols = watchlist?.symbols ?? [];
  const alertsFor = (symbol: string) => alerts.filter((a) => String(a.symbol ?? '').toUpperCase() === symbol.toUpperCase());
  const quoted = symbols.filter((s) => priceOf(quoteFor(s, quotes)) !== null).length;

  const alertNode = (alert: ApiAlert): DrillNode => {
    const paused = alert.status === 'paused' || alert.is_active === false;
    return {
      id: `watch:${alert.symbol}:alert:${alert.id}`,
      title: alert.name || alert.id,
      subtitle: `${alert.conditions?.[0]?.type?.replace(/_/g, ' ') ?? 'rule'} · ${paused ? 'paused' : 'active'}`,
      kind: 'alert',
      measured: true,
      fields: [
        f('id', 'alert', alert.id, { mono: true }),
        f('symbol', 'symbol', alert.symbol ?? null, { mono: true }),
        f('condition', 'condition', alert.conditions?.[0]?.type ?? null),
        f('threshold', 'threshold', alert.conditions?.[0]?.threshold ?? null, { mono: true }),
        f('status', 'status', alert.status ?? null, { tone: paused ? 'warn' : 'ok' }),
        f('priority', 'priority', alert.priority ?? null),
        f('triggers', 'times triggered', alert.trigger_count ?? 0, { mono: true }),
        f('last', 'last triggered', alert.last_triggered_at ?? null, { mono: true }),
        f('cooldown', 'cooldown', alert.cooldown_minutes != null ? `${alert.cooldown_minutes} min` : null, { mono: true }),
        f(
          'channels',
          'notifies via',
          alert.notification_channels?.length ? alert.notification_channels.join(', ') : null,
          { source: alert.notification_channels?.length ? undefined : 'no channel set — the rule can fire without telling anyone' },
        ),
      ],
      children: [payloadTree('as recorded', alert, `watch:${alert.symbol}:alert:${alert.id}/raw`)],
      leafReason: paused
        ? 'Paused: the rule still exists and is not evaluated. Resume it here or delete it; neither is a trade.'
        : alert.notification_channels?.length
          ? 'Active. It fires when the condition is met and announces on the channels above; it never places an order.'
          : 'Active, but it names no notification channel — a rule that fires silently. That is a real gap, not a cosmetic one.',
      actions: [
        paused
          ? { id: 'resume', label: 'Resume', disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined, run: () => actions.resumeAlert(alert.id) }
          : { id: 'pause', label: 'Pause', disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined, run: () => actions.pauseAlert(alert.id) },
        {
          id: 'delete',
          label: 'Delete alert',
          destructive: true,
          disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined,
          run: () => actions.deleteAlert(alert.id),
        },
      ],
    };
  };

  const symbolNodes: DrillNode[] = symbols.map((symbol) => {
    const quote = quoteFor(symbol, quotes);
    const price = priceOf(quote);
    const own = alertsFor(symbol);

    const quoteNode: DrillNode = {
      id: `watch:${symbol}:quote`,
      title: 'Quote',
      subtitle: price === null ? 'no quote published' : `${price.toFixed(price > 100 ? 2 : 4)}`,
      kind: 'quote',
      measured: price !== null,
      fields: [
        f('price', 'price', price, { mono: true }),
        f('bid', 'bid', quote?.bid ?? null, { mono: true }),
        f('ask', 'ask', quote?.ask ?? null, { mono: true }),
        f('change', 'change %', typeof quote?.change_pct === 'number' ? quote.change_pct : null, { mono: true }),
        f('at', 'quoted at', quote?.timestamp ?? null, { mono: true }),
      ],
      children: [payloadTree('as recorded', quote ?? { symbol, quote: null }, `watch:${symbol}:quote/raw`)],
      leafReason:
        price === null
          ? 'No quote is published for this symbol on this deployment, so the board draws it flat and dashed. A 0.00 here would be an invented market.'
          : 'The quote is the server’s own reading. The board does not compute a price from anything else.',
    };

    return {
      id: `watch:${symbol}`,
      title: symbol,
      subtitle: `${price === null ? 'no quote' : price.toFixed(price > 100 ? 2 : 4)} · ${own.length} alert${own.length === 1 ? '' : 's'}`,
      kind: 'symbol',
      measured: price !== null,
      fields: [
        f('symbol', 'symbol', symbol, { mono: true }),
        f('price', 'price', price, { mono: true, tone: price === null ? 'muted' : undefined }),
        f('change', 'change %', typeof quote?.change_pct === 'number' ? quote.change_pct : null, { mono: true }),
        f('alerts', 'alerts on this symbol', own.length, { mono: true }),
        f('order', 'position in list', symbols.indexOf(symbol) + 1, { mono: true }),
      ],
      children: [
        quoteNode,
        {
          id: `watch:${symbol}:alerts`,
          title: 'Alerts',
          subtitle: own.length ? `${own.length} rule${own.length === 1 ? '' : 's'}` : 'none set',
          kind: 'alerts',
          measured: own.length > 0,
          fields: [
            f('count', 'rules', own.length, { mono: true }),
            f('active', 'active', own.filter((a) => a.status !== 'paused').length, { mono: true }),
            f('paused', 'paused', own.filter((a) => a.status === 'paused').length, { mono: true }),
          ],
          children: own.map(alertNode),
          leafReason: own.length
            ? undefined
            : 'No alert watches this symbol. Set one from the board above — a threshold on this symbol, never an order.',
          actions: [
            {
              id: 'add-alert',
              label: 'Set an alert',
              disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined,
              run: () => actions.createAlert(symbol, 'price_above', price ?? 1),
            },
          ],
        },
      ],
      actions: [
        {
          id: 'remove',
          label: 'Remove from watchlist',
          destructive: true,
          disabledReason: actions.canEdit ? undefined : actions.whyNot ?? undefined,
          run: () => actions.remove(symbol),
        },
      ],
    };
  });

  // Alerts naming a symbol that is not on the board are still shown, and said to be off-board:
  // hiding them would make an orphaned rule invisible.
  const orphans = alerts.filter((a) => !symbols.some((s) => s.toUpperCase() === String(a.symbol ?? '').toUpperCase()));

  return {
    id: 'watchlist',
    title: 'Watchlist',
    subtitle: `${symbols.length} symbols · ${quoted} quoted · ${alerts.length} alerts`,
    kind: 'watchlist',
    measured: true,
    fields: [
      f('symbols', 'symbols', symbols.length, { mono: true }),
      f('quoted', 'with a quote', quoted, {
        mono: true,
        tone: quoted < symbols.length ? 'warn' : 'ok',
        source: quoted < symbols.length ? 'the prices endpoint published nothing for the rest — no feed, not a zero price' : undefined,
      }),
      f('alerts', 'alert rules', alerts.length, { mono: true }),
      f('active', 'active rules', alerts.filter((a) => a.status !== 'paused').length, { mono: true }),
      f('orphans', 'alerts on other symbols', orphans.length, {
        mono: true,
        source: orphans.length ? orphans.map((a) => `${a.id} → ${a.symbol ?? '?'}`).join(', ') : undefined,
      }),
    ],
    children: [...symbolNodes, ...orphans.map(alertNode)],
    leafReason: symbols.length
      ? undefined
      : 'Nothing on this watchlist yet. Add a symbol above — the endpoint stores it per account, so it survives a reload.',
    actions: [],
  };
}

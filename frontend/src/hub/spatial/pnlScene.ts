/**
 * pnlScene.ts — a P&L page whose engine has not started, told as records rather than dashes.
 *
 * The live payload is the empty case: `/api/pnl/summary` returns `equity: 0, starting_equity: 0,
 * total_fills: 0, win_rate: null, sharpe_ratio: null` and its own note — *"Engine not started. No
 * closed trades in DB yet."* — while all four series answer `[]`. That is not a dashboard with
 * missing numbers; it is a dashboard with a **stated reason**, and each absence belongs to a record
 * that can be opened: the measure, its endpoint, the payload, and the floor that says why nothing
 * was measured.
 *
 * Rules kept here:
 *   - a null ratio is "unmeasured", never 0;
 *   - an empty series is "0 points — zero observations", not an unmeasured series;
 *   - the engine's own note is carried verbatim and sourced, not paraphrased into reassurance.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialNode } from './SpatialScene';

export interface ApiPnlSummary {
  readonly equity?: number | null;
  readonly starting_equity?: number | null;
  readonly total_return_pct?: number | null;
  readonly total_fills?: number | null;
  readonly open_positions?: number | null;
  readonly win_rate?: number | null;
  readonly sharpe_ratio?: number | null;
  readonly max_drawdown_pct?: number | null;
  readonly current_drawdown_pct?: number | null;
  readonly avg_slippage_bps?: number | null;
  readonly avg_latency_ms?: number | null;
  readonly last_fill_at?: string | null;
  readonly note?: string | null;
}

export interface PnlActions {
  readonly refresh: () => Promise<void>;
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

const money = (value: number | null | undefined): string | null =>
  typeof value === 'number' && Number.isFinite(value)
    ? `$${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
    : null;

const pct = (value: number | null | undefined): string | null =>
  typeof value === 'number' && Number.isFinite(value) ? `${value.toFixed(2)}%` : null;

const ratio = (value: number | null | undefined): string | null =>
  typeof value === 'number' && Number.isFinite(value) ? value.toFixed(3) : null;

const ENDPOINT = {
  summary: 'GET /api/pnl/summary',
  equity: 'GET /api/pnl/equity-curve',
  drawdown: 'GET /api/pnl/drawdown-curve',
  fills: 'GET /api/pnl/trade-log',
  positions: 'GET /api/pnl/open-positions',
} as const;

/** A series record: its length is a fact even when the series is empty. */
function seriesRecord(
  id: string,
  title: string,
  endpoint: string,
  points: readonly unknown[],
): DrillNode {
  const count = points.length;
  const raw = points.length
    ? payloadTree('as recorded', points, `${id}/raw`)
    : {
        id: `${id}/raw`,
        title: 'as recorded',
        subtitle: `${endpoint} · 0 entries`,
        kind: 'record',
        measured: false,
        fields: [
          f('endpoint', 'endpoint', endpoint, { mono: true }),
          f('entries', 'entries', 0, { mono: true, tone: 'warn' }),
        ],
        children: [
          {
            id: `${id}/raw/entries`,
            title: 'entries',
            subtitle: 'number · 0',
            kind: 'value',
            measured: false,
            fields: [f('value', 'entries', 0, { mono: true })],
            leafReason:
              'Zero observations. The endpoint answered with an empty array — nothing is hidden behind a loading state and nothing was extrapolated to fill the curve.',
          },
        ],
        leafReason: 'The series is empty because there is nothing to plot, not because the chart failed.',
      };
  return {
    id,
    title,
    subtitle: count ? `${count} points` : '0 points · empty',
    kind: 'series',
    measured: count > 0,
    fields: [
      f('endpoint', 'endpoint', endpoint, { mono: true }),
      f('points', 'points', count, { mono: true, tone: count ? 'ok' : 'warn' }),
    ],
    children: [raw],
    leafReason: count ? undefined : 'This curve is empty: the engine has recorded no fills, so there is no history to draw.',
  };
}

export function sceneFromPnl(
  summary: ApiPnlSummary | undefined,
  curves: { equity: readonly unknown[]; drawdown: readonly unknown[]; fills: readonly unknown[]; positions: readonly unknown[] },
): { nodes: SpatialNode[]; edges: [] } {
  const fills = summary?.total_fills ?? 0;
  const started = fills > 0;
  const nodes: SpatialNode[] = [];
  // Two columns, four rows: a single ladder normalises to its own height and squeezes every plate
  // into the middle of the canvas. A column each side gives the label pass room to place all eight.
  const add = (id: string, label: string, metric: string, size: number, measured: boolean, kind = 'measure') => {
    const column = nodes.length % 2;
    const row = Math.floor(nodes.length / 2);
    nodes.push({
      id,
      label,
      kind,
      position: { x: column === 0 ? -1.15 : 1.15, y: -0.95 + row * 0.62, z: 0.05 * (nodes.length % 3) },
      size,
      metric,
      measured,
    });
  };

  add('pnl:equity', money(summary?.equity) ?? 'no equity', started ? `${fills} fills` : 'no fills', 16, started);
  add('pnl:return', pct(summary?.total_return_pct) ?? 'no return', 'since start', 8, started);
  add('pnl:win_rate', summary?.win_rate != null ? pct(summary.win_rate) ?? 'unmeasured' : 'unmeasured', 'win rate · null', 7, false);
  add('pnl:sharpe', ratio(summary?.sharpe_ratio) ?? 'unmeasured', 'sharpe · null', 7, false);
  add('pnl:drawdown', pct(summary?.max_drawdown_pct) ?? 'no drawdown', 'max drawdown', 8, started);
  add('pnl:fills', `${fills} fills`, 'trade log', 7, fills > 0, 'ledger');
  add('pnl:curve', `${curves.equity.length} points`, 'equity curve', 6, curves.equity.length > 0, 'series');
  add('pnl:positions', `${curves.positions.length} open`, 'open positions', 6, curves.positions.length > 0, 'ledger');
  return { nodes, edges: [] };
}

export function drillFromPnl(
  summary: ApiPnlSummary | undefined,
  curves: { equity: readonly unknown[]; drawdown: readonly unknown[]; fills: readonly unknown[]; positions: readonly unknown[] },
  actions: PnlActions,
): DrillNode {
  const fills = summary?.total_fills ?? 0;
  const raw = summary ?? { note: 'no summary payload was returned' };
  const note = summary?.note ?? null;

  const measure = (id: string, title: string, value: string | null, field: string, why: string, measured: boolean): DrillNode => ({
    id,
    title,
    subtitle: value ?? 'unmeasured',
    kind: 'measure',
    measured,
    fields: [
      f('value', 'value', value, { mono: true, tone: measured ? 'ok' : 'warn' }),
      f('endpoint', 'endpoint', ENDPOINT.summary, { mono: true }),
      f('field', 'payload field', field, { mono: true }),
      f('why', 'why', measured ? 'measured from the engine' : why, { tone: measured ? 'ok' : 'warn' }),
    ],
    children: [payloadTree('as recorded', raw, `${id}/raw`)],
    leafReason: measured ? why : undefined,
  });

  return {
    id: 'pnl',
    title: 'P&L',
    subtitle: `${money(summary?.equity) ?? 'no equity'} · ${fills} fills · ${curves.equity.length} curve points`,
    kind: 'pnl',
    measured: true,
    fields: [
      f('equity', 'equity', money(summary?.equity), { mono: true }),
      f('starting', 'starting equity', money(summary?.starting_equity), { mono: true }),
      f('return', 'total return', pct(summary?.total_return_pct), { mono: true }),
      f('fills', 'fills', fills, { mono: true }),
      f('open', 'open positions', summary?.open_positions ?? null, { mono: true }),
      f('win', 'win rate', summary?.win_rate != null ? pct(summary.win_rate) : null, {
        source: summary?.win_rate == null ? 'null in the payload — unmeasured, not zero' : undefined,
      }),
      f('sharpe', 'sharpe', summary?.sharpe_ratio != null ? ratio(summary.sharpe_ratio) : null, {
        source: summary?.sharpe_ratio == null ? 'null in the payload — unmeasured, not zero' : undefined,
      }),
      f('maxdd', 'max drawdown', pct(summary?.max_drawdown_pct), { mono: true }),
      f('curdd', 'current drawdown', pct(summary?.current_drawdown_pct), { mono: true }),
      f('slip', 'avg slippage', summary?.avg_slippage_bps != null ? `${summary.avg_slippage_bps} bps` : null, { mono: true }),
      f('lat', 'avg latency', summary?.avg_latency_ms != null ? `${summary.avg_latency_ms} ms` : null, { mono: true }),
      f('last', 'last fill', summary?.last_fill_at ?? null, { mono: true }),
      f('note', 'engine note', note, { tone: note ? 'warn' : undefined }),
    ],
    children: [
      {
        id: 'pnl:group:measures',
        title: 'Returns',
        subtitle: '5 measures',
        kind: 'group',
        measured: true,
        fields: [f('count', 'measures', 5, { mono: true })],
        children: [
          measure('pnl:equity', 'Equity', money(summary?.equity), 'equity', 'Read from the summary and backed by the starting figure.', typeof summary?.equity === 'number'),
          measure('pnl:return', 'Total return', pct(summary?.total_return_pct), 'total_return_pct', 'Derived by the engine from the fills it has recorded.', typeof summary?.total_return_pct === 'number'),
          measure('pnl:win_rate', 'Win rate', summary?.win_rate != null ? pct(summary.win_rate) : null, 'win_rate', 'A ratio over closed trades — there are none to divide, so the payload returns null.', summary?.win_rate != null),
          measure('pnl:sharpe', 'Sharpe', summary?.sharpe_ratio != null ? ratio(summary.sharpe_ratio) : null, 'sharpe_ratio', 'A ratio over the return series — with no fills the engine has no series to take a ratio of.', summary?.sharpe_ratio != null),
          measure('pnl:drawdown', 'Max drawdown', pct(summary?.max_drawdown_pct), 'max_drawdown_pct', 'The deepest peak-to-trough fall the engine has recorded.', typeof summary?.max_drawdown_pct === 'number'),
        ],
        leafReason: undefined,
      },
      {
        id: 'pnl:group:records',
        title: 'Records',
        subtitle: '4 series',
        kind: 'group',
        measured: true,
        fields: [f('count', 'series', 4, { mono: true })],
        children: [
          seriesRecord('pnl:fills', 'Trade log', ENDPOINT.fills, curves.fills),
          seriesRecord('pnl:curve', 'Equity curve', ENDPOINT.equity, curves.equity),
          seriesRecord('pnl:positions', 'Open positions', ENDPOINT.positions, curves.positions),
          seriesRecord('pnl:series:drawdown', 'Drawdown curve', ENDPOINT.drawdown, curves.drawdown),
        ],
      },
    ],
    leafReason: undefined,
    actions: [{ id: 'refresh', label: 'Re-read', run: () => actions.refresh() }],
  };
}

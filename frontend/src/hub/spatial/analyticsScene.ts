/**
 * analyticsScene.ts — what the curve is made of, as records.
 *
 * `/analytics` was a hub of link cards. The numbers behind it already exist:
 *
 *   /api/performance/equity-curve   timestamped equity, drawdown and balance samples
 *   /api/performance/summary        the counts, the ratios, and the sentence that explains them
 *   /api/trading/trades             the closed rows those figures are computed from
 *
 * The rule this adapter enforces is the audit's oldest one: **null is not zero**. An account with no
 * closed trades returns `win_rate: null`, and a page that prints 0% has invented a measurement. Here
 * a null field is a gap that names itself, the sample count is drawn as a measurement (so a curve of
 * two points says so), and the trades are a real collection rather than a summary of one.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface EquitySample {
  readonly timestamp?: string;
  readonly equity?: number;
  readonly drawdown?: number;
  readonly balance?: number;
}

export interface PerformanceSummary {
  readonly total_trades?: number;
  readonly equity_samples?: number;
  readonly win_rate?: number | null;
  readonly avg_return_pct?: number | null;
  readonly sharpe?: number | null;
  readonly max_drawdown_pct?: number | null;
  readonly start_date?: string;
  readonly note?: string;
}

export interface TradeRow {
  readonly trade_id?: string;
  readonly id?: string;
  readonly symbol?: string;
  readonly side?: string;
  readonly quantity?: number;
  readonly entry_price?: number;
  readonly exit_price?: number;
  readonly pnl?: number;
  readonly profit_loss?: number;
  readonly return_pct?: number;
  readonly opened_at?: string;
  readonly closed_at?: string;
  readonly status?: string;
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

/** A ratio the source did not answer. `null` stays null — never 0, never "0.00%". */
export const ratio = (value: number | null | undefined, digits = 2): number | null =>
  value === null || value === undefined || !Number.isFinite(value) ? null : Number(value.toFixed(digits));

export const pnlOf = (trade: TradeRow): number | null => {
  const raw = trade.pnl ?? trade.profit_loss;
  return typeof raw === 'number' && Number.isFinite(raw) ? raw : null;
};

/**
 * Why a summary field is empty, when it is. These are the three different reasons the same `null`
 * can mean, and the page has to say which one it is rather than showing a dash for all of them.
 */
export function missingReason(key: string, summary: PerformanceSummary | undefined): string {
  if (!summary) return 'The summary read returned nothing.';
  if (key === 'win_rate' && (summary.total_trades ?? 0) === 0)
    return 'No closed trades, so a win rate has no denominator. This is not 0% — it is unmeasured.';
  if (key === 'sharpe' && (summary.equity_samples ?? 0) < 3)
    return `A Sharpe needs enough samples to measure dispersion; this account has ${summary.equity_samples ?? 0}.`;
  if (key === 'sharpe') return 'The source returned no Sharpe for this window.';
  if (key === 'avg_return_pct') return 'No closed trade carried a return, so there is no average to take.';
  if (key === 'max_drawdown_pct') return 'The source returned no drawdown reading.';
  return 'The source did not answer for this field.';
}

export function sceneFromAnalytics(
  curve: readonly EquitySample[],
  summary: PerformanceSummary | undefined,
  trades: readonly TradeRow[],
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  if (!curve.length && !trades.length && !summary) return { nodes: [], edges: [] };

  const nodes: SpatialNode[] = [];
  const equities = curve.map((s) => s.equity).filter((v): v is number => typeof v === 'number' && Number.isFinite(v));
  const min = equities.length ? Math.min(...equities) : 0;
  const max = equities.length ? Math.max(...equities) : 0;
  const span = Math.max(max - min, 1);

  // The curve is drawn as a line of samples: x is time, y is the sample, z is its height in the
  // observed range. The line is the only edge in this scene, and it exists because consecutive
  // samples ARE consecutive — it is the one relation the payload states by construction.
  curve.forEach((sample, index) => {
    if (typeof sample.equity !== 'number') return;
    nodes.push({
      id: `curve:${index}`,
      label: sample.timestamp ? sample.timestamp.slice(11, 19) : `sample ${index + 1}`,
      kind: 'sample',
      position: {
        x: (index / Math.max(curve.length - 1, 1) - 0.5) * 6,
        y: 0,
        z: ((sample.equity - min) / span) * 0.8,
      },
      size: 4.5,
      metric: sample.equity.toFixed(2),
      measured: true,
    });
  });

  const edges: SpatialEdge[] = [];
  for (let i = 1; i < curve.length; i += 1) {
    edges.push({ from: `curve:${i - 1}`, to: `curve:${i}`, kind: 'next sample' });
  }

  // Trades, below the line: a closed trade rises by its P&L and sits red when it lost.
  trades.slice(0, 60).forEach((trade, index) => {
    const pnl = pnlOf(trade);
    nodes.push({
      id: `trade:${trade.trade_id ?? trade.id ?? index}`,
      label: trade.symbol ?? 'trade',
      kind: pnl === null ? 'risk' : pnl >= 0 ? 'action' : 'risk',
      position: {
        x: (index / Math.max(Math.min(trades.length, 60) - 1, 1) - 0.5) * 5.4,
        y: -2.1,
        z: pnl === null ? 0 : Math.min(1, Math.abs(pnl) / Math.max(...trades.map((t) => Math.abs(pnlOf(t) ?? 0)), 1)) * 0.5,
      },
      size: 7,
      metric: pnl === null ? undefined : `${pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}`,
      measured: pnl !== null,
    });
  });

  return { nodes, edges };
}

export function drillFromAnalytics(
  curve: readonly EquitySample[],
  summary: PerformanceSummary | undefined,
  trades: readonly TradeRow[],
  rangeLabel: string,
): DrillNode {
  const equities = curve.map((s) => s.equity).filter((v): v is number => typeof v === 'number');
  const first = equities[0];
  const last = equities[equities.length - 1];
  const change = first !== undefined && last !== undefined ? last - first : null;
  const changePct = change !== null && first ? (change / first) * 100 : null;

  const closed = trades.filter((t) => String(t.status ?? '').toLowerCase() !== 'open');
  const wins = closed.filter((t) => (pnlOf(t) ?? 0) > 0).length;
  const losses = closed.filter((t) => (pnlOf(t) ?? 0) < 0).length;

  const sampleNodes: DrillNode[] = curve.map((sample, index) => ({
    id: `curve:${index}`,
    title: sample.timestamp ? sample.timestamp.slice(11, 19) : `sample ${index + 1}`,
    subtitle: typeof sample.equity === 'number' ? `equity ${sample.equity.toFixed(2)}` : 'equity not reported',
    kind: 'sample',
    measured: typeof sample.equity === 'number',
    fields: [
      f('equity', 'equity', typeof sample.equity === 'number' ? Number(sample.equity.toFixed(2)) : null, { mono: true }),
      f('balance', 'balance', typeof sample.balance === 'number' ? Number(sample.balance.toFixed(2)) : null, { mono: true }),
      f('drawdown', 'drawdown %', typeof sample.drawdown === 'number' ? Number(sample.drawdown.toFixed(2)) : null, { mono: true, tone: (sample.drawdown ?? 0) > 0 ? 'warn' : 'ok' }),
      f('at', 'sampled at', sample.timestamp ?? null, { mono: true }),
    ],
    children: [payloadTree('as recorded', sample, `curve:${index}/raw`)],
    leafReason: 'A sample is one reading. The interval between samples is the publication interval, not a tick rate.',
  }));

  const tradeNodes: DrillNode[] = trades.map((trade, index) => {
    const pnl = pnlOf(trade);
    const id = `trade:${trade.trade_id ?? trade.id ?? index}`;
    return {
      id,
      title: `${trade.symbol ?? 'trade'} · ${pnl === null ? 'P&L not reported' : `${pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}`}`,
      subtitle: `${trade.side ?? '—'} ${trade.quantity ?? ''} · ${trade.status ?? 'status not reported'}`,
      kind: 'trade',
      measured: pnl !== null,
      fields: [
        f('symbol', 'symbol', trade.symbol ?? null, { mono: true }),
        f('side', 'side', trade.side ?? null, { tone: String(trade.side).toLowerCase().startsWith('s') ? 'bad' : 'ok' }),
        f('qty', 'quantity', trade.quantity ?? null, { mono: true }),
        f('entry', 'entry', trade.entry_price ?? null, { mono: true }),
        f('exit', 'exit', trade.exit_price ?? null, { mono: true }),
        f('pnl', 'P&L', pnl, { mono: true, tone: pnl === null ? 'muted' : pnl >= 0 ? 'ok' : 'bad' }),
        f('opened', 'opened', trade.opened_at ?? null, { mono: true }),
        f('closed', 'closed', trade.closed_at ?? null, { mono: true }),
      ],
      children: [payloadTree('as recorded', trade, `${id}/raw`)],
      leafReason:
        pnl === null
          ? 'This row carries no P&L figure, so it is excluded from the win rate rather than counted as a loss.'
          : 'A closed trade. Its P&L is the source field, not a recomputation from the prices.',
    };
  });

  return {
    id: 'analytics',
    title: 'Analytics',
    subtitle: `${rangeLabel} · ${curve.length} samples · ${trades.length} trades`,
    kind: 'analytics',
    measured: Boolean(summary) || curve.length > 0,
    fields: [
      f('samples', 'equity samples', curve.length, { mono: true, source: 'each sample is one published reading' }),
      f('first', 'first', first !== undefined ? Number(first.toFixed(2)) : null, { mono: true }),
      f('last', 'last', last !== undefined ? Number(last.toFixed(2)) : null, { mono: true }),
      f('change', 'change over window', change !== null ? Number(change.toFixed(2)) : null, { mono: true, tone: change === null ? 'muted' : change >= 0 ? 'ok' : 'bad' }),
      f('change_pct', 'change %', changePct !== null ? Number(changePct.toFixed(2)) : null, { mono: true, tone: changePct === null ? 'muted' : changePct >= 0 ? 'ok' : 'bad' }),
      f('trades', 'closed trades', summary?.total_trades ?? trades.length, { mono: true }),
      f('wins', 'wins', closed.length ? wins : null, { mono: true, tone: 'ok' }),
      f('losses', 'losses', closed.length ? losses : null, { mono: true, tone: 'bad' }),
      f('win_rate', 'win rate', ratio(summary?.win_rate), { mono: true, source: summary?.win_rate == null ? missingReason('win_rate', summary) : undefined }),
      f('sharpe', 'Sharpe', ratio(summary?.sharpe), { mono: true, source: summary?.sharpe == null ? missingReason('sharpe', summary) : undefined }),
      f('dd', 'max drawdown %', ratio(summary?.max_drawdown_pct), { mono: true }),
      f('note', 'what the source says', summary?.note ?? null, { tone: 'muted' }),
    ],
    children: [
      {
        id: 'analytics:curve',
        title: 'Equity curve',
        subtitle: `${curve.length} samples · ${first !== undefined && last !== undefined ? `${first.toFixed(2)} → ${last.toFixed(2)}` : 'range not measured'}`,
        kind: 'curve',
        measured: curve.length > 0,
        fields: [
          f('samples', 'samples', curve.length, { mono: true }),
          f('first', 'first', first !== undefined ? Number(first.toFixed(2)) : null, { mono: true }),
          f('last', 'last', last !== undefined ? Number(last.toFixed(2)) : null, { mono: true }),
          f('min', 'lowest', equities.length ? Number(Math.min(...equities).toFixed(2)) : null, { mono: true }),
          f('max', 'highest', equities.length ? Number(Math.max(...equities).toFixed(2)) : null, { mono: true }),
        ],
        children: sampleNodes,
        leafReason:
          curve.length === 0
            ? 'No equity sample was published for this window. An empty curve is not a flat one.'
            : 'Each sample is a published reading; the interval between them is the publication interval, not a tick rate.',
      },
      {
        id: 'analytics:trades',
        title: 'Trades',
        subtitle: `${trades.length} rows · ${closed.length ? `${wins}W / ${losses}L` : 'no closed rows to score'}`,
        kind: 'trades',
        measured: trades.length > 0,
        fields: [
          f('rows', 'rows', trades.length, { mono: true }),
          f('closed', 'closed', closed.length, { mono: true }),
          f('wins', 'wins', closed.length ? wins : null, { mono: true }),
          f('losses', 'losses', closed.length ? losses : null, { mono: true }),
          f('unpriced', 'rows with no P&L', closed.filter((t) => pnlOf(t) === null).length, {
            mono: true,
            source: 'excluded from the win rate rather than counted as losses',
          }),
        ],
        children: tradeNodes,
        leafReason: trades.length
          ? undefined
          : 'No trade rows. The summary may still carry counts from another source — the two are shown separately rather than reconciled by guess.',
      },
      payloadTree('summary · as recorded', summary ?? {}, 'analytics:summary/raw'),
    ],
    leafReason: summary
      ? undefined
      : 'The performance summary returned nothing. The curve and trades below are what was published; the ratios are absent, not zero.',
  };
}

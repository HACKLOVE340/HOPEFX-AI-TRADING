/**
 * The rows a figure's in-place answer is built from — pure, so the arithmetic can be tested
 * without a browser and the panel cannot quietly invent a number.
 *
 * Three rules, and each one is asserted in `src/test/a_figure_answers_where_it_is_asked.test.tsx`:
 *
 *  1. **Unmeasured is not zero.** Any reading the deployment has not measured is `—`. A new
 *     account with no closed trade has no win rate, and printing `0.0%` would state a loss
 *     record the account does not have.
 *  2. **A total says how much it covers.** Exposure and P&L totals are built with
 *     `measuredTotal`, which reports `measured` of `total`; a sum over 2 of 5 positions is
 *     never presented as the book's total.
 *  3. **A figure that cannot be broken down says so.** When the page holds nothing to
 *     explain with, the row set carries one explicit sentence rather than rendering empty.
 */
import type { AccountMetrics, Position } from '../types';
import { grossExposure, measuredTotal, netExposure } from './dashboard/commandStripModel';
import { positionSide } from '../lib/utils';

/** The one string every unmeasured reading renders as. Never `0`, never an empty cell. */
export const NOT_MEASURED = '—';

const usd = (n: number, sign = false) =>
  (sign && n >= 0 ? '+' : '') +
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 2 });

const pct = (n: number) => `${n >= 0 ? '+' : ''}${n.toFixed(2)}%`;

/** A number the account may or may not carry, rendered as `—` when it does not. */
const money = (n: number | null | undefined, sign = false): string =>
  typeof n === 'number' && Number.isFinite(n) ? usd(n, sign) : NOT_MEASURED;

const ratio = (n: number | null | undefined): string =>
  typeof n === 'number' && Number.isFinite(n) ? n.toFixed(2) : NOT_MEASURED;

const percent = (n: number | null | undefined): string =>
  typeof n === 'number' && Number.isFinite(n) ? `${n.toFixed(2)}%` : NOT_MEASURED;

export interface AnswerRow {
  readonly label: string;
  readonly value: string;
}

/**
 * The account block: what the balance label is made of, and — separately — the reading the
 * API sends under a *different* name (`equity`), because "balance" and "equity" are two
 * figures on one account and the page shows one of them as "Balance".
 */
export function accountAnswerRows(acc: AccountMetrics | null | undefined): AnswerRow[] {
  const a = acc ?? {};
  return [
    { label: 'Balance', value: money(a.balance) },
    { label: 'Equity', value: money(a.equity) },
    { label: 'Margin used', value: money(a.margin_used) },
    { label: 'Margin free', value: money(a.margin_free) },
    { label: 'Margin level', value: ratio(a.margin_level) },
  ];
}

export function pnlAnswerRows(acc: AccountMetrics | null | undefined): AnswerRow[] {
  const a = acc ?? {};
  return [
    { label: 'Total P&L', value: money(a.total_pnl, true) },
    { label: 'Today', value: money(a.daily_pnl, true) },
    { label: 'Today, as a share of balance', value: percent(a.daily_pnl_pct) },
    { label: 'Open trades behind it', value: typeof a.open_trades === 'number' ? String(a.open_trades) : NOT_MEASURED },
  ];
}

/**
 * Win rate, plus the denominator it is all about. The API sends the rate pre-multiplied by
 * 100, and it is absent until a trade has closed — so an absent rate must not render as a
 * loss record. The panel states the two sample figures the page does hold.
 */
export function winRateAnswerRows(acc: AccountMetrics | null | undefined, closedTrades?: number): AnswerRow[] {
  const a = acc ?? {};
  const rows: AnswerRow[] = [
    { label: 'Win rate', value: percent(a.win_rate) },
    { label: 'Open trades', value: typeof a.open_trades === 'number' ? String(a.open_trades) : NOT_MEASURED },
  ];
  if (typeof closedTrades === 'number') {
    rows.push({ label: 'Closed trades on this page', value: String(closedTrades) });
  }
  return rows;
}

/** Both risk-adjusted ratios, so the tile that shows one does not hide the other. */
export function ratioAnswerRows(acc: AccountMetrics | null | undefined): AnswerRow[] {
  const a = acc ?? {};
  return [
    { label: 'Sharpe', value: ratio(a.sharpe_ratio) },
    { label: 'Sortino', value: ratio(a.sortino_ratio) },
    { label: 'CVaR 95%', value: money(a.cvar_95) },
    { label: 'Risk in open positions', value: percent(a.open_risk_pct) },
  ];
}

export function drawdownAnswerRows(acc: AccountMetrics | null | undefined, windowPct?: number | null): AnswerRow[] {
  const a = acc ?? {};
  const rows: AnswerRow[] = [{ label: 'Account drawdown', value: percent(a.max_drawdown) }];
  if (typeof windowPct === 'number' && Number.isFinite(windowPct)) {
    rows.push({ label: 'Deepest fall in the selected window', value: percent(windowPct) });
  }
  return rows;
}

/**
 * The book, one row per position plus the two totals. Totals come from `measuredTotal`, so a
 * position with no mark is counted as unmeasured rather than as a flat zero.
 */
export function bookAnswerRows(positions: readonly Position[]): { rows: AnswerRow[]; note?: string } {
  if (positions.length === 0) {
    return {
      rows: [{ label: 'Open positions', value: '0' }],
      note: 'This account holds no open position, so there is no exposure and no unrealised P&L to report.',
    };
  }
  const net = netExposure(positions);
  const gross = grossExposure(positions);
  const unrealised = measuredTotal(positions.map((p) => p.unrealized_pnl));
  const coverage = (t: { measured: number; total: number }) =>
    t.total > 0 && t.measured < t.total ? ` (${t.measured} of ${t.total} marked)` : '';
  const rows: AnswerRow[] = [
    { label: 'Open positions', value: String(positions.length) },
    { label: 'Net exposure', value: `${money(net.sum)}${coverage(net)}` },
    { label: 'Gross exposure', value: `${money(gross.sum)}${coverage(gross)}` },
    {
      label: 'Unrealised P&L',
      value: `${money(unrealised.sum, true)}${unrealised.complete ? '' : ` (${unrealised.measured} of ${unrealised.total} marked)`}`,
    },
  ];
  for (const p of positions) {
    const side = (positionSide(p) ?? '').toUpperCase() || 'SIDE UNKNOWN';
    rows.push({
      label: `${p.symbol} · ${side} · ${p.size}`,
      value: money(p.unrealized_pnl, true),
    });
  }
  return {
    rows,
    note:
      unrealised.complete || unrealised.measured === 0
        ? undefined
        : `${unrealised.total - unrealised.measured} position(s) carry no mark, so the unrealised total covers ${unrealised.measured} of ${unrealised.total}.`,
  };
}

/** The equity curve over the window the reader selected: the reading, and what it is built on. */
export function equityAnswerRows(args: {
  readonly reading: string;
  readonly windowLabel: string;
  readonly pointsInWindow: number;
  readonly samplesHeld: number;
  readonly from?: string | null;
  readonly to?: string | null;
}): { rows: AnswerRow[]; note?: string } {
  const rows: AnswerRow[] = [
    { label: 'Reading now', value: args.reading },
    { label: 'Samples in the window', value: `${args.pointsInWindow} of ${args.samplesHeld}` },
  ];
  if (args.from && args.to) {
    rows.push({ label: 'Window measured from', value: args.from });
    rows.push({ label: 'Window measured to', value: args.to });
  }
  return {
    rows,
    note:
      args.samplesHeld > 0
        ? `The window is "${args.windowLabel}"; the deployment holds ${args.samplesHeld} sample(s) in total.`
        : 'This deployment has not recorded an equity sample yet, so no window can be measured.',
  };
}

/** The day's P&L, split by whether the money is on the page or still in the market. */
export function dayPnlAnswerRows(args: {
  readonly dayPnl: number | null;
  readonly positions: readonly Position[];
}): { rows: AnswerRow[]; note?: string } {
  const unrealised = measuredTotal(args.positions.map((p) => p.unrealized_pnl));
  const rows: AnswerRow[] = [
    { label: "Today's P&L", value: money(args.dayPnl, true) },
    { label: 'Unrealised, from open positions', value: money(unrealised.sum, true) },
    { label: 'Positions marked', value: `${unrealised.measured} of ${args.positions.length}` },
  ];
  return {
    rows,
    note:
      args.positions.length === 0
        ? 'No position is open, so today\u2019s figure is whatever the closed trades left behind.'
        : undefined,
  };
}

export function pctDelta(n: number | null | undefined): string {
  return typeof n === 'number' && Number.isFinite(n) ? pct(n) : NOT_MEASURED;
}

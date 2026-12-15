/**
 * What a position action does, said in full before it is sent.
 *
 * Standard §D3: a money confirm restates every figure and names the action,
 * e.g. "Sell 0.50 XAUUSD". PositionCard closed, partly closed and hedged with
 * one click, and its Hedge button called a `tradingApi.hedgePosition` that did
 * not exist, so every press reported "Hedge failed" without reaching the server.
 *
 * Side is never guessed: a position without a readable side cannot be hedged,
 * because the hedge is the opposite side and a wrong guess doubles the risk.
 */

export type PositionSide = 'long' | 'short';

export interface PositionLike {
  readonly id: string;
  readonly symbol: string;
  readonly side?: string;
  readonly direction?: string;
  readonly size: number;
  readonly entry_price?: number;
  readonly current_price?: number;
  readonly unrealized_pnl?: number;
}

/** The position's side, or null when neither field names one. */
export function positionSide(p: PositionLike): PositionSide | null {
  const raw = String(p.side ?? p.direction ?? '').trim().toLowerCase();
  if (raw === 'long' || raw === 'buy') return 'long';
  if (raw === 'short' || raw === 'sell') return 'short';
  return null;
}

function finite(n: unknown): n is number {
  return typeof n === 'number' && Number.isFinite(n);
}

function money(n: number): string {
  const sign = n < 0 ? '-' : '+';
  return `${sign}$${Math.abs(n).toFixed(2)}`;
}

export interface ActionConfirm {
  title: string;
  description: string;
  confirmLabel: string;
  /** Set when the action cannot be taken; the dialog shows it and disables Confirm. */
  blocked?: string;
}

/** The order that closes `qty` of the position: the opposite side. */
function closingOrder(side: PositionSide | null, qty: number, symbol: string): string {
  if (side === null) return `Close ${qty} ${symbol}`;
  return `${side === 'long' ? 'Sell' : 'Buy'} ${qty} ${symbol}`;
}

export function closeConfirm(p: PositionLike): ActionConfirm {
  const side = positionSide(p);
  const lines = [
    `${side === null ? 'Side not reported' : side === 'long' ? 'Long' : 'Short'} ${p.size} ${p.symbol}`,
    finite(p.entry_price) ? `Entry: ${p.entry_price}` : 'Entry: not reported',
    finite(p.current_price) ? `Last: ${p.current_price}` : 'Last: not reported',
    finite(p.unrealized_pnl) ? `Unrealised P&L now: ${money(p.unrealized_pnl)}` : 'Unrealised P&L: not reported',
    'The close fills at market, so the realised figure can differ.',
  ];
  return {
    title: 'Close this position?',
    description: lines.join('\n'),
    confirmLabel: `${closingOrder(side, p.size, p.symbol)} to close`,
  };
}

export function partialCloseConfirm(p: PositionLike, qty: number): ActionConfirm {
  const side = positionSide(p);
  const remaining = Math.round((p.size - qty) * 1e8) / 1e8;
  return {
    title: 'Close part of this position?',
    description: [
      `Close ${qty} of ${p.size} ${p.symbol}`,
      `${remaining} stays open`,
      'The close fills at market.',
    ].join('\n'),
    confirmLabel: closingOrder(side, qty, p.symbol),
  };
}

export function hedgeConfirm(p: PositionLike): ActionConfirm {
  const side = positionSide(p);
  if (side === null) {
    return {
      title: 'Hedge this position?',
      description: `${p.size} ${p.symbol}`,
      confirmLabel: 'Hedge',
      blocked: 'This position does not report whether it is long or short, so the opposite order cannot be worked out.',
    };
  }
  const order = `${side === 'long' ? 'Sell' : 'Buy'} ${p.size} ${p.symbol}`;
  return {
    title: 'Place a hedge order?',
    description: [
      `${order} at market, as a new order beside this position.`,
      'On an account that nets positions this would close it instead, so the server refuses it there.',
    ].join('\n'),
    confirmLabel: order,
  };
}

/** True when the server refused the hedge because the account nets positions. */
export function isNettingRefusal(status: number | undefined, detail: unknown): boolean {
  return status === 409 && typeof detail === 'string' && /netting venue/i.test(detail);
}

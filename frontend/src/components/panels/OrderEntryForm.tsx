/**
 * components/panels/OrderEntryForm.tsx
 * Production order entry form: market/limit/stop, quantity, SL, TP.
 *
 * Wires to:
 *   POST /api/trading/orders
 *   GET  /api/trading/account  (for balance / margin display)
 *
 * Backend OrderRequest schema:
 *   { symbol, side: "buy"|"sell", quantity, order_type: "market"|"limit"|"stop", price? }
 */

import React, { useState, useCallback, useEffect, useRef, useId } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useStore, selectIsBlackout, selectFeedLive } from '../../store';
import { tradingApi } from '../../hooks/useApi';
import { OrderAttemptTrail, type OrderAttempt } from '../trading/OrderAttemptTrail';
import { Panel } from '../ui/Panel';
import { withPanelGuard } from '../ui/withPanelGuard';
import { fmtPrice, cn, extractApiError, describeOrderAcknowledgement, describeSubmitFailure } from '../../lib/utils';
import { PreTradeRisk } from './PreTradeRisk';
import { useConfirm } from '../ConfirmDialog';
import { useHotkeys } from '../../hooks/useHotkeys';
import { useTradeableSymbols } from '../../hooks/useTradeableSymbols';
import { AlertTriangle } from 'lucide-react';

// ── Types ─────────────────────────────────────────────────────────────────────

type Side      = 'buy' | 'sell';
type OrderType = 'market' | 'limit' | 'stop';

interface OrderPayload {
  symbol:     string;
  side:       Side;
  quantity:   number;
  order_type: OrderType;
  price?:     number;
  stop_loss?:   number;
  take_profit?: number;
}

// ── Field ─────────────────────────────────────────────────────────────────────

function Field({
  label,
  id,
  children,
  hint,
}: {
  label: string;
  id: string;
  children: React.ReactNode;
  hint?: string;
}) {
  return (
    <div className="flex flex-col gap-1">
      {/* The id lets NumInput point `aria-labelledby` here. htmlFor alone is a
          sibling reference, which is correct at runtime but not verifiable from
          the control's own props — so the control carries the name too, as a
          REFERENCE to this element rather than a copy of its text. */}
      <label id={`${id}-label`} htmlFor={id} className="text-[10px] font-semibold uppercase tracking-wider text-slate-500">
        {label}
      </label>
      {children}
      {hint && <span className="text-[10px] text-slate-600">{hint}</span>}
    </div>
  );
}

function NumInput({
  id,
  value,
  onChange,
  placeholder,
  step = '0.01',
  min,
  disabled,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  step?: string;
  min?: string;
  disabled?: boolean;
}) {
  return (
    <input
      id={id}
      // Field renders `<label id={`${id}-label`}>` for this same id.
      aria-labelledby={`${id}-label`}
      type="number"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      placeholder={placeholder}
      step={step}
      min={min}
      disabled={disabled}
      className={cn(
        'w-full bg-[var(--surface)] border border-[var(--border)] rounded px-2.5 py-1.5',
        'text-[12px] text-slate-200 placeholder-slate-600',
        'focus:outline-none focus:border-accent transition-colors',
        'disabled:opacity-40 disabled:cursor-not-allowed',
        '[appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none',
      )}
    />
  );
}

// ── Risk preview ──────────────────────────────────────────────────────────────

function RiskPreview({
  side: _side,
  entry,
  sl,
  tp,
  qty,
}: {
  side: Side;
  entry: number;
  sl: string;
  tp: string;
  qty: string;
}) {
  const slNum  = parseFloat(sl)  || 0;
  const tpNum  = parseFloat(tp)  || 0;
  const qtyNum = parseFloat(qty) || 0;

  if (!entry || !qtyNum) return null;

  const slDist = slNum > 0
    ? Math.abs(entry - slNum)
    : null;
  const tpDist = tpNum > 0
    ? Math.abs(tpNum - entry)
    : null;
  const rr = slDist && tpDist && slDist > 0
    ? (tpDist / slDist).toFixed(2)
    : null;
  const maxLoss = slDist ? (slDist * qtyNum).toFixed(2) : null;

  if (!slDist && !tpDist) return null;

  return (
    <div className="flex gap-3 px-2.5 py-2 rounded bg-[var(--surface)] border border-[var(--border)] text-[10px]">
      {maxLoss && (
        <div className="flex flex-col gap-0.5">
          <span className="text-slate-500">Max loss</span>
          <span className="text-[var(--bear)] font-semibold">${maxLoss}</span>
        </div>
      )}
      {rr && (
        <div className="flex flex-col gap-0.5">
          <span className="text-slate-500">R:R</span>
          <span className={cn('font-semibold', parseFloat(rr) >= 2 ? 'text-[var(--bull)]' : 'text-warn')}>
            1:{rr}
          </span>
        </div>
      )}
      {slDist && (
        <div className="flex flex-col gap-0.5">
          <span className="text-slate-500">SL dist</span>
          <span className="text-slate-300">{fmtPrice(slDist)}</span>
        </div>
      )}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

interface OrderEntryFormProps {
  symbol?:       string;
  defaultSide?:     Side;
  defaultLimitPx?:  string;
  defaultSl?:       string;
  defaultTp?:       string;
  /** Pre-filled position size, e.g. the lot size RiskCalculator just sized. */
  defaultQty?:      string;
  onOrderPlaced?: () => void;
}

const ORDER_TYPES: { value: OrderType; label: string }[] = [
  { value: 'market', label: 'Market' },
  { value: 'limit',  label: 'Limit'  },
  { value: 'stop',   label: 'Stop'   },
];

function OrderEntryFormInner({ symbol: symbolProp, defaultSide, defaultLimitPx, defaultSl, defaultTp, defaultQty, onOrderPlaced }: OrderEntryFormProps) {
  const uid        = useId();
  const prices     = useStore((s) => s.prices);
  const account    = useStore((s) => s.account);
  const isBlackout = useStore(selectIsBlackout);
  const qc         = useQueryClient();

  // Every traded symbol, then any live symbol the catalogue does not list — a
  // feed quoting something new is still worth showing, and the order path refuses
  // an unknown symbol honestly rather than pricing it. Slash form matches the
  // WebSocket `price_tick` symbol keys. The form used to fall back to five
  // symbols while the API accepted seventeen, so which instrument a user could
  // trade depended on whether a price tick had arrived for it yet.
  const tradeable = useTradeableSymbols();
  const symbols = [
    ...tradeable.pairs,
    ...Object.keys(prices).filter((s) => !tradeable.pairs.includes(s)),
  ];

  // Controlled by the parent when `symbolProp` is supplied, internal otherwise.
  //
  // This was `useState(symbolProp ?? symbols[0] ?? 'XAU/USD')`, and useState's
  // argument is read once, on mount. On the Trade page the parent passes
  // `symbol={selectedSymbol}` and re-renders with a new value each time you
  // click a symbol card — which this state then ignored, forever holding
  // whatever was selected when the form first mounted (XAU/USD).
  //
  // The card highlighted, the heading changed, the positions table changed, and
  // the order form silently kept trading gold. The symbol dropdown that would
  // have let you correct it is hidden precisely when `symbolProp` is passed
  // (see the `!symbolProp` guard below), so there was no way back.
  //
  // That is a money-path defect, not a cosmetic one: selecting GBP/USD and
  // pressing Buy submitted an order in XAU/USD. The confirmation dialog names
  // the real symbol, which is the only thing that stood between this and a
  // wrong-instrument fill.
  const [internalSymbol, setInternalSymbol] = useState(symbols[0] ?? 'XAU/USD');
  const symbol = symbolProp ?? internalSymbol;
  const setSymbol = setInternalSymbol;
  const [side,      setSide]      = useState<Side>(defaultSide ?? 'buy');
  const [orderType, setOrderType] = useState<OrderType>('market');
  const [qty,       setQty]       = useState(defaultQty ?? '0.01');
  const [limitPx,   setLimitPx]   = useState(defaultLimitPx ?? '');
  const [sl,        setSl]        = useState(defaultSl ?? '');
  const [tp,        setTp]        = useState(defaultTp ?? '');
  const [submitting, setSubmitting] = useState(false);

  // S10-04: `b` / `s` set the direction without reaching for the mouse. Bare
  // letters are safe here only because `useHotkeys` refuses to fire from inside
  // a field or while a dialog is open — without that, typing a quantity would
  // arm a side. Submission is deliberately NOT bound: Enter already submits the
  // form natively, and it still goes through the confirmation.
  useHotkeys({
    b: () => setSide('buy'),
    s: () => setSide('sell'),
  });
  const [result,    setResult]    = useState<{ ok: boolean; msg: string } | null>(null);
  /** The whole outcome of the last attempt, kept so its decision can be opened in place. */
  const [attempt,   setAttempt]   = useState<OrderAttempt | null>(null);
  // Confirmation for capital-committing actions (S10-01). Falls back to
  // "cancel" when no provider is mounted, so an order never proceeds
  // unconfirmed in an isolated render.
  const confirm    = useConfirm();
  // Surfaced in the confirmation so the trader is told when the price the
  // order is sized against may be stale (S9-01).
  // `selectFeedLive`, not `s.feedStale`: connected-with-nothing-received-yet
  // is also not a price you should size an order against (F1-02), and a
  // second local copy of this rule is how S10-02 started.
  const feedLive   = useStore(selectFeedLive);
  const resultTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Auto-clear the result banner after 4 seconds so it doesn't linger.
  // The cleanup also fires on unmount, preventing setState-after-unmount.
  //
  // SUCCESS ONLY. A failure — including "filled but the stop was not placed,
  // this position is UNPROTECTED" (F169) — must stay on screen until the trader
  // dismisses it by acting. Auto-hiding a warning about an unprotected position
  // after four seconds is how it gets missed.
  useEffect(() => {
    if (!result) return;
    if (!result.ok) return;
    if (resultTimer.current) clearTimeout(resultTimer.current);
    resultTimer.current = setTimeout(() => setResult(null), 4_000);
    return () => {
      if (resultTimer.current) {
        clearTimeout(resultTimer.current);
        resultTimer.current = null;
      }
    };
  }, [result]);

  // Clear the timer on unmount regardless of result state.
  useEffect(() => {
    return () => {
      if (resultTimer.current) {
        clearTimeout(resultTimer.current);
        resultTimer.current = null;
      }
    };
  }, []);

  const tick       = prices[symbol];
  const entryPrice = orderType === 'market'
    ? (side === 'buy' ? tick?.ask : tick?.bid) ?? 0
    : parseFloat(limitPx) || 0;

  const handleSubmit = useCallback(async (e: React.FormEvent) => {
    e.preventDefault();
    setResult(null);

    const qtyNum = parseFloat(qty);
    if (!qtyNum || qtyNum <= 0) {
      setResult({ ok: false, msg: 'Quantity must be > 0' });
      return;
    }
    if ((orderType === 'limit' || orderType === 'stop') && !parseFloat(limitPx)) {
      setResult({ ok: false, msg: 'Price required for limit/stop orders' });
      return;
    }

    // Client-side SL direction validation — catches obvious mistakes before
    // the round-trip to the backend. The backend PreTradeGate also validates.
    const slNum = parseFloat(sl);
    if (sl && !Number.isFinite(slNum)) {
      setResult({ ok: false, msg: 'Invalid stop loss value' });
      return;
    }
    if (slNum > 0 && entryPrice > 0) {
      if (side === 'buy' && slNum >= entryPrice) {
        setResult({ ok: false, msg: 'Stop loss must be below entry price for a buy order' });
        return;
      }
      if (side === 'sell' && slNum <= entryPrice) {
        setResult({ ok: false, msg: 'Stop loss must be above entry price for a sell order' });
        return;
      }
    }
    const tpNum = parseFloat(tp);
    if (tp && !Number.isFinite(tpNum)) {
      setResult({ ok: false, msg: 'Invalid take profit value' });
      return;
    }
    if (tpNum > 0 && entryPrice > 0) {
      if (side === 'buy' && tpNum <= entryPrice) {
        setResult({ ok: false, msg: 'Take profit must be above entry price for a buy order' });
        return;
      }
      if (side === 'sell' && tpNum >= entryPrice) {
        setResult({ ok: false, msg: 'Take profit must be below entry price for a sell order' });
        return;
      }
    }

    const payload: OrderPayload = {
      symbol,
      side,
      quantity:   qtyNum,
      order_type: orderType,
    };
    if (orderType !== 'market' && limitPx) payload.price = parseFloat(limitPx);
    if (sl) payload.stop_loss   = parseFloat(sl);
    if (tp) payload.take_profit = parseFloat(tp);

    // Confirm before committing capital.
    //
    // Closing positions — which REDUCES exposure — was already gated behind a
    // danger-variant dialog, while opening one was a single click. The risk
    // asymmetry runs the other way: closing removes market exposure and is
    // recoverable by re-entering; opening commits capital, arms a stop, and is
    // recoverable only by paying the spread again. The confirmation restates
    // magnitude (symbol, side, quantity, entry, stop, max loss) so the person
    // confirming can actually check it, rather than agreeing to a category.
    // See docs/HARDENING_BACKLOG.md S10-01 and S10-03.
    const lines = [
      `${side === 'buy' ? 'BUY' : 'SELL'} ${qtyNum} ${symbol}`,
      orderType === 'market'
        ? `at market${entryPrice > 0 ? ` (~${entryPrice})` : ''}`
        : `${orderType} @ ${payload.price}`,
      sl ? `Stop loss: ${slNum}` : 'Stop loss: NONE',
      tp ? `Take profit: ${tpNum}` : 'Take profit: none',
      slNum > 0 && entryPrice > 0
        ? `Max loss at stop: $${(Math.abs(entryPrice - slNum) * qtyNum).toFixed(2)}`
        : null,
      feedLive ? null : 'WARNING: the price feed is not live — the entry shown may be stale.',
    ].filter(Boolean);

    const ok = await confirm({
      title:        'Place this order?',
      description:  lines.join('\n'),
      confirmLabel: side === 'buy' ? 'Buy' : 'Sell',
      variant:      'danger',
    });
    if (!ok) return;

    setSubmitting(true);
    setAttempt(null);
    try {
      const res = await tradingApi.placeOrder(payload);

      const outcome = describeOrderAcknowledgement(res.data, payload);
      setResult({ ok: outcome.severity === 'success', msg: outcome.message });
      const ack = res.data as { order_id?: string; id?: string; status?: string } | undefined;
      setAttempt({
        kind: 'placed',
        headline: `Sent — ${ack?.status ?? outcome.status ?? 'acknowledged'}`,
        detail: outcome.message,
        orderId: ack?.order_id ?? ack?.id ?? null,
        at: new Date().toISOString(),
      });
      setQty('0.01');
      setSl('');
      setTp('');
      setLimitPx('');
      qc.invalidateQueries({ queryKey: ['positions'] });
      qc.invalidateQueries({ queryKey: ['account'] });
      qc.invalidateQueries({ queryKey: ['trades'] });
      qc.invalidateQueries({ queryKey: ['performance'] });
      qc.invalidateQueries({ queryKey: ['recent-trades-tab'] });
      onOrderPlaced?.();
    } catch (e: unknown) {
      const httpStatus = (e as { response?: { status?: number } })?.response?.status;
      let detail: string;
      if (httpStatus === 503) {
        detail = 'Broker not ready — the paper trading engine is still starting up. Try again in a moment.';
      } else if (httpStatus === 403) {
        detail = extractApiError(e, 'Order rejected — check KYC status or subscription plan.');
      } else {
        // F2-01: the old fallback said "Order failed". On a timeout — reachable
        // at 30s on this axios instance — nothing came back, so whether the
        // broker filled it is unknown, and "failed" invites a second order on
        // top of a live one.
        detail = describeSubmitFailure(e, 'order').message;
      }
      setResult({ ok: false, msg: detail });
      // The refusal's own record. `detail` may be a structured object (error/message/remedy) and
      // the decision id travels on a header — both are lost if the failure is flattened to a string.
      const response = (e as { response?: { data?: { detail?: unknown }; headers?: Record<string, unknown> } })?.response;
      const raw = response?.data?.detail;
      const structured = raw && typeof raw === 'object' ? (raw as { error?: string; message?: string; remedy?: string[] }) : null;
      const decisionHeader = response?.headers?.['x-risk-decision'];
      setAttempt({
        kind: response ? 'refused' : 'unknown',
        headline: response ? `Refused${structured?.error ? ` — ${structured.error}` : ''}` : 'No answer — outcome unknown',
        detail: structured?.message ?? detail,
        remedy: Array.isArray(structured?.remedy) ? structured.remedy : undefined,
        decisionId: typeof decisionHeader === 'string' && decisionHeader ? decisionHeader : null,
        at: new Date().toISOString(),
      });
    } finally {
      setSubmitting(false);
    }
  // entryPrice is derived from tick (live price) and limitPx. It must be in
  // the deps array so handleSubmit always validates SL/TP against the current
  // price rather than the price at the time the callback was last created.
  // Omitting it caused stale-closure bugs where SL/TP validation used an
  // outdated entry price after a price tick updated tick?.ask / tick?.bid.
  }, [symbol, side, orderType, qty, limitPx, sl, tp, entryPrice, qc, onOrderPlaced, confirm, feedLive]);

  return (
    <Panel title="Order Entry">
      {/* Blackout banner — shown when a high-impact macro event is imminent.
          The backend PreTradeGate will also block the order, but we disable
          the form here so the trader gets immediate feedback before submitting. */}
      {isBlackout && (
        <div className="flex items-center gap-2 px-3 py-2 mb-2 rounded bg-[var(--loss)] border border-[var(--loss)]">
          <AlertTriangle size={14} aria-hidden className="text-[var(--on-danger)]" />
          <span className="text-[11px] text-[var(--on-danger)] font-semibold">
            Trading paused — high-impact event blackout active
          </span>
        </div>
      )}
      <form onSubmit={handleSubmit} className="flex flex-col gap-3">

        {/* Symbol selector (only shown when no symbol prop) */}
        {!symbolProp && (
          <Field label="Symbol" id={`${uid}-sym`}>
            <select
              id={`${uid}-sym`}
              value={symbol}
              onChange={(e) => setSymbol(e.target.value)}
              className="w-full bg-[var(--surface)] border border-[var(--border)] rounded px-2.5 py-1.5 text-[12px] text-slate-200 focus:outline-none focus:border-accent"
            >
              {symbols.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </Field>
        )}

        {/* Live price strip */}
        {tick && (
          <div className="flex gap-4 px-2.5 py-2 rounded bg-[var(--surface)] border border-[var(--border)] text-[11px]">
            <div className="flex flex-col gap-0.5">
              <span className="text-slate-500">Bid</span>
              <span className="text-[var(--bear)] font-semibold tabular-nums">{fmtPrice(tick.bid)}</span>
            </div>
            <div className="flex flex-col gap-0.5">
              <span className="text-slate-500">Ask</span>
              <span className="text-[var(--bull)] font-semibold tabular-nums">{fmtPrice(tick.ask)}</span>
            </div>
            <div className="flex flex-col gap-0.5">
              <span className="text-slate-500">Spread</span>
              <span className="text-slate-400 tabular-nums">{fmtPrice(tick.ask - tick.bid, 3)}</span>
            </div>
            {account && (
              <div className="flex flex-col gap-0.5 ml-auto">
                <span className="text-slate-500">Balance</span>
                <span className="text-slate-300 tabular-nums">${account.balance?.toLocaleString()}</span>
              </div>
            )}
          </div>
        )}

        {/* Buy / Sell toggle
            S10-04: `aria-pressed` and a named group. These are buttons whose
            selected state lived only in a CSS class, so nothing announced which
            direction the order would go — on the control that decides exactly
            that, next to a submit button that commits capital. The green/red
            distinction was also the sole visual carrier, which is the F7-01
            question applied to a control rather than a readout. */}
        <div className="grid grid-cols-2 gap-1.5" role="group" aria-label="Order side">
          {(['buy', 'sell'] as Side[]).map((s) => (
            <button
              key={s}
              type="button"
              aria-pressed={side === s}
              onClick={() => setSide(s)}
              className={cn(
                'py-2 rounded font-bold text-[13px] border transition-colors',
                side === s && s === 'buy'
                  ? 'bg-[var(--raised)] border-[var(--bull)]/50 text-[var(--bull)]'
                  : side === s && s === 'sell'
                  ? 'bg-[var(--raised)] border-[var(--bear)]/50 text-[var(--bear)]'
                  : 'bg-transparent border-[var(--border)] text-slate-500 hover:border-[var(--border-strong)]',
              )}
            >
              {s === 'buy' ? '▲ Buy' : '▼ Sell'}
              <span className="ml-1 text-[9px]" aria-hidden="true">
                {s === 'buy' ? 'B' : 'S'}
              </span>
            </button>
          ))}
        </div>

        {/* Order type tabs — same treatment (S10-04). */}
        <div className="flex gap-1" role="group" aria-label="Order type">
          {ORDER_TYPES.map(({ value, label }) => (
            <button
              key={value}
              type="button"
              aria-pressed={orderType === value}
              onClick={() => setOrderType(value)}
              className={cn(
                'flex-1 py-1 rounded text-[11px] font-semibold border transition-colors',
                orderType === value
                  ? 'bg-accent-soft border-accent text-[var(--link)]'
                  : 'bg-transparent border-[var(--border)] text-slate-500 hover:border-[var(--border-strong)]',
              )}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Quantity */}
        <Field label="Quantity (lots)" id={`${uid}-qty`} hint="Min 0.01 lot">
          <NumInput
            id={`${uid}-qty`}
            value={qty}
            onChange={setQty}
            placeholder="0.01"
            step="0.01"
            min="0.01"
          />
        </Field>

        {/* Limit / Stop price */}
        {orderType !== 'market' && (
          <Field
            label={orderType === 'limit' ? 'Limit Price' : 'Stop Price'}
            id={`${uid}-px`}
          >
            <NumInput
              id={`${uid}-px`}
              value={limitPx}
              onChange={setLimitPx}
              placeholder={tick ? fmtPrice(entryPrice) : '0.00'}
              step="0.01"
            />
          </Field>
        )}

        {/* SL / TP row */}
        <div className="grid grid-cols-2 gap-2">
          <Field label="Stop Loss" id={`${uid}-sl`}>
            <NumInput
              id={`${uid}-sl`}
              value={sl}
              onChange={setSl}
              placeholder="Optional"
              step="0.01"
            />
          </Field>
          <Field label="Take Profit" id={`${uid}-tp`}>
            <NumInput
              id={`${uid}-tp`}
              value={tp}
              onChange={setTp}
              placeholder="Optional"
              step="0.01"
            />
          </Field>
        </div>

        {/* Risk preview */}
        <RiskPreview side={side} entry={entryPrice} sl={sl} tp={tp} qty={qty} />

        {/* What the server will check, and how much room is left — before the button.
            The ticket used to communicate the limits only by tripping them: the refusal
            arrived as `403 Risk check failed: Size 4250.00 exceeds maximum 2000.00`. This
            reads the same config the gate reads (GET /api/trading/risk-limits). */}
        <PreTradeRisk
          symbol={symbol}
          side={side}
          quantity={parseFloat(qty) || 0}
          entryPrice={entryPrice}
          stopLoss={parseFloat(sl) > 0 ? parseFloat(sl) : undefined}
        />

        {/* Submit — also disabled during macro blackout windows */}
        <button
          type="submit"
          disabled={submitting || isBlackout}
          title={isBlackout ? 'Trading paused — blackout window active' : undefined}
          className={cn(
            'w-full py-2.5 rounded font-bold text-[13px] border-none transition-colors',
            'disabled:opacity-40 disabled:cursor-not-allowed',
            side === 'buy'
              ? 'bg-[var(--bull)] text-[var(--on-gain)] hover:brightness-110'
              : 'bg-[var(--bear)] text-[var(--on-danger)] hover:brightness-110',
          )}
        >
          {isBlackout
            ? 'Blackout — trading paused'
            : submitting
            ? 'Placing…'
            : `${side === 'buy' ? '▲ Buy' : '▼ Sell'} ${qty || '0'} ${symbol}`}
        </button>

        {/* Result message */}
        {/* One statement of the outcome: the trail below carries the server's words, the remedy
            and the record. The bare line stays for local validation, where no attempt exists. */}
        {result && !attempt && (
          <div
            role="alert"
            className={cn(
              'px-3 py-2 rounded text-[11px] font-medium border',
              result.ok
                ? 'bg-[var(--raised)] border-[var(--bull)]/20 text-[var(--bull)]'
                : 'bg-[var(--raised)] border-[var(--bear)]/20 text-[var(--bear)]',
            )}
          >
            {result.msg}
          </div>
        )}

        <OrderAttemptTrail attempt={attempt} />
      </form>
    </Panel>
  );
}

// ── Exports ───────────────────────────────────────────────────────────────────

export { OrderEntryFormInner as OrderEntryForm };
export const OrderEntryFormGuarded = withPanelGuard(OrderEntryFormInner, 'Order Entry', 6);
export default OrderEntryFormInner;

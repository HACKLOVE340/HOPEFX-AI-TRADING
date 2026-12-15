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

import { useTradingMode } from '../../hooks/useTradingMode';
import React, { useState, useCallback, useEffect, useRef, useId } from 'react';
import { findApprovedRequestId } from '../../lib/liveApprovals';
import { usePersistedDraft } from '../../lib/continuity';
import { orderKeyFor, settleOrderKey, submitOutcomeUnknown } from '../../lib/orderIdempotency';
import { useQueryClient } from '@tanstack/react-query';
import { useStore, selectIsBlackout, selectFeedLive } from '../../store';
import { tradingApi } from '../../hooks/useApi';
import { FALLBACK_TRADEABLE_SYMBOLS } from '../../hooks/useInstrumentSpecs';
import { Panel } from '../ui/Panel';
import { withPanelGuard } from '../ui/withPanelGuard';
import { fmtPrice, cn, extractApiError, describeOrderAcknowledgement, describeSubmitFailure } from '../../lib/utils';
import { useConfirm } from '../ConfirmDialog';
import { useHotkeys } from '../../hooks/useHotkeys';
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
  /** An approved live-order request for exactly this order (src/lib/liveApprovals.ts). */
  approval_request_id?: string;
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
      <label id={`${id}-label`} htmlFor={id} className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)]">
        {label}
      </label>
      {children}
      {hint && <span className="text-[10px] text-[var(--text-muted)]">{hint}</span>}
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
        'text-[12px] text-[var(--text-strong)] placeholder-slate-600',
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
          <span className="text-[var(--text-muted)]">Max loss</span>
          <span className="text-[var(--bear)] font-semibold">${maxLoss}</span>
        </div>
      )}
      {rr && (
        <div className="flex flex-col gap-0.5">
          <span className="text-[var(--text-muted)]">R:R</span>
          <span className={cn('font-semibold', parseFloat(rr) >= 2 ? 'text-[var(--bull)]' : 'text-warn')}>
            1:{rr}
          </span>
        </div>
      )}
      {slDist && (
        <div className="flex flex-col gap-0.5">
          <span className="text-[var(--text-muted)]">SL dist</span>
          <span className="text-[var(--text)]">{fmtPrice(slDist)}</span>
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

// The offline dropdown is the strip's verified fallback, not a third list
// (ADR 0047): FALLBACK_TRADEABLE_SYMBOLS is pinned to the catalogue — and via
// ADR 0046 to the broadcast set and the order gate — by
// tests/unit/test_instrument_specs_match_the_frontend.py. The five-symbol
// list this used to carry was nobody's verified opinion; it agreed with the
// gate's old 8 only by omitting four instruments the deployment prices.
const ORDER_TYPES: { value: OrderType; label: string }[] = [
  { value: 'market', label: 'Market' },
  { value: 'limit',  label: 'Limit'  },
  { value: 'stop',   label: 'Stop'   },
];

/** Store scope of the one unsent order ticket (standard §S2). */
export const TICKET_DRAFT_SCOPE = 'order-ticket';

/** What an unsent ticket keeps. Never an idempotency key or a confirmation. */
interface TicketDraft {
  symbol: string; side: Side; orderType: OrderType;
  qty: string; limitPx: string; sl: string; tp: string;
}

function OrderEntryFormInner({ symbol: symbolProp, defaultSide, defaultLimitPx, defaultSl, defaultTp, defaultQty, onOrderPlaced }: OrderEntryFormProps) {
  const uid        = useId();
  const prices     = useStore((s) => s.prices);
  const account    = useStore((s) => s.account);
  const isBlackout = useStore(selectIsBlackout);
  const qc         = useQueryClient();

  // Derive available symbols from live price keys so the selector always
  // matches what the backend is actually sending. Fall back to the static
  // list until the first tick arrives.
  const liveSymbols = Object.keys(prices);
  const symbols = liveSymbols.length > 0 ? liveSymbols : FALLBACK_TRADEABLE_SYMBOLS;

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
  // An unsent ticket survives leaving the page and reloading it (standard §S).
  // It is restored only when the caller did not open the ticket pre-filled,
  // it comes back MARKED as an unsent draft, and nothing here submits it: the
  // confirmation and its re-read of the live price still stand between it and
  // an order. It is cleared the moment the order is SENT — not when it
  // succeeds — so a reload while the outcome is unknown cannot offer the same
  // order again.
  //
  // A ticket the caller pre-filled (a signal on /trade) keeps its own draft,
  // keyed by exactly what it was pre-filled with: editing the quantity of the
  // same signal, leaving and coming back restores the edit (audit T-01), while
  // a different signal, or a plain ticket, never inherits it.
  const prefilled = defaultSide !== undefined || defaultQty !== undefined || defaultLimitPx !== undefined
    || defaultSl !== undefined || defaultTp !== undefined;
  const prefill = {
    side: defaultSide ?? 'buy', qty: defaultQty ?? '0.01', limitPx: defaultLimitPx ?? '',
    sl: defaultSl ?? '', tp: defaultTp ?? '',
  };
  const draftScope = prefilled
    ? `${TICKET_DRAFT_SCOPE}:${symbolProp ?? ''}:${JSON.stringify(prefill)}`
    : TICKET_DRAFT_SCOPE;
  const draft = usePersistedDraft<TicketDraft | null>(draftScope, null);
  const restoredDraft = draft.restored ? draft.value : null;
  const [showRestored, setShowRestored] = useState(restoredDraft !== null);

  const [internalSymbol, setInternalSymbol] = useState(restoredDraft?.symbol ?? symbols[0] ?? 'XAU/USD');
  const symbol = symbolProp ?? internalSymbol;
  const setSymbol = setInternalSymbol;
  const [side,      setSide]      = useState<Side>(restoredDraft?.side ?? defaultSide ?? 'buy');
  const [orderType, setOrderType] = useState<OrderType>(restoredDraft?.orderType ?? 'market');
  const [qty,       setQty]       = useState(restoredDraft?.qty ?? defaultQty ?? '0.01');
  const [limitPx,   setLimitPx]   = useState(restoredDraft?.limitPx ?? defaultLimitPx ?? '');
  const [sl,        setSl]        = useState(restoredDraft?.sl ?? defaultSl ?? '');
  const [tp,        setTp]        = useState(restoredDraft?.tp ?? defaultTp ?? '');
  const [submitting, setSubmitting] = useState(false);

  // The fields as they were when an order was last SENT. While the ticket
  // still holds exactly those, it is not a draft any more.
  const sentRef = useRef<string | null>(null);
  const { save: saveDraft, clear: clearDraft } = draft;
  useEffect(() => {
    const current: TicketDraft = { symbol: internalSymbol, side, orderType, qty, limitPx, sl, tp };
    const json = JSON.stringify(current);
    if (json === sentRef.current) return;
    sentRef.current = null;
    // Untouched = exactly what the ticket opened with (the caller's pre-fill,
    // or the plain defaults). There is nothing to remember then.
    const untouched = side === prefill.side && orderType === 'market' && qty === prefill.qty
      && limitPx === prefill.limitPx && sl === prefill.sl && tp === prefill.tp;
    if (untouched) clearDraft();
    else saveDraft(current);
    // prefill is derived from the default* props, which are in draftScope;
    // saveDraft/clearDraft change with it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [internalSymbol, side, orderType, qty, limitPx, sl, tp, saveDraft, clearDraft]);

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
  // Unknown counts as live: the unknown case must not be the loose one.
  const tradingMode = useTradingMode();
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
      // §D3: the button names the action and its size, e.g. "Sell 0.5 XAUUSD".
      confirmLabel: `${side === 'buy' ? 'Buy' : 'Sell'} ${qtyNum} ${symbol}`,
      variant:      'danger',
      // Page audit 2026-11-24: on a stale feed the warning was skimmable and
      // Confirm was one click. It now needs an explicit tick; the server's own
      // stale-price refusal is unchanged.
      // Owner decision 2026-11-24: on a stale feed, a market order in LIVE (or
      // an unknown mode) is blocked outright; in PAPER it is acknowledged.
      blocked: !feedLive && orderType === 'market' && tradingMode !== 'paper'
        ? `This market order cannot be placed: live trading${tradingMode === null ? ' (or a mode that could not be read)' : ''} needs a live price, and the price feed is not live.`
        : undefined,
      acknowledge:  feedLive
        ? undefined
        : 'I understand the price feed is not live: this order may be refused, or fill away from the price shown.',
    });
    if (!ok) return;

    // Sent: from here on this ticket is an order whose outcome may be unknown,
    // never a draft to offer again.
    const ticket = JSON.stringify({ symbol: internalSymbol, side, orderType, qty, limitPx, sl, tp });
    sentRef.current = ticket;
    // One Idempotency-Key per ticket: a retry of a ticket whose outcome is
    // unknown sends the same key, so the server refuses it instead of placing
    // a second order (lib/orderIdempotency.ts).
    const idempotencyKey = orderKeyFor(ticket);
    clearDraft();
    setShowRestored(false);
    setSubmitting(true);
    try {
      // A live order needs a second person's approval for exactly this order; attach
      // the approved request if the trader has one. Paper orders never need it.
      if (tradingMode !== 'paper') {
        const approvalId = await findApprovedRequestId({ symbol, side, quantity: qtyNum });
        if (approvalId) payload.approval_request_id = approvalId;
      }
      const res = await tradingApi.placeOrder(payload, idempotencyKey);
      settleOrderKey(ticket, false);

      const outcome = describeOrderAcknowledgement(res.data, payload);
      setResult({ ok: outcome.severity === 'success', msg: outcome.message });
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
      settleOrderKey(ticket, submitOutcomeUnknown(e));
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
    } finally {
      setSubmitting(false);
    }
  // entryPrice is derived from tick (live price) and limitPx. It must be in
  // the deps array so handleSubmit always validates SL/TP against the current
  // price rather than the price at the time the callback was last created.
  // Omitting it caused stale-closure bugs where SL/TP validation used an
  // outdated entry price after a price tick updated tick?.ask / tick?.bid.
  }, [symbol, internalSymbol, side, orderType, qty, limitPx, sl, tp, entryPrice, qc, onOrderPlaced, confirm, feedLive, tradingMode, clearDraft]);

  return (
    <Panel title="Order Entry">
      {/* Blackout banner — shown when a high-impact macro event is imminent.
          The backend PreTradeGate will also block the order, but we disable
          the form here so the trader gets immediate feedback before submitting. */}
      {isBlackout && (
        <div className="flex items-center gap-2 px-3 py-2 mb-2 rounded bg-loss border border-loss">
          <AlertTriangle size={14} aria-hidden className="text-loss" />
          <span className="text-[11px] text-loss font-semibold">
            Trading paused — high-impact event blackout active
          </span>
        </div>
      )}
      {showRestored && (
        <div role="status" data-testid="order-draft-restored"
             className="flex items-center justify-between gap-2 px-3 py-2 mb-2 rounded border border-warn bg-warn">
          <span className="text-[11px] text-warn font-semibold">
            Unsent draft restored. Nothing has been sent; the price is read live again when you place it.
          </span>
          <button type="button" className="text-[11px] underline text-warn"
                  onClick={() => {
                    clearDraft(); setShowRestored(false);
                    setSide(defaultSide ?? 'buy'); setOrderType('market'); setQty(defaultQty ?? '0.01');
                    setLimitPx(defaultLimitPx ?? ''); setSl(defaultSl ?? ''); setTp(defaultTp ?? '');
                  }}>
            Discard draft
          </button>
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
              className="w-full bg-[var(--surface)] border border-[var(--border)] rounded px-2.5 py-1.5 text-[12px] text-[var(--text-strong)] focus:outline-none focus:border-accent"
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
              <span className="text-[var(--text-muted)]">Bid</span>
              <span className="text-[var(--bear)] font-semibold tabular-nums">{fmtPrice(tick.bid)}</span>
            </div>
            <div className="flex flex-col gap-0.5">
              <span className="text-[var(--text-muted)]">Ask</span>
              <span className="text-[var(--bull)] font-semibold tabular-nums">{fmtPrice(tick.ask)}</span>
            </div>
            <div className="flex flex-col gap-0.5">
              <span className="text-[var(--text-muted)]">Spread</span>
              <span className="text-[var(--text-dim)] tabular-nums">{fmtPrice(tick.ask - tick.bid, 3)}</span>
            </div>
            {account && (
              <div className="flex flex-col gap-0.5 ml-auto">
                <span className="text-[var(--text-muted)]">Balance</span>
                <span className="text-[var(--text)] tabular-nums">${account.balance?.toLocaleString()}</span>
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
                  : 'bg-transparent border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--border-strong)]',
              )}
            >
              {s === 'buy' ? '▲ Buy' : '▼ Sell'}
              <span className="ml-1 text-[9px] opacity-50" aria-hidden="true">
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
                  : 'bg-transparent border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--border-strong)]',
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

        {/* Submit — also disabled during macro blackout windows */}
        <button
          type="submit"
          disabled={submitting || isBlackout}
          title={isBlackout ? 'Trading paused — blackout window active' : undefined}
          className={cn(
            'w-full py-2.5 rounded font-bold text-[13px] border-none transition-colors',
            'disabled:opacity-40 disabled:cursor-not-allowed',
            side === 'buy'
              ? 'bg-[var(--bull)] text-[var(--surface)] hover:bg-[var(--bull)]'
              : 'bg-[var(--bear)] text-[var(--on-danger)] hover:bg-[var(--bear)]',
          )}
        >
          {isBlackout
            ? 'Blackout — trading paused'
            : submitting
            ? 'Placing…'
            : `${side === 'buy' ? '▲ Buy' : '▼ Sell'} ${qty || '0'} ${symbol}`}
        </button>

        {/* Result message */}
        {result && (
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
      </form>
    </Panel>
  );
}

// ── Exports ───────────────────────────────────────────────────────────────────

export { OrderEntryFormInner as OrderEntryForm };
export const OrderEntryFormGuarded = withPanelGuard(OrderEntryFormInner, 'Order Entry', 6);
export default OrderEntryFormInner;

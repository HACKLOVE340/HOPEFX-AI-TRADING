/**
 * components/panels/LivePriceTicker.tsx
 * Top-of-dashboard XAUUSD live price bar.
 * Shows: bid/ask, spread, mid, change%, volume delta, OFI, tick quality.
 * Flashes green/red on price direction change.
 */

import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useStore } from '../../store';
import { fmtPrice, fmtPctRaw, fmtSpread, cn, qualityIsMeaningful } from '../../lib/utils';
import { StatusDot } from '../ui/StatusDot';
import { DataAge } from '../ui/DataAge';
import { Sparkline } from '../ui/Sparkline';
import type { PriceTick } from '../../types';

// ── Single symbol ticker cell ─────────────────────────────────────────────────

interface TickerCellProps {
  symbol:  string;
  tick:    PriceTick | undefined;
  history: PriceTick[];
  active?: boolean;
}

function TickerCell({ symbol, tick, history, active }: TickerCellProps) {
  const navigate = useNavigate();
  const prevMid  = useRef<number | null>(null);
  const [flash, setFlash] = useState<'bull' | 'bear' | null>(null);
  const mid = tick?.mid;
  // Drill-down (audit FA-02): the most tappable thing on screen used to be
  // inert. A price row opens the instrument on the Trade page.
  const tradeTarget = `/trade?symbol=${encodeURIComponent(symbol.replace('_', '/'))}`;

  useEffect(() => {
    // Bound before the effect, so the dependency IS the value read rather than
    // a narrowing of a wider object. Depending on `tick` would re-run this on
    // every tick whose mid did not move, flashing the ticker for nothing.
    if (mid === undefined) return;
    if (prevMid.current !== null) {
      const dir = mid > prevMid.current ? 'bull' : mid < prevMid.current ? 'bear' : null;
      if (dir) {
        setFlash(dir);
        const t = setTimeout(() => setFlash(null), 400);
        return () => clearTimeout(t);
      }
    }
    prevMid.current = mid;
  }, [mid]);

  const sparkData = history.slice(-40).map((t) => t.mid);
  const change    = tick?.change_pct ?? 0;
  const isUp      = change >= 0;

  return (
    <div
      role="link"
      tabIndex={0}
      aria-label={`Open ${symbol} on the Trade page`}
      title={`Trade ${symbol}`}
      onClick={() => navigate(tradeTarget)}
      onKeyDown={(e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); navigate(tradeTarget); }
      }}
      className={cn(
        'flex items-center gap-4 px-5 py-3 border-r border-[var(--border)] transition-colors duration-300 cursor-pointer hover:bg-[var(--surface-hover)] focus-visible:outline focus-visible:outline-1 focus-visible:outline-[var(--focus)]',
        active && 'bg-[var(--raised)]',
        flash === 'bull' && 'bg-[var(--bull)]/5',
        flash === 'bear' && 'bg-[var(--bear)]/5',
      )}
    >
      {/* Symbol */}
      <div className="flex flex-col gap-0.5 min-w-[72px]">
        <span className="text-[11px] font-semibold text-slate-200 tracking-wider">{symbol}</span>
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">
          {tick?.paper_only ? 'Paper reference · not live' : (tick?.quality ?? '—')}
        </span>
      </div>

      {/* Bid / Ask */}
      <div className="flex flex-col gap-0.5 min-w-[120px]">
        <div className="flex items-baseline gap-2">
          <span className="text-[10px] text-slate-600 w-5">BID</span>
          <span
            className={cn(
              'font-mono tabular-nums text-sm font-semibold transition-colors duration-200',
              flash === 'bear' ? 'text-[var(--bear)]' : 'text-slate-200',
            )}
          >
            {tick ? fmtPrice(tick.bid) : '—'}
          </span>
        </div>
        <div className="flex items-baseline gap-2">
          <span className="text-[10px] text-slate-600 w-5">ASK</span>
          <span
            className={cn(
              'font-mono tabular-nums text-sm font-semibold transition-colors duration-200',
              flash === 'bull' ? 'text-[var(--bull)]' : 'text-slate-200',
            )}
          >
            {tick ? fmtPrice(tick.ask) : '—'}
          </span>
        </div>
      </div>

      {/* Mid + change */}
      <div className="flex flex-col gap-0.5 min-w-[100px]">
        <span className="font-mono tabular-nums text-base font-bold text-[var(--accent)]">
          {tick ? fmtPrice(tick.mid) : '—'}
        </span>
        <span
          className={cn(
            'text-[11px] font-mono tabular-nums font-semibold',
            isUp ? 'text-[var(--bull)]' : 'text-[var(--bear)]',
          )}
        >
          {tick ? fmtPctRaw(change) : '—'}
        </span>
      </div>

      {/* Spread */}
      <div className="flex flex-col gap-0.5 min-w-[72px]">
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">Spread</span>
        <span className="font-mono tabular-nums text-xs text-warn">
          {tick ? fmtSpread(tick.spread) : '—'}
        </span>
      </div>

      {/* Sparkline */}
      <div className="hidden sm:block">
        <Sparkline data={sparkData} width={72} height={24} />
      </div>
    </div>
  );
}

// ── Microstructure strip ──────────────────────────────────────────────────────

/**
 * Ticks required before order-flow statistics mean anything.
 *
 * OFI and buy pressure are normalised ratios: with three ticks that all went
 * the same way they read 100.0% and paint a full green bar — visually identical
 * to 100% across a thousand ticks, and carrying none of the same information.
 * The deployed terminal showed exactly that: `OFI 100.0%  BUY PRESS 100%` beside
 * `TICKS 3`.
 *
 * The engine's arithmetic is correct; what was wrong is presenting a
 * three-sample estimate with the confidence of a converged one. Below this
 * threshold the ratios are withheld and the tick count is shown instead, so the
 * strip says "not enough data yet" rather than "the market is 100% bid".
 */
const MIN_TICKS_FOR_FLOW = 30;

function MicroStrip() {
  const micro = useStore((s) => s.microstructure);

  if (!micro) return null;

  const ticks    = micro.tick_count ?? 0;
  const enough   = ticks >= MIN_TICKS_FOR_FLOW;
  const ofi      = micro.order_flow_imbalance;
  const delta    = micro.volume_delta;
  const pressure = micro.buy_pressure;
  const ofiColor = !enough ? 'var(--text-muted)' : ofi > 0.1 ? 'var(--bull)' : ofi < -0.1 ? 'var(--bear)' : 'var(--warn)';

  return (
    <div className="flex items-center gap-6 px-5 py-2 border-t border-[var(--border)] bg-[var(--bg)]">
      <div className="flex items-center gap-1.5">
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">OFI</span>
        <span
          className="font-mono tabular-nums text-[11px] font-semibold"
          style={{ color: ofiColor }}
          title={enough ? undefined : `Needs ${MIN_TICKS_FOR_FLOW} ticks; have ${ticks}`}
        >
          {enough ? `${(ofi * 100).toFixed(1)}%` : '—'}
        </span>
      </div>
      <div className="flex items-center gap-1.5">
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">Δ Vol</span>
        <span
          className={cn(
            'font-mono tabular-nums text-[11px] font-semibold',
            delta >= 0 ? 'text-[var(--bull)]' : 'text-[var(--bear)]',
          )}
        >
          {enough ? `${delta >= 0 ? '+' : ''}${delta.toFixed(0)}` : '—'}
        </span>
      </div>
      <div className="flex items-center gap-1.5">
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">Buy Press</span>
        <div className="flex items-center gap-1">
          <div className="w-16 h-1 bg-[var(--border)] rounded-full overflow-hidden">
            <div
              className="h-full rounded-full"
              style={{
                width:           enough ? `${pressure * 100}%` : '0%',
                backgroundColor: pressure > 0.6 ? 'var(--bull)' : pressure < 0.4 ? 'var(--bear)' : 'var(--warn)',
              }}
            />
          </div>
          <span className="font-mono tabular-nums text-[10px] text-slate-400">
            {enough ? `${(pressure * 100).toFixed(0)}%` : '—'}
          </span>
        </div>
      </div>
      <div className="flex items-center gap-1.5">
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">VWAP</span>
        <span className="font-mono tabular-nums text-[11px] text-slate-300">
          {fmtPrice(micro.vwap)}
        </span>
      </div>
      <div className="flex items-center gap-1.5">
        <span className="text-[9px] text-slate-600 uppercase tracking-widest">Ticks</span>
        <span
          className="font-mono tabular-nums text-[11px]"
          style={{ color: enough ? 'var(--text-dim)' : 'var(--warn)' }}
          title={enough ? undefined : `Order-flow statistics need ${MIN_TICKS_FOR_FLOW} ticks`}
        >
          {ticks.toLocaleString()}
        </span>
      </div>
    </div>
  );
}

// ── Main ticker bar ───────────────────────────────────────────────────────────

// Slash format matches the WebSocket price_tick symbol keys sent by ws_live.py.
//
// This strip was pinned to five pairs while the platform trades seventeen, and a
// live ticker is precisely the surface where that shows: a price arriving for
// XPT/USD appeared in the store and nowhere on screen. The strip now carries the
// server catalogue, quoted symbols first, and any priced symbol outside the
// catalogue at the end — a feed quoting something new is still worth a cell.
export function LivePriceTicker() {
  const tradeable = useTradeableSymbols();
  const prices    = useStore((s) => s.prices);
  const histories = useStore((s) => s.priceHistory);
  const wsStatus  = useStore((s) => s.wsStatus);
  const quality   = useStore((s) => s.orchestratorHealth?.quality_score);
  // S9-02: `quality_score` is assigned when a tick is ingested and never
  // re-evaluated as it ages, so a tick graded GOOD at 14:00 still read 94% at
  // 15:00. Paired with S9-01's frozen price, the one visible freshness cue
  // reinforced the illusion instead of correcting it. Gate it on arrival time.
  const lastDataAt = useStore((s) => s.lastDataAt);
  const feedStale  = useStore((s) => s.feedStale);
  const qualityLive = !feedStale && qualityIsMeaningful(lastDataAt);

  // Quoted symbols in catalogue order, then anything else the feed is carrying.
  // With no quotes yet the catalogue itself renders, so the strip shows the
  // universe instead of a five-symbol literal with nothing behind it.
  const quotedCatalogue = tradeable.pairs.filter((sym) => prices[sym]);
  const tickerSymbols = quotedCatalogue.length > 0
    ? [...quotedCatalogue, ...Object.keys(prices).filter((s) => !tradeable.pairs.includes(s))]
    : tradeable.pairs;

  return (
    <div className="bg-[var(--surface)] border-b border-[var(--border)] shrink-0">
      {/* Top bar: symbols */}
      <div className="flex items-stretch overflow-x-auto scrollbar-terminal">
        {tickerSymbols.map((sym) => (
          <TickerCell
            key={sym}
            symbol={sym}
            tick={prices[sym]}
            history={histories[sym] ?? []}
            active={sym === 'XAU/USD'}
          />
        ))}

        {/* Right: connection status + quality */}
        <div className="ml-auto flex items-center gap-4 px-5 shrink-0">
          {quality != null && (
            <div className="flex flex-col items-end gap-0.5">
              <span className="text-[9px] text-slate-600 uppercase tracking-widest">
                Data Quality
              </span>
              <span
                className="font-mono tabular-nums text-xs font-semibold"
                title={
                  qualityLive
                    ? 'Ingest quality of the most recent tick'
                    : 'This score was recorded when the last tick arrived. It does not describe the feed right now.'
                }
                style={{
                  // Never paint a confident green on a score whose data has
                  // gone stale — that is the S9-02 defect exactly.
                  color: !qualityLive
                    ? 'var(--text-muted)'
                    : quality > 0.8
                      ? 'var(--bull)'
                      : quality > 0.5
                        ? 'var(--warn)'
                        : 'var(--loss)',
                }}
              >
                {(quality * 100).toFixed(0)}%{qualityLive ? '' : ' (as of last tick)'}
              </span>
            </div>
          )}

          {/* S10-05: there was no data-age indicator anywhere in the app, so a
              frozen price and a live one looked identical. */}
          <div className="flex flex-col items-end gap-0.5">
            <span className="text-[9px] text-slate-600 uppercase tracking-widest">Updated</span>
            <DataAge at={lastDataAt} />
          </div>

          <StatusDot status={wsStatus} label={wsStatus} size="md" />
        </div>
      </div>

      {/* Microstructure strip */}
      <MicroStrip />
    </div>
  );
}

// ── Guarded export (ErrorBoundary + Suspense) ─────────────────────────────────
import { withPanelGuard } from '../ui/withPanelGuard';
import { useTradeableSymbols } from '../../hooks/useTradeableSymbols';
export const LivePriceTickerGuarded = withPanelGuard(LivePriceTicker, 'Price Ticker', 2);

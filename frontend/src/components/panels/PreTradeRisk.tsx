/**
 * Pre-trade risk: what this order costs, and how much room is left — before the button.
 *
 * The ticket could only tell a trader the cost of an order by *submitting* it. The refusal
 * came back as `403 Risk check failed: Size 4250.00 exceeds maximum 2000.00` (measured on
 * this deployment), so the limits were discoverable only by tripping them. The audit's
 * institutional baseline calls the missing thing "limit utilisation" and measured it in
 * **0 of 82** components (F-40).
 *
 * Two halves, deliberately separated because they answer different questions:
 *
 *   THIS ORDER   — notional, % of equity, margin at the venue's leverage, and the money at
 *                  risk if the stop is hit. All computed from the form's own state, so it
 *                  updates as the trader types rather than on submit.
 *   THE ACCOUNT  — the server's limits and current use, from `GET /api/trading/risk-limits`,
 *                  which reads the same `RiskConfig` the pre-trade gate reads.
 *
 * Rules this panel follows, because a risk panel that lies is worse than none:
 *   - a limit the server could not read renders "not reported" with no bar, never a default;
 *   - utilisation needs both a limit and a measurement; one of them missing means no bar and
 *     the reason is named;
 *   - colour is never the only signal: every bar carries its number and its limit as text;
 *   - risk without a stop is stated as the conservative assumption the gate itself makes
 *     ("no stop — the full notional counts as risk"), not silently as zero.
 */
import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { AlertTriangle, ShieldCheck } from 'lucide-react';
import { api } from '../../hooks/useApi';

interface Limit {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  source: string;
  measured: boolean;
  note?: string;
}

interface RiskLimits {
  limits: Limit[];
  used: {
    equity?: number | null;
    open_positions?: number | null;
    gross_notional?: number | null;
    positions_measured?: number;
    positions_unmeasured?: number;
    largest_position_pct?: number | null;
    margin_used?: number | null;
    open_risk_pct?: number | null;
    halted?: boolean;
    halt_reason?: string | null;
    streak_halted?: boolean;
  };
  checks: string[];
  account: { isolated: boolean; source: string };
  measured_at: string;
}

const usd = (n: number, d = 2) =>
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: d });

const Row: React.FC<{
  label: string;
  value: string;
  note?: string;
  testId?: string;
}> = ({ label, value, note, testId }) => (
  <div
    data-testid={testId}
    style={{ alignItems: 'baseline', display: 'flex', gap: 8, justifyContent: 'space-between', padding: '3px 0' }}
  >
    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{label}</span>
    <span
      style={{
        color: 'var(--text)',
        fontFamily: 'var(--font-mono)',
        fontSize: 'var(--fs-label)',
        fontVariantNumeric: 'tabular-nums',
        textAlign: 'right',
      }}
    >
      {value}
      {note ? <span style={{ color: 'var(--text-dim)', marginLeft: 6 }}>{note}</span> : null}
    </span>
  </div>
);

/** A limit with its headroom. The bar is decoration; the numbers are the message. */
const Utilisation: React.FC<{
  label: string;
  used: number | null;
  limit: number | null;
  unit: string;
  /** Printed beside the bar, e.g. "3 of 3 positions". */
  reading: string;
  reason?: string;
}> = ({ label, used, limit, unit, reading, reason }) => {
  const ratio = used !== null && limit !== null && limit > 0 ? used / limit : null;
  // Thresholds are informational, not enforcement — the server refuses, this warns.
  const tone = ratio === null ? 'var(--text-dim)' : ratio >= 1 ? 'var(--loss)' : ratio >= 0.8 ? 'var(--warn)' : 'var(--gain)';
  return (
    <div style={{ padding: '5px 0' }} data-testid={`utilisation-${label.toLowerCase().replace(/\s+/g, '-')}`}>
      <div style={{ display: 'flex', gap: 8, justifyContent: 'space-between' }}>
        <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{label}</span>
        <span
          style={{
            color: ratio === null ? 'var(--text-dim)' : 'var(--text)',
            fontFamily: 'var(--font-mono)',
            fontSize: 'var(--fs-label)',
            fontVariantNumeric: 'tabular-nums',
          }}
        >
          {reading}
          {limit !== null ? <span style={{ color: 'var(--text-dim)' }}> / limit {limit}{unit}</span> : null}
        </span>
      </div>
      {ratio === null ? (
        <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-micro)', marginTop: 2 }}>
          {/*
            Which half is missing decides the sentence. `used === null` means this order's
            size is not known yet (no price, no quantity); `limit === null` means the server
            did not report the limit. The first version printed "not reported by the server"
            for both, which was a false statement about the server in the common case — the
            live capture on 2026-10-15 read `— / limit 2%` one line above it.
          */}
          {reason ??
            (limit === null
              ? 'the server did not report this limit — no bar is drawn'
              : 'this order\u2019s size is not known yet — no bar is drawn until it is')}
        </div>
      ) : (
        <div
          role="meter"
          aria-valuenow={Math.round(Math.min(ratio, 1) * 100)}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`${label}: ${reading} of ${limit}${unit}`}
          style={{ background: 'var(--sunken)', borderRadius: 3, height: 5, marginTop: 4, overflow: 'hidden' }}
        >
          <div style={{ background: tone, height: '100%', width: `${Math.min(ratio, 1) * 100}%` }} />
        </div>
      )}
    </div>
  );
};

export interface PreTradeRiskProps {
  symbol: string;
  side: 'buy' | 'sell';
  quantity: number;
  /** Entry used for the arithmetic: the live ask/bid for market orders, the typed price otherwise. */
  entryPrice: number;
  /** Stop price, when the trader set one. Absent means the gate treats the full notional as risk. */
  stopLoss?: number;
  /** Margin divisor at this venue, when known. */
  leverage?: number;
}

export const PreTradeRisk: React.FC<PreTradeRiskProps> = ({
  symbol, side, quantity, entryPrice, stopLoss, leverage = 100,
}) => {
  const { data, isError } = useQuery<RiskLimits>({
    queryKey: ['risk-limits'],
    queryFn: async () => (await api.get('/trading/risk-limits')).data,
    // A limit is configuration: it changes when an operator changes it, not per tick.
    staleTime: 60_000,
    retry: 1,
  });

  const limits = data?.limits ?? [];
  const byKey = (k: string) => limits.find((l) => l.key === k) ?? null;

  /**
   * A price of 0 is a MISSING price, not a free order.
   *
   * The ticket passes `entryPrice = 0` while it has no tick for the symbol. The panel used
   * to accept that as a finite number and print `Notional $0.00 · Of equity 0.00% · Risk
   * (no stop set) $0.00` — an order that costs nothing, on a feed that has not quoted the
   * symbol yet. Captured live on 2026-10-15 with XAU/USD selected and no tick: the panel
   * said "$0.00" one line above its own warning that the full notional is what the gate
   * will check. Unmeasured is absent, never zero — so every figure below is `null` until a
   * usable price exists, and the panel says which price is missing.
   */
  const priced = Number.isFinite(entryPrice) && entryPrice > 0;
  const notional = priced && Number.isFinite(quantity) ? Math.abs(quantity * entryPrice) : null;
  const equity = data?.used?.equity ?? null;
  const pctOfEquity = notional !== null && equity ? (notional / equity) * 100 : null;

  const riskDollars =
    notional === null
      ? null
      : stopLoss && Number.isFinite(stopLoss) && entryPrice > 0
        ? Math.abs(entryPrice - stopLoss) * Math.abs(quantity)
        : notional;   // the gate's own conservative fallback: no stop ⇒ full notional
  const riskPct = riskDollars !== null && equity ? (riskDollars / equity) * 100 : null;

  const posLimit = byKey('max_position_size_pct');
  const riskLimit = byKey('risk_per_trade_cap');
  const maxPositions = byKey('max_open_positions');
  const dailyLoss = byKey('max_daily_loss_pct');
  const maxDd = byKey('max_drawdown_pct');

  const openPositions = data?.used?.open_positions ?? null;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 30_000);
    return () => clearInterval(t);
  }, []);
  const staleAfterMs = 5 * 60_000;
  const measuredAt = data?.measured_at ? Date.parse(data.measured_at) : NaN;
  const stale = Number.isFinite(measuredAt) && now - measuredAt > staleAfterMs;

  return (
    <section
      data-testid="pre-trade-risk"
      style={{
        background: 'var(--surface)',
        border: '1px solid var(--border)',
        borderRadius: 8,
        marginTop: 10,
        padding: '8px 10px',
      }}
    >
      <header style={{ alignItems: 'center', display: 'flex', gap: 6, marginBottom: 4 }}>
        <ShieldCheck size={13} strokeWidth={2} aria-hidden style={{ color: 'var(--link)' }} />
        <span
          style={{
            color: 'var(--text-dim)',
            fontSize: 'var(--fs-micro)',
            letterSpacing: 'var(--tracking-label)',
            textTransform: 'uppercase',
          }}
        >
          Pre-trade risk — {side.toUpperCase()} {symbol}
        </span>
      </header>

      {/* ── this order ─────────────────────────────────────────────────── */}
      <Row
        label="Notional"
        value={notional === null ? '—' : usd(notional)}
        note={notional === null ? (priced ? 'quantity not set' : `no live ${symbol} price yet`) : undefined}
      />
      <Row
        label="Of equity"
        value={pctOfEquity === null ? '—' : `${pctOfEquity.toFixed(2)}%`}
        note={pctOfEquity === null ? (notional === null ? 'no notional to compare' : 'equity not reported') : undefined}
      />
      <Row
        label={`Margin at 1:${leverage}`}
        value={notional === null ? '—' : usd(notional / leverage)}
        note={notional === null ? undefined : `${leverage}×`}
      />
      <Row
        // `Row` takes `testId`, not `data-testid`: passing the DOM attribute to a component
        // dropped it silently, and the live capture read `risk_at_stop: null` from a panel
        // that was rendering the row (2026-10-15). A test hook that does not exist makes
        // every assertion about this row a test of something else.
        testId="risk-at-stop"
        label={stopLoss ? 'Risk at stop' : 'Risk (no stop set)'}
        value={riskDollars === null ? '—' : usd(riskDollars)}
        note={riskPct === null ? undefined : `${riskPct.toFixed(2)}% of equity`}
      />
      {!stopLoss && riskDollars !== null ? (
        <p
          style={{
            alignItems: 'flex-start',
            color: 'var(--warn)',
            display: 'flex',
            fontSize: 'var(--fs-micro)',
            gap: 4,
            margin: '4px 0 2px',
          }}
        >
          <AlertTriangle size={11} strokeWidth={2} aria-hidden style={{ marginTop: 2 }} />
          <span>
            No stop attached. The pre-trade gate counts the <strong>full notional</strong> as risk
            when a stop is missing, so this is the number that will be checked — not zero.
          </span>
        </p>
      ) : null}

      {/* ── the account's limits ───────────────────────────────────────── */}
      <div style={{ borderTop: '1px solid var(--border)', marginTop: 8, paddingTop: 6 }}>
        <div
          style={{
            color: 'var(--text-dim)',
            fontSize: 'var(--fs-micro)',
            letterSpacing: 'var(--tracking-label)',
            marginBottom: 2,
            textTransform: 'uppercase',
          }}
        >
          Account limits in force
        </div>

        {isError ? (
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', margin: '4px 0' }}>
            The server did not report its limits, so none are shown. The order will still be
            checked — this panel only shows what refused it.
          </p>
        ) : null}

        <Utilisation
          label="This order vs position limit"
          used={pctOfEquity}
          limit={posLimit?.measured ? posLimit.value : null}
          unit="%"
          reading={pctOfEquity === null ? '—' : `${pctOfEquity.toFixed(2)}%`}
          reason={posLimit && !posLimit.measured ? 'the server did not report the per-position limit' : undefined}
        />
        <Utilisation
          label="Risk vs per-trade cap"
          used={riskPct}
          limit={riskLimit?.measured ? riskLimit.value : null}
          unit="%"
          reading={riskPct === null ? '—' : `${riskPct.toFixed(2)}%`}
          reason={riskLimit && !riskLimit.measured ? 'the server did not report the per-trade risk cap' : undefined}
        />
        <Utilisation
          label="Open positions"
          used={openPositions}
          limit={maxPositions?.measured ? maxPositions.value : null}
          unit=""
          reading={openPositions === null ? '—' : `${openPositions} open`}
          reason={maxPositions && !maxPositions.measured ? 'the server did not report the open-position limit' : undefined}
        />

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '2px 14px', marginTop: 6 }}>
          {dailyLoss?.measured ? (
            <Row label="Daily loss limit" value={`${dailyLoss.value}% of balance`} />
          ) : null}
          {maxDd?.measured ? <Row label="Drawdown halt" value={`${maxDd.value}% from peak`} /> : null}
          {data?.used?.gross_notional !== null && data?.used?.gross_notional !== undefined ? (
            <Row label="Book gross" value={usd(data.used.gross_notional)} />
          ) : null}
        </div>

        {data?.used?.halted ? (
          <p style={{ color: 'var(--loss)', fontSize: 'var(--fs-label)', margin: '6px 0 0' }}>
            The risk manager is <strong>halted</strong>
            {data.used.halt_reason ? `: ${data.used.halt_reason}` : ''} — new entries will be refused.
          </p>
        ) : null}
        {data?.used?.streak_halted ? (
          <p style={{ color: 'var(--warn)', fontSize: 'var(--fs-label)', margin: '6px 0 0' }}>
            Loss-streak circuit breaker is active — new entries will be refused.
          </p>
        ) : null}
      </div>

      {/*
        Every field of the payload is optional from this component's point of view: the panel is
        mounted inside the order ticket, and a crash here takes the ticket down with it. The
        full frontend suite caught exactly that — `f1_runtime_failure_matrix.test.tsx` stubs a
        backend that answers with a partial body, and `data.account.source` threw
        `TypeError: Cannot read properties of undefined (reading 'source')` inside the render,
        which React surfaces as an uncaught exception rather than as a failed assertion about
        this panel. So the footnote states what it knows and says when the server did not say
        where the limits came from.
      */}
      <p style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-micro)', margin: '6px 0 0' }}>
        {data
          ? `Limits read from the server's own risk config (${
              data.account?.source ?? 'the server did not name the source'
            })${stale ? ' — this reading is over five minutes old' : ''}.`
          : 'Reading the limits the server enforces…'}
      </p>
    </section>
  );
};

export default PreTradeRisk;

/**
 * lib/aiIntelligenceLive.ts - the figures the AI command centre may show, and
 * where each one comes from.
 *
 * The page used to print "GC JUN26 2,381.40", "DRIFT 0.18σ", "1.84 R" and "8.6%"
 * as literals in JSX, beside LIVE / READY badges. Nothing read a source for any
 * of them. Every function here takes what a backend route returned and answers
 * with a value or an explicit unavailable state - never a placeholder number.
 *
 * Pure on purpose: no React, no fetching, so each rule is testable on its own.
 */

export type LiveTone = 'green' | 'amber' | 'red' | 'blue' | 'muted';

export interface LiveValue {
  /** Text to render. Unavailable states say so in words. */
  text: string;
  tone: LiveTone;
  /** True only when `text` is a measurement from a backend payload. */
  measured: boolean;
  /** Why it is unavailable, or what produced it. */
  detail: string;
}

export const UNAVAILABLE = 'Unavailable';

const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v);

const unavailable = (detail: string, tone: LiveTone = 'muted'): LiveValue => ({
  text: UNAVAILABLE, tone, measured: false, detail,
});

// ── Quotes (GET /api/trading/prices) ─────────────────────────────────────────

export interface Quote {
  bid: number;
  ask: number;
  last: number | null;
  source: string;
  marketLive: boolean;
  paperOnly: boolean;
  stale: boolean;
  ageS: number | null;
}

/** Accepts the payload as returned (`Record<symbol, quote>`); null if absent or malformed. */
export function readQuote(prices: unknown, symbol: string): Quote | null {
  if (!prices || typeof prices !== 'object') return null;
  const map = prices as Record<string, unknown>;
  const raw = map[symbol] ?? map[symbol.replace('_', '')] ?? (symbol.length === 6 ? map[`${symbol.slice(0, 3)}_${symbol.slice(3)}`] : undefined);
  if (!raw || typeof raw !== 'object') return null;
  const q = raw as Record<string, unknown>;
  if (!finite(q.bid) || !finite(q.ask) || q.bid <= 0 || q.ask <= 0) return null;
  return {
    bid: q.bid,
    ask: q.ask,
    last: finite(q.last) && q.last > 0 ? q.last : null,
    source: typeof q.source === 'string' && q.source ? q.source : 'unknown',
    marketLive: q.market_live === true,
    paperOnly: q.paper_only === true,
    stale: q.stale !== false,
    ageS: finite(q.age_s) && q.age_s >= 0 ? q.age_s : null,
  };
}

export const formatPrice = (n: number): string =>
  n.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function formatAge(ageS: number | null): string {
  if (ageS === null) return 'age unknown';
  if (ageS < 120) return `${ageS.toFixed(1)}s old`;
  return `${Math.round(ageS / 60)}m old`;
}

/** The headline price for a quote: last when present, else the bid/ask mid. */
export function quotePrice(q: Quote): number {
  return q.last ?? (q.bid + q.ask) / 2;
}

/** Spot quote cell: price + how trustworthy it is. */
export function spotQuoteValue(q: Quote | null): LiveValue {
  if (!q) return unavailable('No quote for this instrument from the price source.', 'amber');
  const live = q.marketLive && !q.stale && !q.paperOnly;
  const label = q.paperOnly ? 'paper reference' : q.stale ? 'stale' : q.marketLive ? 'live' : 'not live';
  return {
    text: formatPrice(quotePrice(q)),
    tone: live ? 'green' : 'amber',
    measured: true,
    detail: `${q.source} · ${label} · ${formatAge(q.ageS)}`,
  };
}

/** The "Market data" required-control row. */
export function marketDataControl(q: Quote | null, sourceStatus: 'loading' | 'ready' | 'degraded'): LiveValue {
  if (sourceStatus === 'loading') return { text: 'Loading', tone: 'blue', measured: false, detail: 'Waiting for the price source.' };
  if (sourceStatus === 'degraded') return unavailable('The price source did not answer.', 'amber');
  if (!q) return unavailable('The price source returned no quote for this instrument.', 'amber');
  const fresh = q.marketLive && !q.stale && !q.paperOnly;
  return {
    text: `${fresh ? 'fresh' : q.paperOnly ? 'paper reference' : 'stale'} · ${formatAge(q.ageS)}`,
    tone: fresh ? 'green' : 'amber',
    measured: true,
    detail: q.source,
  };
}

// ── Model health (GET /api/ml/health) ────────────────────────────────────────

export interface MlHealthLike {
  status?: string;
  model_loaded?: boolean;
  calibrator_available?: boolean;
  oos_accuracy?: number | null;
}

export function modelEvidenceControl(h: MlHealthLike | undefined | null, sourceStatus: 'loading' | 'ready' | 'degraded'): LiveValue {
  if (sourceStatus === 'loading') return { text: 'Loading', tone: 'blue', measured: false, detail: 'Waiting for ML health.' };
  if (sourceStatus === 'degraded' || !h) return unavailable('ML health did not answer.', 'amber');
  const status = h.status ?? 'unknown';
  return {
    text: `${status}${h.model_loaded === false ? ' · no model loaded' : ''}`,
    tone: status === 'ok' && h.model_loaded !== false ? 'green' : status === 'degraded' ? 'amber' : 'red',
    measured: true,
    detail: 'GET /api/ml/health',
  };
}

export function calibrationValue(h: MlHealthLike | undefined | null): LiveValue {
  if (!h || typeof h.calibrator_available !== 'boolean') return unavailable('ML health reports no calibrator state.');
  return {
    text: h.calibrator_available ? 'Calibrator on' : 'Calibrator off',
    tone: h.calibrator_available ? 'green' : 'amber',
    measured: true,
    detail: 'GET /api/ml/health',
  };
}

// ── Risk (GET /api/trading/risk) ─────────────────────────────────────────────

export interface RiskLike {
  available?: boolean;
  reason?: string;
  kill_switch?: boolean;
}

export function riskPolicyControl(r: RiskLike | undefined | null, sourceStatus: 'loading' | 'ready' | 'degraded'): LiveValue {
  if (sourceStatus === 'loading') return { text: 'Loading', tone: 'blue', measured: false, detail: 'Waiting for the risk snapshot.' };
  if (sourceStatus === 'degraded' || !r) return unavailable('The risk snapshot did not answer.', 'amber');
  // `available:false` means the zero fields are NOT readings (api/trading.py get_risk_alias).
  if (r.available === false) return unavailable(r.reason ?? 'The risk snapshot reports no measurement.', 'amber');
  return {
    text: r.kill_switch ? 'kill switch ENGAGED' : 'kill switch clear',
    tone: r.kill_switch ? 'red' : 'green',
    measured: true,
    detail: 'GET /api/trading/risk',
  };
}

// ── Drift (GET /api/ml/drift/status) ─────────────────────────────────────────

export interface DriftStatusLike {
  available?: boolean;
  drift_detected?: boolean;
  drift_z_max?: number;
  drift_z_threshold?: number;
}

/**
 * The server initialises `drift_z_max` to 0.0 and reports it before the drift
 * window has filled, so an exact zero cannot be told from "never computed".
 * It is treated as no reading rather than shown as "0.00σ".
 */
export function driftValue(d: DriftStatusLike | undefined | null): LiveValue {
  if (!d || d.available !== true) return unavailable('The inference engine is not reporting drift.');
  if (!finite(d.drift_z_max) || d.drift_z_max <= 0) return unavailable('No drift reading yet (window not filled).');
  const threshold = finite(d.drift_z_threshold) ? d.drift_z_threshold : null;
  const breached = d.drift_detected === true || (threshold !== null && d.drift_z_max >= threshold);
  return {
    text: `${d.drift_z_max.toFixed(2)}σ`,
    tone: breached ? 'red' : 'green',
    measured: true,
    detail: threshold === null ? 'GET /api/ml/drift/status' : `threshold ${threshold.toFixed(1)}σ`,
  };
}

// ── Walk-forward scorecard (GET /api/backtesting/walk-forward) ────────────────

export interface ScoreRow { name: string; value: LiveValue }

interface WfFold { error?: string; test_max_dd?: number }
interface WfResult {
  status?: string;
  created_at?: string;
  folds?: WfFold[];
  summary?: { avg_test_sharpe?: number; avg_test_return_pct?: number; folds_completed?: number; folds_failed?: number };
}

export function latestWalkForward(payload: unknown): WfResult | null {
  const results = (payload as { results?: unknown } | null | undefined)?.results;
  if (!Array.isArray(results)) return null;
  const done = (results as WfResult[]).filter((r) => r && r.status === 'completed' && r.summary);
  return done.length ? done[0]! : null;
}

const signed = (n: number, digits: number, unit: string) => `${n > 0 ? '+' : ''}${n.toFixed(digits)}${unit}`;

export function walkForwardScorecard(payload: unknown): ScoreRow[] {
  const wf = latestWalkForward(payload);
  const none = (reason: string): LiveValue => unavailable(reason);
  const why = 'No completed walk-forward run for this operator.';
  if (!wf || !wf.summary) {
    return [
      { name: 'Walk-forward OOS Sharpe', value: none(why) },
      { name: 'Walk-forward OOS return', value: none(why) },
      { name: 'Worst fold max drawdown', value: none(why) },
      { name: 'Folds completed', value: none(why) },
    ];
  }
  const s = wf.summary;
  const dds = (wf.folds ?? []).filter((f) => !f.error && finite(f.test_max_dd)).map((f) => f.test_max_dd as number);
  // The route stores drawdown as a magnitude; take the largest absolute value.
  const worstDd = dds.length ? Math.max(...dds.map((d) => Math.abs(d))) : null;
  const detail = `walk-forward run ${wf.created_at ?? ''}`.trim();
  return [
    { name: 'Walk-forward OOS Sharpe', value: finite(s.avg_test_sharpe)
      ? { text: s.avg_test_sharpe.toFixed(2), tone: s.avg_test_sharpe > 0 ? 'green' : 'red', measured: true, detail } : none('Run carries no Sharpe.') },
    { name: 'Walk-forward OOS return', value: finite(s.avg_test_return_pct)
      ? { text: signed(s.avg_test_return_pct, 2, '%'), tone: s.avg_test_return_pct > 0 ? 'green' : 'red', measured: true, detail } : none('Run carries no return.') },
    { name: 'Worst fold max drawdown', value: worstDd !== null
      ? { text: `${worstDd.toFixed(1)}%`, tone: 'amber', measured: true, detail } : none('No fold carries a drawdown.') },
    { name: 'Folds completed', value: finite(s.folds_completed)
      ? { text: `${s.folds_completed}${finite(s.folds_failed) && s.folds_failed > 0 ? ` (${s.folds_failed} failed)` : ''}`,
          tone: finite(s.folds_failed) && s.folds_failed > 0 ? 'amber' : 'green', measured: true, detail } : none('Run carries no fold count.') },
  ];
}

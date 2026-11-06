/**
 * SignalIntelligenceCard — renders a single engine signal with the full
 * intelligence context the API already provides but the UI used to drop:
 * calibrated confidence, categorical strength, model consensus (how many
 * strategies agreed), risk/reward, market regime/session, and the raw
 * pre-calibration probability + model version from `metadata`.
 *
 * Pure presentational component (read-only). Source: GET /api/signals/*.
 */

import React from 'react';
import { Link } from 'react-router-dom';
import type { EngineSignal, SignalStrength } from '../../types';
import { Clock, Settings, TrendingUp } from 'lucide-react';

// ── Strength styling ──────────────────────────────────────────────────────────
const STRENGTH_META: Record<SignalStrength, { label: string; color: string }> = {
  very_strong: { label: 'Very Strong', color: 'var(--gain)' },
  strong:      { label: 'Strong',      color: 'var(--gain)' },
  moderate:    { label: 'Moderate',    color: 'var(--warn)' },
  weak:        { label: 'Weak',        color: 'var(--warn)' },
  very_weak:   { label: 'Very Weak',   color: 'var(--loss)' },
};

const dirMeta = (d: EngineSignal['direction']) =>
  d === 'buy'  ? { label: 'BUY',  color: 'var(--gain)', arrow: '▲' } :
  d === 'sell' ? { label: 'SELL', color: 'var(--loss)', arrow: '▼' } :
                 { label: 'HOLD', color: 'var(--text-muted)', arrow: '■' };

const num = (v: unknown, dp = 2): string =>
  typeof v === 'number' && Number.isFinite(v) ? v.toFixed(dp) : '—';

// ── Confidence meter ──────────────────────────────────────────────────────────
const ConfidenceMeter: React.FC<{ value: number; raw?: number }> = ({ value, raw }) => {
  const calibrated = Math.max(0, Math.min(1, value));
  const color = calibrated >= 0.7 ? 'var(--gain)' : calibrated >= 0.55 ? 'var(--warn)' : 'var(--loss)';
  return (
    <div style={{ minWidth: 0, flex: 1 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-3)' }}>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>
          Confidence
        </span>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color }}>
          {(calibrated * 100).toFixed(0)}%
          {raw != null && Number.isFinite(raw) && (
            <span style={{ color: 'var(--text-faint)', fontWeight: 500 }}> · raw {(raw * 100).toFixed(0)}%</span>
          )}
        </span>
      </div>
      <div style={{ height: 6, borderRadius: 3, background: 'var(--raised)', overflow: 'hidden', position: 'relative' }}>
        <div style={{ width: `${calibrated * 100}%`, height: '100%', background: color, transition: 'width 0.3s' }} />
        {/* raw probability tick for calibration comparison */}
        {raw != null && Number.isFinite(raw) && (
          <div style={{
            position: 'absolute', top: -1, bottom: -1,
            left: `${Math.max(0, Math.min(1, raw)) * 100}%`,
            width: 2, background: '#cbd5e1', opacity: 0.6,
          }} />
        )}
      </div>
    </div>
  );
};

const Chip: React.FC<{ children: React.ReactNode; title?: string; color?: string }> = ({ children, title, color }) => (
  <span title={title} style={{
    fontSize: 'var(--fs-micro)', fontWeight: 600, padding: '2px 7px', borderRadius: 5,
    background: 'rgb(var(--slate-400-rgb) / 0.08)', border: '1px solid var(--border)',
    color: color ?? 'var(--text-dim)', whiteSpace: 'nowrap',
  }}>
    {children}
  </span>
);

export const SignalIntelligenceCard: React.FC<{ signal: EngineSignal }> = ({ signal }) => {
  const dir = dirMeta(signal.direction);
  const strength = STRENGTH_META[signal.strength] ?? STRENGTH_META.moderate;
  const meta = signal.metadata ?? {};
  const rawProb = typeof meta.probability === 'number' ? meta.probability : undefined;
  const modelVersion = typeof meta.model_version === 'string' ? meta.model_version : undefined;
  const consensus = signal.total_strategies > 0
    ? signal.strategies_agreeing.length / signal.total_strategies
    : 0;
  const stale = signal.is_valid === false;

  return (
    <div className="hover-lift" style={{
      background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12,
      padding: 'var(--space-14)', opacity: stale ? 0.6 : 1,
    }}>
      {/* Header: symbol + direction + strength */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', marginBottom: 'var(--space-12)' }}>
        <span style={{ fontSize: 'var(--fs-value)', fontWeight: 800, color: 'var(--text-strong)' }}>{signal.symbol}</span>
        <span style={{
          fontSize: 'var(--fs-label)', fontWeight: 800, padding: '2px 8px', borderRadius: 5,
          color: dir.color, background: `${dir.color}1a`, border: `1px solid ${dir.color}40`,
        }}>
          {dir.arrow} {dir.label}
        </span>
        <span title="Categorical signal strength tier" style={{
          fontSize: 'var(--fs-micro)', fontWeight: 700, padding: '2px 7px', borderRadius: 5,
          color: strength.color, background: `${strength.color}14`, border: `1px solid ${strength.color}33`,
          textTransform: 'uppercase', letterSpacing: '0.04em',
        }}>
          {strength.label}
        </span>
        {stale && <Chip color="var(--loss)" title="Signal past its expiry">expired</Chip>}
        <span style={{ marginLeft: 'auto', fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
          {signal.timeframe} · {new Date(signal.timestamp).toLocaleTimeString()}
        </span>
      </div>

      {/* Confidence meter (calibrated vs raw) */}
      <div style={{ marginBottom: 'var(--space-12)' }}>
        <ConfidenceMeter value={signal.confidence} raw={rawProb} />
      </div>

      {/* Levels */}
      <div style={{ display: 'flex', gap: 'var(--space-12)', marginBottom: 'var(--space-12)' }}>
        {([
          ['Entry', signal.entry_price, '#cbd5e1'],
          ['Stop',  signal.stop_loss,   'var(--loss)'],
          ['Target',signal.take_profit, 'var(--gain)'],
        ] as const).map(([label, val, color]) => (
          <div key={label} style={{ flex: 1 }}>
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>{label}</div>
            <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color }}>{num(val)}</div>
          </div>
        ))}
        <div style={{ flex: 1 }}>
          <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>R:R</div>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: signal.risk_reward_ratio >= 1.5 ? 'var(--gain)' : 'var(--warn)' }}>
            {num(signal.risk_reward_ratio, 2)}
          </div>
        </div>
      </div>

      {/* Model consensus bar */}
      <div style={{ marginBottom: 'var(--space-10)' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-3)' }}>
          <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', fontWeight: 700 }}>
            Model consensus
          </span>
          <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--focus)' }}>
            {signal.strategies_agreeing.length}/{signal.total_strategies} agree
          </span>
        </div>
        <div style={{ height: 5, borderRadius: 3, background: 'var(--raised)', overflow: 'hidden' }}>
          <div style={{ width: `${consensus * 100}%`, height: '100%', background: 'var(--link)' }} />
        </div>
        {signal.strategies_agreeing.length > 0 && (
          <div style={{ display: 'flex', gap: 'var(--space-5)', flexWrap: 'wrap', marginTop: 'var(--space-6)' }}>
            {signal.strategies_agreeing.map((s) => <Chip key={s}>{s}</Chip>)}
          </div>
        )}
      </div>

      {/* Act on it — a signal you cannot act on or audit is decoration */}
      <div style={{ display: 'flex', gap: 'var(--space-14)', alignItems: 'center', marginTop: 'var(--space-10)', paddingTop: 'var(--space-10)', borderTop: '1px solid var(--border)' }}>
        <Link
          to={`/trade?symbol=${encodeURIComponent(String(signal.symbol).replace('_', '/'))}${signal.direction === 'sell' ? '&side=sell' : signal.direction === 'buy' ? '&side=buy' : ''}`}
          style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--link)', textDecoration: 'none' }}
        >
          Act on it in the trade ticket →
        </Link>
        <Link
          to="/journal"
          style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textDecoration: 'none' }}
        >
          Your outcomes on signals like this →
        </Link>
      </div>

      {/* Context chips */}
      <div style={{ display: 'flex', gap: 'var(--space-5)', flexWrap: 'wrap' }}>
        {signal.regime  && <Chip title="Market regime at signal time"><TrendingUp size="1em" aria-hidden /> {signal.regime}</Chip>}
        {signal.session && <Chip title="Trading session"><Clock size="1em" aria-hidden /> {signal.session}</Chip>}
        {modelVersion   && <Chip title="Model version that produced this signal" color='var(--focus)'><Settings size="1em" aria-hidden /> {modelVersion}</Chip>}
      </div>
    </div>
  );
};

export default SignalIntelligenceCard;

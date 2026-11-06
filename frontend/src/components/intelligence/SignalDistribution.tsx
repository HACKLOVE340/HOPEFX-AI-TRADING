/**
 * SignalDistribution — edge-analytics breakdown of generated signals from
 * GET /api/signals/analytics: by strength tier, by direction, by hour of day,
 * and the most active symbols. Read-only; helps a trader see *where* and *when*
 * the engine finds its edge.
 */

import React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import type { SignalAnalyticsReport } from '../../types';

const Panel: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <div style={{
    background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 12,
    padding: 'var(--space-14)', flex: 1, minWidth: 240,
  }}>
    <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-dim)', marginBottom: 'var(--space-10)' }}>{title}</div>
    {children}
  </div>
);

// Horizontal labelled bar.
const Bar: React.FC<{ label: string; value: number; max: number; color: string }> = ({ label, value, max, color }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-6)' }}>
    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', width: 78, flexShrink: 0, textTransform: 'capitalize' }}>{label}</span>
    <div style={{ flex: 1, height: 8, background: 'var(--raised)', borderRadius: 4, overflow: 'hidden' }}>
      <div style={{ width: max > 0 ? `${(value / max) * 100}%` : '0%', height: '100%', background: color }} />
    </div>
    <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-dim)', width: 32, textAlign: 'right' }}>{value}</span>
  </div>
);

const STRENGTH_ORDER = ['very_strong', 'strong', 'moderate', 'weak', 'very_weak'] as const;
// Keyed by the actual unions rather than `string`, so indexing with a member of
// STRENGTH_ORDER / the direction tuple is definite. Under
// noUncheckedIndexedAccess (audit #38) a `Record<string, T>` lookup is
// `T | undefined` even when the key is provably one of the declared ones.
type StrengthTier = (typeof STRENGTH_ORDER)[number];
type Direction    = 'buy' | 'sell' | 'hold';

const STRENGTH_COLOR: Record<StrengthTier, string> = {
  very_strong: 'var(--gain)', strong: 'var(--gain)', moderate: 'var(--warn)', weak: 'var(--degraded)', very_weak: 'var(--loss)',
};
const DIR_COLOR: Record<Direction, string> = { buy: 'var(--gain)', sell: 'var(--loss)', hold: 'var(--text-dim)' };

export const SignalDistribution: React.FC<{ analytics: SignalAnalyticsReport }> = ({ analytics }) => {
  const navigate = useNavigate();
  const strengthMax = Math.max(1, ...Object.values(analytics.signals_by_strength ?? {}));
  const dirMax      = Math.max(1, ...Object.values(analytics.signals_by_direction ?? {}));

  // Hourly distribution (0–23).
  const hours = Array.from({ length: 24 }, (_, h) => analytics.hourly_distribution?.[String(h)] ?? 0);
  const hourMax = Math.max(1, ...hours);

  // Top symbols by signal count.
  const topSymbols = Object.entries(analytics.signals_by_symbol ?? {})
    .sort((a, b) => b[1] - a[1])
    .slice(0, 6);
  const symMax = Math.max(1, ...topSymbols.map(([, v]) => v));

  return (
    <div style={{ display: 'flex', gap: 'var(--space-12)', flexWrap: 'wrap' }}>
      <Panel title="By strength tier">
        {STRENGTH_ORDER.map((tier) => (
          <Bar
            key={tier}
            label={tier.replace('_', ' ')}
            value={analytics.signals_by_strength?.[tier] ?? 0}
            max={strengthMax}
            color={STRENGTH_COLOR[tier]}
          />
        ))}
      </Panel>

      <Panel title="By direction">
        {(['buy', 'sell', 'hold'] as const).map((d) => (
          <Bar
            key={d}
            label={d}
            value={analytics.signals_by_direction?.[d] ?? 0}
            max={dirMax}
            color={DIR_COLOR[d]}
          />
        ))}
        {topSymbols.length > 0 && (
          <>
            <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', margin: '12px 0 8px' }}>Top symbols</div>
            {topSymbols.map(([sym, count]) => (
              <button
                key={sym}
                type="button"
                onClick={() => navigate(`/trade?symbol=${encodeURIComponent(sym.replace('_', '/'))}`)}
                title={`Open ${sym} in the trade ticket`}
                style={{ display: 'block', width: '100%', background: 'transparent', border: 'none', padding: 0, cursor: 'pointer' }}
              >
                <Bar label={sym} value={count} max={symMax} color='var(--link)' />
              </button>
            ))}
            <Link to="/performance" style={{ display: 'inline-block', marginTop: 'var(--space-8)', fontSize: 'var(--fs-label)', color: 'var(--link)', textDecoration: 'none' }}>
              How these signals performed →
            </Link>
          </>
        )}
      </Panel>

      <Panel title="By hour (UTC)">
        <div style={{ display: 'flex', alignItems: 'flex-end', gap: 'var(--space-2)', height: 110 }}>
          {hours.map((v, h) => (
            <div
              key={h}
              title={`${String(h).padStart(2, '0')}:00 — ${v} signal${v !== 1 ? 's' : ''}`}
              style={{
                flex: 1,
                height: `${Math.max(2, (v / hourMax) * 100)}%`,
                background: v === hourMax && v > 0 ? 'var(--link)' : 'var(--accent-soft)',
                borderRadius: '2px 2px 0 0',
                minWidth: 3,
              }}
            />
          ))}
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 'var(--space-4)', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
          <span>00</span><span>06</span><span>12</span><span>18</span><span>23</span>
        </div>
      </Panel>
    </div>
  );
};

export default SignalDistribution;

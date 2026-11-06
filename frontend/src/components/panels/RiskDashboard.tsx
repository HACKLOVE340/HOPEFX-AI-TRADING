/**
 * components/panels/RiskDashboard.tsx
 * Risk metrics panel: CVaR, position sizing, kill switch, data quality score.
 * Wired to Zustand account + orchestratorHealth slices.
 */

import React from 'react';
import { useNavigate } from 'react-router-dom';
import { useStore, selectKillSwitch } from '../../store';
import { Panel } from '../ui/Panel';
import { MetricTile } from '../ui/MetricTile';
import { StatusDot } from '../ui/StatusDot';
import { ConfidenceBar } from '../ui/ConfidenceBar';
import { fmtPrice, fmtPct, fmtPctRaw, fmtRatio, cn, fmtMarginLevel, marginLevelIsSafe } from '../../lib/utils';

// ── Kill switch indicator ─────────────────────────────────────────────────────

function KillSwitchBadge({ active }: { active: boolean }) {
  return (
    <div
      className={cn(
        'flex items-center gap-2 px-3 py-1.5 rounded border text-xs font-semibold uppercase tracking-wider',
        active
          ? 'bg-[var(--raised)] border-[var(--bear)]/30 text-[var(--bear)] animate-pulse'
          : 'bg-[var(--raised)] border-[var(--bull)]/20 text-[var(--bull)]',
      )}
    >
      <span className={cn('w-1.5 h-1.5 rounded-full', active ? 'bg-[var(--bear)]' : 'bg-[var(--bull)]')} />
      {active ? 'KILL SWITCH ACTIVE' : 'TRADING ENABLED'}
    </div>
  );
}

// ── Source health row ─────────────────────────────────────────────────────────

function SourceHealthRow({ name, health }: { name: string; health: Record<string, unknown> }) {
  const isAlive = health.is_alive as boolean;
  const latency = health.latency_ms as number | undefined;
  const conf    = health.confidence as number | undefined;

  return (
    <div className="flex items-center justify-between py-1.5 border-b border-[var(--border)] last:border-0">
      <div className="flex items-center gap-2">
        <StatusDot status={isAlive ? 'ok' : 'offline'} />
        <span className="text-[11px] text-[var(--text)] font-mono">{name}</span>
      </div>
      <div className="flex items-center gap-4">
        {latency != null && (
          <span className="text-[10px] font-mono text-[var(--text-muted)]">
            {latency.toFixed(0)}ms
          </span>
        )}
        {conf != null && (
          <span
            className="text-[10px] font-mono tabular-nums"
            style={{ color: conf > 0.8 ? 'var(--bull)' : conf > 0.5 ? 'var(--warn)' : 'var(--loss)' }}
          >
            {(conf * 100).toFixed(0)}%
          </span>
        )}
      </div>
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

export function RiskDashboard() {
  const navigate = useNavigate();
  const account  = useStore((s) => s.account);
  const health   = useStore((s) => s.orchestratorHealth);
  const quality  = useStore((s) => s.qualityReport);

  // Shared selector — see S10-02.
  const killSwitch    = useStore(selectKillSwitch);
  const qualityScore  = health?.quality_score ?? null;
  const sourceHealth  = quality?.source_health as Record<string, Record<string, unknown>> | undefined;

  const marginLevel = account?.margin_level ?? 0;
  const marginColor =
    marginLevelIsSafe(marginLevel) ? 'var(--bull)' :
    marginLevel > 100 ? 'var(--warn)' : 'var(--loss)';

  return (
    <Panel
      title="Risk Dashboard"
      noPad
      bodyClass="p-0"
      headerRight={
        <button
          onClick={() => navigate('/risk-calculator')}
          className="text-[10px] font-bold px-2 py-0.5 rounded"
          style={{ background: 'color-mix(in srgb, var(--warn) 10%, var(--surface))', border: '1px solid rgb(var(--warn-rgb) / 0.3)', color: 'var(--warn)', cursor: 'pointer' }}
        >
          <Shield size={10} aria-hidden style={{ verticalAlign: '-1px' }} /> Calculator
        </button>
      }
    >
      <div className="flex flex-col h-full overflow-y-auto scrollbar-terminal">

        {/* Kill switch */}
        <div className="px-4 py-3 border-b border-[var(--border)]">
          <KillSwitchBadge active={killSwitch} />
        </div>

        {/* Account risk metrics */}
        <div className="grid grid-cols-2 gap-px bg-[var(--border)] border-b border-[var(--border)]">
          {[
            {
              label: 'Balance',
              value: `$${fmtPrice(account?.balance)}`,
              color: 'var(--text)',
            },
            {
              label: 'Equity',
              value: `$${fmtPrice(account?.equity)}`,
              color: 'var(--q-mine)',
            },
            {
              label: 'Daily P&L',
              value: account ? fmtPctRaw(account.daily_pnl_pct) : '—',
              color: account?.daily_pnl == null ? 'var(--text-faint)' : account.daily_pnl >= 0 ? 'var(--bull)' : 'var(--bear)',
            },
            {
              label: 'Total P&L',
              value: account ? fmtPrice(account.total_pnl) : '—',
              color: account?.total_pnl == null ? 'var(--text-faint)' : account.total_pnl >= 0 ? 'var(--bull)' : 'var(--bear)',
            },
          ].map(({ label, value, color }) => (
            <div key={label} className="bg-[var(--surface)] px-2 py-3 min-w-0">
              <MetricTile label={label} value={value} valueColor={color} compact />
            </div>
          ))}
        </div>

        {/* Margin level */}
        <div className="px-4 py-3 border-b border-[var(--border)]">
          <div className="flex items-center justify-between mb-2">
            <span className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider">Margin Level</span>
            <span className="font-mono tabular-nums text-xs font-semibold" style={{ color: marginColor }}>
              {account ? fmtMarginLevel(marginLevel, account.margin_used) : '—'}
            </span>
          </div>
          <div className="h-1.5 bg-[var(--border)] rounded-full overflow-hidden">
            <div
              className="h-full rounded-full transition-all duration-500"
              style={{
                width:           `${Math.min(marginLevel / 5, 100)}%`,
                backgroundColor: marginColor,
              }}
            />
          </div>
          <div className="flex justify-between mt-1">
            <span className="text-[9px] text-[var(--text-faint)]">0%</span>
            <span className="text-[9px] text-[var(--text-faint)]">500%</span>
          </div>
        </div>

        {/* Risk ratios */}
        <div className="px-4 py-3 border-b border-[var(--border)] grid grid-cols-2 gap-3">
          <MetricTile
            label="CVaR 95%"
            to="/risk-calculator"
            toHint="the Risk Calculator"
            value={account?.cvar_95 != null ? `${(account.cvar_95 * 100).toFixed(1)}%` : '—'}
            valueColor='var(--loss)'
            compact
          />
          <MetricTile
            label="Max Drawdown"
            to="/performance"
            toHint="the drawdown curve"
            value={fmtPct(account?.max_drawdown, 1)}
            valueColor='var(--loss)'
            compact
          />
          <MetricTile
            label="Win Rate"
            to="/journal"
            toHint="the trades behind it"
            value={fmtPctRaw(account?.win_rate, 1)}
            valueColor="var(--bull)"
            compact
          />
          <MetricTile
            label="Sharpe"
            to="/performance"
            toHint="risk-adjusted performance"
            value={account ? fmtRatio(account.sharpe_ratio) : '—'}
            valueColor="var(--q-mine)"
            compact
          />
        </div>

        {/* Data quality score */}
        {qualityScore != null && (
          <div className="px-4 py-3 border-b border-[var(--border)]">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider">Data Quality Score</span>
              <span
                className="font-mono tabular-nums text-xs font-semibold"
                style={{ color: qualityScore > 0.8 ? 'var(--bull)' : qualityScore > 0.5 ? 'var(--warn)' : 'var(--loss)' }}
              >
                {(qualityScore * 100).toFixed(0)}%
              </span>
            </div>
            <ConfidenceBar value={qualityScore} height="md" />
            {quality && (
              <div className="flex items-center gap-4 mt-2">
                <span className="text-[9px] text-[var(--text-muted)]">
                  {quality.ticks_accepted}/{quality.ticks_received} accepted
                </span>
                <span className="text-[9px] text-[var(--text-muted)]">
                  {quality.active_sources.length} sources
                </span>
                <span className="text-[9px] text-[var(--text-muted)]">
                  Primary: {quality.primary_source}
                </span>
              </div>
            )}
          </div>
        )}

        {/* Feed source health */}
        {sourceHealth && Object.keys(sourceHealth).length > 0 && (
          <div className="px-4 py-3">
            <span className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider block mb-2">
              Feed Sources
            </span>
            {Object.entries(sourceHealth).map(([name, h]) => (
              <SourceHealthRow key={name} name={name} health={h} />
            ))}
          </div>
        )}
      </div>
    </Panel>
  );
}

// ── Guarded export (ErrorBoundary + Suspense) ─────────────────────────────────
import { withPanelGuard } from '../ui/withPanelGuard';
import { Shield } from 'lucide-react';
export const RiskDashboardGuarded = withPanelGuard(RiskDashboard, 'Risk Dashboard', 4);

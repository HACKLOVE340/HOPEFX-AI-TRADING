/**
 * components/panels/MLModelPanel.tsx
 * ML model status panel: accuracy metrics, feature importance bar chart,
 * model list, and health status.
 *
 * Wires to:
 *   GET /api/ml/accuracy   — AccuracyResponse
 *   GET /api/ml/health     — MLHealthResponse
 *   GET /api/ml/models     — ModelInfo[]
 *   GET /api/ml/features   — { features: FeatureEntry[], note? } (admin only)
 */

import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { mlApi, mlExtendedApi } from '../../hooks/useApi';
import { Panel } from '../ui/Panel';
import { PanelSkeleton } from '../ui/Skeleton';
import { withPanelGuard } from '../ui/withPanelGuard';
import { Link } from 'react-router-dom';
import { BarChart3, Bot, ChevronRight, Dna } from 'lucide-react';
import { cn } from '../../lib/utils';

// ── Types (mirror backend Pydantic models) ────────────────────────────────────

interface AccuracyThresholds {
  accuracy_good?: number | null;
  accuracy_warn?: number | null;
  win_rate_good?: number | null;
  sharpe_good?:   number | null;
  sharpe_warn?:   number | null;
  f1_good?:       number | null;
}

// Default thresholds used when the API response does not include them
// (e.g. older backend versions).  These match the backend defaults.
const DEFAULT_THRESHOLDS = {
  accuracy_good: 0.60,
  accuracy_warn: 0.50,
  win_rate_good: 0.55,
  sharpe_good:   1.50,
  sharpe_warn:   0.50,
  f1_good:       0.60,
} satisfies Record<keyof AccuracyThresholds, number>;

interface AccuracyResponse {
  model_id?:      string | null;
  accuracy?:      number | null;
  precision?:     number | null;
  recall?:        number | null;
  f1?:            number | null;
  sharpe?:        number | null;
  win_rate?:      number | null;
  total_signals?: number | null;
  evaluated_at?:  string | null;
  note?:          string | null;
  thresholds?:   AccuracyThresholds;
}

interface ModelInfo {
  model_id?:   string | null;
  name?:       string | null;
  available?:  boolean | null;
  size_kb?:    number | null;
  trained_at?: string | null;
}

interface FeatureEntry {
  name?:       string | null;
  importance?: number | null;
}

/** What the registry says is serving, and whether anything earned it. */
interface MLServing {
  promoted?:      string | null;
  pointer?:       string | null;
  pointer_state?: string | null;
  reason?:        string;
  paper?: { version?: string; label?: string; caveat?: string } | null;
}

interface MLHealthResponse {
  status?:         string | null;
  model_loaded?:   boolean | null;
  serving?:        MLServing | null;
  model_id?:       string | null;
  feature_count?:  number | null;
  oos_accuracy?:   number | null;
  last_trained_at?: string | null;
  predict_count?:  number | null;
}

const finiteNumber = (value: number | null | undefined): number | undefined =>
  typeof value === 'number' && Number.isFinite(value) ? value : undefined;

const formatNumber = (value: number | null | undefined, digits?: number): string => {
  const safe = finiteNumber(value);
  return safe === undefined ? '—' : digits === undefined ? safe.toLocaleString() : safe.toFixed(digits);
};

const formatPercent = (value: number | null | undefined, digits: number): string => {
  const safe = finiteNumber(value);
  return safe === undefined ? '—' : `${(safe * 100).toFixed(digits)}%`;
};

const normalizeFeatureEntries = (value: unknown): FeatureEntry[] => {
  if (!Array.isArray(value)) return [];
  return value.filter((entry): entry is FeatureEntry => Boolean(entry) && typeof entry === 'object');
};

// ── Metric tile ───────────────────────────────────────────────────────────────

// NOTE: this shadows components/ui/MetricTile and keeps its own bordered-card
// look and `color`-as-className API. It gains the same drill-down contract:
// pass `to` and the tile links to the page that explains the number; omit it
// and the tile stays an inert div rather than an empty tab stop. See F187.
function MetricTile({
  label,
  value,
  color,
  sub,
  to,
  toHint,
}: {
  label: string;
  value: string;
  color?: string;
  sub?: string;
  to?: string;
  toHint?: string;
}) {
  const body = (
    <>
      <div className="flex items-center gap-1">
        <span className="text-[10px] text-[var(--text-muted)] uppercase tracking-wider">{label}</span>
        {to && (
          <ChevronRight
            size={11}
            strokeWidth={2.5}
            aria-hidden
            className="ml-auto shrink-0 text-[var(--text-faint)] transition-colors duration-150 group-hover:text-[var(--text)] group-focus-visible:text-[var(--text)]"
          />
        )}
      </div>
      <span className={cn('text-[15px] font-bold tabular-nums', color ?? 'text-[var(--text-strong)]')}>
        {value}
      </span>
      {sub && <span className="text-[10px] text-[var(--text-muted)]">{sub}</span>}
    </>
  );

  const base = 'flex flex-col gap-0.5 px-3 py-2 bg-[var(--surface)] rounded border border-[var(--border)]';

  if (!to) return <div className={base}>{body}</div>;

  return (
    <Link
      to={to}
      aria-label={`${label}: ${value}${toHint ? ` — open ${toHint}` : ''}`}
      title={`${value}${toHint ? ` — open ${toHint}` : ''}`}
      className={cn(
        base,
        'group cursor-pointer min-h-[44px] justify-center',
        'transition-colors duration-150 hover:bg-[var(--surface-hover)] hover:border-[var(--border-strong)]',
        'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-500 focus-visible:ring-offset-1 focus-visible:ring-offset-slate-950',
      )}
    >
      {body}
    </Link>
  );
}

// ── Feature importance bar ────────────────────────────────────────────────────

function FeatureBar({ name, importance, max }: { name?: string | null; importance?: number | null; max: number }) {
  const safeImportance = finiteNumber(importance);
  const safeMax = finiteNumber(max) ?? 0;
  const pct = safeImportance !== undefined && safeMax > 0 ? (safeImportance / safeMax) * 100 : 0;
  const color =
    pct > 66 ? 'var(--gain)' :
    pct > 33 ? 'var(--warn)' : 'var(--focus)';

  return (
    <div className="flex items-center gap-2 group">
      <span
        className="text-[10px] text-[var(--text-dim)] truncate shrink-0"
        style={{ width: 140 }}
        title={name ?? 'Unknown feature'}
      >
        {name ?? 'Unknown feature'}
      </span>
      <div className="flex-1 h-1.5 bg-[var(--border)] rounded-full overflow-hidden">
        <div
          className="h-full rounded-full transition-all duration-500"
          style={{ width: `${pct}%`, background: color }}
        />
      </div>
      <span className="text-[10px] tabular-nums text-[var(--text-muted)] shrink-0 w-10 text-right">
        {formatPercent(importance, 1)}
      </span>
    </div>
  );
}

// ── Health badge ──────────────────────────────────────────────────────────────

function HealthBadge({ status, loaded }: { status?: string | null; loaded?: boolean | null }) {
  const displayStatus = status ?? 'Unavailable';
  const ok = loaded === true && (displayStatus === 'ok' || displayStatus === 'healthy');
  return (
    <span className={cn(
      'inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-semibold',
      ok
        ? 'bg-[var(--raised)] text-[var(--bull)]'
        : 'bg-[var(--raised)] text-[var(--bear)]',
    )}>
      <span className={cn('w-1.5 h-1.5 rounded-full', ok ? 'bg-[var(--bull)]' : 'bg-[var(--bear)]')} />
      {ok ? 'Live' : loaded === true ? displayStatus : 'No model'}
    </span>
  );
}

// ── Tab bar ───────────────────────────────────────────────────────────────────

type Tab = 'metrics' | 'features' | 'models';

function TabBar({
  active, onChange, modelCount, featureCount,
}: {
  active: Tab;
  onChange: (t: Tab) => void;
  modelCount?: number;
  featureCount?: number;
}) {
  const tabs: { id: Tab; icon: React.ReactNode; label: string; badge?: number; color: string }[] = [
    { id: 'metrics',  icon: <BarChart3 size={16} aria-hidden />, label: 'Metrics',  color: 'var(--focus)' },
    { id: 'features', icon: <Dna size={16} aria-hidden />, label: 'Features', badge: featureCount, color: 'var(--ai-model)' },
    { id: 'models',   icon: <Bot size={16} aria-hidden />, label: 'Models',   badge: modelCount,   color: 'var(--gain)' },
  ];
  return (
    <div style={{ display: 'flex', gap: 0, borderBottom: '1px solid var(--border)', marginBottom: 'var(--space-2)' }}>
      {tabs.map(({ id, icon, label, badge, color }) => {
        const isActive = active === id;
        return (
          <button
            key={id}
            onClick={() => onChange(id)}
            title={label}
            style={{
              flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 'var(--space-4)',
              padding: '6px 4px',
              background: isActive ? `${color}12` : 'transparent',
              border: 'none',
              borderBottom: isActive ? `2px solid ${color}` : '2px solid transparent',
              color: isActive ? color : 'var(--text-faint)',
              fontSize: 'var(--fs-micro)', fontWeight: 700, cursor: 'pointer',
              transition: 'all 0.15s ease',
              letterSpacing: 0.5,
            }}
            onMouseEnter={e => { if (!isActive) (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-faint)'; }}
            onMouseLeave={e => { if (!isActive) (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-faint)'; }}
          >
            <span style={{ fontSize: 'var(--fs-label)'}}>{icon}</span>
            <span style={{ textTransform: 'uppercase' }}>{label}</span>
            {badge !== undefined && badge > 0 && (
              <span style={{
                fontSize: 'var(--fs-micro)', fontWeight: 800,
                background: isActive ? `${color}25` : 'var(--border)',
                color: isActive ? color : 'var(--text-muted)',
                padding: '0px 4px', borderRadius: 8, lineHeight: '14px',
                minWidth: 16, textAlign: 'center',
              }}>
                {badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

function MLModelPanelInner() {
  const [tab, setTab] = useState<Tab>('metrics');

  // Accuracy metrics
  const accuracyQ = useQuery<AccuracyResponse>({
    queryKey: ['ml', 'accuracy'],
    queryFn:  async () => { const r = await mlApi.accuracy(); return r.data; },
    refetchInterval: 60_000,
    staleTime:       30_000,
  });

  // ML health
  const healthQ = useQuery<MLHealthResponse>({
    queryKey: ['ml', 'health'],
    queryFn:  async () => { const r = await mlExtendedApi.health(); return r.data; },
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  // Models list
  const modelsQ = useQuery<ModelInfo[]>({
    queryKey: ['ml', 'models'],
    queryFn:  async () => { const r = await mlApi.models(); return r.data; },
    refetchInterval: 120_000,
    staleTime:       60_000,
    enabled: tab === 'models',
  });

  // Feature importances (admin-only — gracefully handles 403)
  const featuresQ = useQuery<{ features: FeatureEntry[]; note?: string | null }>({
    queryKey: ['ml', 'features'],
    queryFn:  async () => {
      const r = await mlApi.features();
      // Backend returns { features: [...], note? } or flat array
      const raw = r.data as unknown;
      if (Array.isArray(raw)) return { features: normalizeFeatureEntries(raw) };
      if (!raw || typeof raw !== 'object') return { features: [] };
      const payload = raw as { features?: unknown; note?: unknown };
      return {
        features: normalizeFeatureEntries(payload.features),
        note: typeof payload.note === 'string' ? payload.note : undefined,
      };
    },
    refetchInterval: 120_000,
    staleTime:       60_000,
    enabled: tab === 'features',
    retry: (count, err: unknown) => {
      // Don't retry 403 (non-admin user)
      const status = (err as { response?: { status?: number } })?.response?.status;
      return status !== 403 && count < 2;
    },
  });

  const acc    = accuracyQ.data;
  const health = healthQ.data;
  // Merge API-supplied thresholds with defaults so the UI colour-coding can be
  // tuned server-side (via env vars on the backend) without a frontend deploy.
  const t = {
    accuracy_good: finiteNumber(acc?.thresholds?.accuracy_good) ?? DEFAULT_THRESHOLDS.accuracy_good,
    accuracy_warn: finiteNumber(acc?.thresholds?.accuracy_warn) ?? DEFAULT_THRESHOLDS.accuracy_warn,
    win_rate_good: finiteNumber(acc?.thresholds?.win_rate_good) ?? DEFAULT_THRESHOLDS.win_rate_good,
    sharpe_good: finiteNumber(acc?.thresholds?.sharpe_good) ?? DEFAULT_THRESHOLDS.sharpe_good,
    sharpe_warn: finiteNumber(acc?.thresholds?.sharpe_warn) ?? DEFAULT_THRESHOLDS.sharpe_warn,
    f1_good: finiteNumber(acc?.thresholds?.f1_good) ?? DEFAULT_THRESHOLDS.f1_good,
  };

  const headerRight = health ? (
    <HealthBadge status={health.status} loaded={health.model_loaded} />
  ) : undefined;

  const modelCount   = modelsQ.data?.length;
  const featureCount = featuresQ.data?.features?.length;
  const accuracy     = finiteNumber(acc?.accuracy);
  const winRate      = finiteNumber(acc?.win_rate);
  const sharpe       = finiteNumber(acc?.sharpe);
  const f1            = finiteNumber(acc?.f1);
  const precision     = finiteNumber(acc?.precision);
  const recall        = finiteNumber(acc?.recall);

  return (
    <Panel title="ML Model" headerRight={headerRight}>
      <div className="flex flex-col gap-3">
        <TabBar
          active={tab}
          onChange={setTab}
          modelCount={modelCount}
          featureCount={featureCount}
        />

        {/* ── Serving identity ─────────────────────────────────────────────
            "Loaded" and "promoted" are different facts. A model can be loaded
            because nothing passed the gate and the registry recorded a paper
            substitute, and that is the case the panel has to show — a green
            badge over an unpromoted model is the claim this platform keeps
            catching itself making. */}
        {health?.serving && (
          <div
            data-testid="ml-serving"
            data-promoted={health.serving.promoted ? 'true' : 'false'}
            className={
              health.serving.promoted
                ? 'text-[11px] text-[var(--bull)] px-1'
                : 'text-[11px] text-warn px-1'
            }
          >
            {health.serving.promoted ? (
              <>Serving {health.serving.promoted} — promoted on evidence.</>
            ) : (
              <>
                No model is promoted
                {health.serving.pointer
                  ? ` — ${health.serving.pointer} is ${health.serving.pointer_state ?? 'not active'}`
                  : ''}
                {health.serving.paper?.version
                  ? `. Paper inference uses ${health.serving.paper.version} under a recorded caveat`
                  : ''}
                .
              </>
            )}
          </div>
        )}

        {/* ── Metrics tab ─────────────────────────────────────────────────── */}
        {tab === 'metrics' && (
          <>
            {accuracyQ.isLoading && <PanelSkeleton rows={4} />}
            {accuracyQ.isError && (
              <div className="text-[11px] text-[var(--bear)] px-1">
                Failed to load accuracy metrics
              </div>
            )}
            {acc && (
              <>
                <div className="grid grid-cols-2 gap-2">
                  <MetricTile
                    label="Accuracy"
                    to="/intelligence"
                    toHint="model intelligence"
                    value={formatPercent(accuracy, 1)}
                    color={accuracy === undefined ? undefined : accuracy >= t.accuracy_good ? 'text-[var(--bull)]' : accuracy >= t.accuracy_warn ? 'text-warn' : 'text-[var(--bear)]'}
                  />
                  <MetricTile
                    label="Win Rate"
                    to="/journal"
                    toHint="the trades behind it"
                    value={formatPercent(winRate, 1)}
                    color={winRate === undefined ? undefined : winRate >= t.win_rate_good ? 'text-[var(--bull)]' : 'text-warn'}
                  />
                  <MetricTile
                    label="Sharpe"
                    to="/performance"
                    toHint="risk-adjusted performance"
                    value={formatNumber(sharpe, 2)}
                    color={sharpe === undefined ? undefined : sharpe >= t.sharpe_good ? 'text-[var(--bull)]' : sharpe >= t.sharpe_warn ? 'text-warn' : 'text-[var(--bear)]'}
                  />
                  <MetricTile
                    label="F1 Score"
                    to="/intelligence"
                    toHint="model intelligence"
                    value={formatNumber(f1, 3)}
                    color={f1 === undefined ? undefined : f1 >= t.f1_good ? 'text-[var(--bull)]' : 'text-warn'}
                  />
                  <MetricTile
                    label="Precision"
                    to="/intelligence"
                    toHint="model intelligence"
                    value={formatPercent(precision, 1)}
                  />
                  <MetricTile
                    label="Recall"
                    to="/intelligence"
                    toHint="model intelligence"
                    value={formatPercent(recall, 1)}
                  />
                </div>

                <div className="flex flex-col gap-1 px-2.5 py-2 bg-[var(--surface)] rounded border border-[var(--border)] text-[10px]">
                  <div className="flex justify-between">
                    <span className="text-[var(--text-muted)]">Model ID</span>
                    <span className="text-[var(--text)] font-mono truncate max-w-[160px]">{acc.model_id ?? '—'}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-muted)]">Total signals</span>
                    <span className="text-[var(--text)] tabular-nums">{formatNumber(acc.total_signals)}</span>
                  </div>
                  <div className="flex justify-between">
                    <span className="text-[var(--text-muted)]">Evaluated</span>
                    <span className="text-[var(--text-dim)]">
                      {acc.evaluated_at ? new Date(acc.evaluated_at).toLocaleDateString() : '—'}
                    </span>
                  </div>
                  {health && (
                    <div className="flex justify-between">
                      <span className="text-[var(--text-muted)]">Predict count</span>
                      <span className="text-[var(--text)] tabular-nums">{formatNumber(health.predict_count)}</span>
                    </div>
                  )}
                </div>

                {acc.note && (
                  <div className="px-2.5 py-2 rounded bg-[var(--raised)] border border-[var(--warn)]/30 text-[10px] text-[var(--warn)]">
                    {acc.note}
                  </div>
                )}
              </>
            )}
          </>
        )}

        {/* ── Features tab ────────────────────────────────────────────────── */}
        {tab === 'features' && (
          <>
            {featuresQ.isLoading && <PanelSkeleton rows={8} />}
            {featuresQ.isError && (
              <div className="text-[11px] text-[var(--bear)] px-1">
                {(featuresQ.error as { response?: { status?: number } })?.response?.status === 403
                  ? 'Feature importances require admin role'
                  : 'Failed to load feature importances'}
              </div>
            )}
            {featuresQ.data && (
              <>
                {featuresQ.data.note && (
                  <div className="px-2.5 py-1.5 rounded bg-[var(--border)] text-[10px] text-[var(--text-muted)]">
                    {featuresQ.data.note}
                  </div>
                )}
                {featuresQ.data.features.length === 0 ? (
                  <div className="text-[11px] text-[var(--text-muted)] text-center py-6">
                    No feature importances available — run training first
                  </div>
                ) : (
                  <div className="flex flex-col gap-1.5 max-h-72 overflow-y-auto pr-1">
                    {(() => {
                      const sorted = [...featuresQ.data!.features]
                        .sort((a, b) => (finiteNumber(b.importance) ?? -Infinity) - (finiteNumber(a.importance) ?? -Infinity))
                        .slice(0, 20);
                      const max = finiteNumber(sorted[0]?.importance) ?? 0;
                      return sorted.map((f, index) => (
                        <FeatureBar
                          key={`${f.name ?? 'feature'}-${index}`}
                          name={f.name}
                          importance={f.importance}
                          max={max}
                        />
                      ));
                    })()}
                  </div>
                )}
              </>
            )}
          </>
        )}

        {/* ── Models tab ──────────────────────────────────────────────────── */}
        {tab === 'models' && (
          <>
            {modelsQ.isLoading && <PanelSkeleton rows={3} />}
            {modelsQ.isError && (
              <div className="text-[11px] text-[var(--bear)] px-1">Failed to load models</div>
            )}
            {modelsQ.data && modelsQ.data.length === 0 && (
              <div className="text-[11px] text-[var(--text-muted)] text-center py-6">
                No trained models found
              </div>
            )}
            {modelsQ.data && modelsQ.data.length > 0 && (
              <div className="flex flex-col gap-1.5">
                {modelsQ.data.map((m) => (
                  <div
                    key={`${m.model_id ?? 'model'}-${m.name ?? 'unknown'}`}
                    className="flex items-center gap-3 px-3 py-2 rounded bg-[var(--surface)] border border-[var(--border)]"
                  >
                    <span className={cn(
                      'w-2 h-2 rounded-full shrink-0',
                      m.available === true ? 'bg-[var(--bull)]' : 'bg-[var(--border-strong)]',
                    )} />
                    <div className="flex-1 min-w-0">
                      <div className="text-[11px] font-semibold text-[var(--text-strong)] truncate">{m.name ?? '—'}</div>
                      <div className="text-[10px] text-[var(--text-muted)] font-mono truncate">{m.model_id ?? '—'}</div>
                    </div>
                    <div className="flex flex-col items-end gap-0.5 shrink-0">
                      {m.size_kb != null && (
                        <span className="text-[10px] text-[var(--text-muted)]">{formatNumber(m.size_kb, 0)} KB</span>
                      )}
                      {m.trained_at && (
                        <span className="text-[10px] text-[var(--text-muted)]">
                          {new Date(m.trained_at).toLocaleDateString()}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    </Panel>
  );
}

// ── Exports ───────────────────────────────────────────────────────────────────

export { MLModelPanelInner as MLModelPanel };
export const MLModelPanelGuarded = withPanelGuard(MLModelPanelInner, 'ML Model', 6);
export default MLModelPanelInner;

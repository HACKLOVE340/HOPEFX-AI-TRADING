/**
 * components/panels/OrchestratorHealthGrid.tsx
 * Visual health map of all data-layer components and feeds.
 *
 * Wires to:
 *   GET /api/data-layer/health  — OrchestratorHealth (every 10s)
 *   GET /api/data-layer/feeds   — per-feed health (every 15s)
 */

import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { dataLayerApi } from '../../hooks/useApi';
import { Panel } from '../ui/Panel';
import { PanelSkeleton } from '../ui/Skeleton';
import { withPanelGuard } from '../ui/withPanelGuard';
import { cn } from '../../lib/utils';
import type { OrchestratorHealth, ComponentHealth } from '../../types';

// ── Feed health types (from /api/data-layer/feeds) ────────────────────────────

interface MultiSymbolState {
  fresh?: boolean;
  age_s?: number | null;
  last_update?: string | null;
  serviceable_sources?: string[];
  source?: string;
  price?: number;
}

interface MultiSourceFeed {
  running?: boolean;
  healthy?: boolean;
  message?: string;
  max_stale_seconds?: number;
  symbols?: Record<string, MultiSymbolState>;
}

interface FeedHealth {
  // API returns "gold_feed" (singular) — accept both for forward-compat
  gold_feed?:   Record<string, unknown>;
  gold_feeds?:  Record<string, unknown>;
  news_feeds?:  Record<string, unknown>;
  macro_bridge?: Record<string, unknown>;
  cache_stats?:  Record<string, unknown>;
  dqe_health?:   Record<string, unknown>;
  provider_configuration?: Record<string, unknown>;
  /**
   * The feed that prices every symbol that is not gold.
   *
   * `/api/data-layer/feeds` has returned this since the price path was repaired
   * and this grid — the one place that claims to be a map of every data-layer
   * feed — never rendered it. The panel listed gold's five providers and the news
   * feeds, so a deployment whose seven non-gold symbols were all silent showed a
   * grid with nothing red on it.
   */
  multi_source_feed?: MultiSourceFeed;
}

export type MultiSymbolTone = 'live' | 'stale' | 'waiting' | 'unpriced';

/**
 * One sentence per symbol, from the feed's own state.
 *
 * `serviceable_sources` empty is the strongest signal and must be checked first:
 * a symbol nothing can price will also have no `last_update`, and reading it as
 * "waiting" would say "give it a moment" about a variable nobody has set.
 */
export function multiSymbolState(state: MultiSymbolState | undefined): {
  tone: MultiSymbolTone;
  label: string;
} {
  if (!state) return { tone: 'waiting', label: 'no state' };
  const sources = state.serviceable_sources ?? [];
  if (sources.length === 0) return { tone: 'unpriced', label: 'no source configured' };
  if (state.fresh === true) return { tone: 'live', label: 'live' };
  if (state.last_update) {
    const age = typeof state.age_s === 'number' ? `${Math.round(state.age_s)}s old` : 'stale';
    return { tone: 'stale', label: age };
  }
  return { tone: 'waiting', label: `waiting on ${sources.join(' / ')}` };
}

const MULTI_TONE_COLOR: Record<MultiSymbolTone, string> = {
  live: 'var(--gain)',
  stale: 'var(--warn)',
  waiting: 'var(--text-muted)',
  unpriced: 'var(--loss)',
};

/** Resolve whichever key the API sends for gold feed data. */
function goldFeeds(d: FeedHealth): Record<string, unknown> {
  const gold = d.gold_feeds ?? d.gold_feed ?? {};
  const feeds = (gold.feed_health ?? gold) as Record<string, unknown>;
  return { ...feeds, ...d.provider_configuration };
}

// ── Status helpers ────────────────────────────────────────────────────────────

type StatusLevel = 'ok' | 'degraded' | 'error' | 'offline' | 'unknown';

function statusColor(s: StatusLevel | string): string {
  switch (s) {
    case 'ok':       return 'var(--gain)';
    case 'degraded': return 'var(--warn)';
    case 'error':    return 'var(--loss)';
    case 'offline':  return 'var(--text-dim)';
    default:         return 'var(--border-strong)';
  }
}

function statusBg(s: StatusLevel | string): string {
  switch (s) {
    case 'ok':       return 'bg-[var(--bull)]/10';
    case 'degraded': return 'bg-warn';
    case 'error':    return 'bg-[var(--bear)]/10';
    case 'offline':  return 'bg-[var(--raised)]';
    default:         return 'bg-[var(--raised)]';
  }
}

function overallStatus(health: OrchestratorHealth): StatusLevel {
  return (health.status as StatusLevel) ?? 'unknown';
}

// ── Component cell ────────────────────────────────────────────────────────────

function ComponentCell({
  name,
  health,
}: {
  name: string;
  health: ComponentHealth | Record<string, unknown>;
}) {
  const status = (health as ComponentHealth).status ?? 'unknown';
  const latency = (health as ComponentHealth).latency_ms;
  const error   = (health as ComponentHealth).error;
  const color   = statusColor(status);

  return (
    <div
      className={cn(
        'flex flex-col gap-1 px-2.5 py-2 rounded border transition-colors',
        statusBg(status),
        'border-[var(--border)]',
      )}
      title={error ?? undefined}
    >
      <div className="flex items-center gap-1.5">
        <span
          className="w-1.5 h-1.5 rounded-full shrink-0"
          style={{ background: color, boxShadow: status === 'ok' ? `0 0 4px ${color}` : 'none' }}
        />
        <span className="text-[10px] font-semibold text-[var(--text)] truncate capitalize">
          {name.replace(/_/g, ' ')}
        </span>
      </div>
      <div className="flex items-center justify-between">
        <span
          className="text-[9px] font-bold uppercase tracking-wider"
          style={{ color }}
        >
          {status}
        </span>
        {latency != null && (
          <span className="text-[9px] text-[var(--text-muted)] tabular-nums">{latency.toFixed(0)}ms</span>
        )}
      </div>
      {error && (
        <span className="text-[9px] text-[var(--bear)] truncate" title={error}>
          {error.slice(0, 40)}
        </span>
      )}
    </div>
  );
}

// ── Feed row ──────────────────────────────────────────────────────────────────

function FeedRow({ name, data }: { name: string; data: unknown }) {
  const obj = (data ?? {}) as Record<string, unknown>;
  const status = (obj.status as string) ?? (obj.healthy ? 'ok' : 'unknown');
  const color  = statusColor(status);

  return (
    <div className="flex items-center gap-2 px-2.5 py-1.5 rounded bg-[var(--surface)] border border-[var(--border)]">
      <span
        className="w-1.5 h-1.5 rounded-full shrink-0"
        style={{ background: color }}
      />
      <span className="text-[10px] text-[var(--text)] flex-1 truncate capitalize">
        {name.replace(/_/g, ' ')}
      </span>
      <span className="text-[9px] font-semibold uppercase" style={{ color }}>
        {status}
      </span>
    </div>
  );
}

// ── Overall status badge ──────────────────────────────────────────────────────

function OverallBadge({ health }: { health: OrchestratorHealth }) {
  const s     = overallStatus(health);
  const color = statusColor(s);
  const uptime = health.uptime_seconds
    ? (() => {
        const h = Math.floor(health.uptime_seconds / 3600);
        const m = Math.floor((health.uptime_seconds % 3600) / 60);
        return h > 0 ? `${h}h ${m}m` : `${m}m`;
      })()
    : null;

  return (
    <div className="flex items-center gap-2">
      <span
        className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[10px] font-bold uppercase"
        style={{ color, background: `${color}18` }}
      >
        <span className="w-1.5 h-1.5 rounded-full" style={{ background: color }} />
        {s}
      </span>
      {uptime && (
        <span className="text-[10px] text-[var(--text-muted)]">up {uptime}</span>
      )}
      {health.quality_score != null && (
        <span className={cn(
          'text-[10px] font-semibold',
          health.quality_score >= 0.8 ? 'text-[var(--bull)]' :
          health.quality_score >= 0.5 ? 'text-warn' : 'text-[var(--bear)]',
        )}>
          Q: {(health.quality_score * 100).toFixed(0)}%
        </span>
      )}
    </div>
  );
}

// ── Main component ────────────────────────────────────────────────────────────

type Tab = 'components' | 'feeds';

function OrchestratorHealthGridInner() {
  const [tab, setTab] = useState<Tab>('components');

  const healthQ = useQuery<OrchestratorHealth>({
    queryKey: ['orchestrator', 'health'],
    queryFn:  async () => { const r = await dataLayerApi.health(); return r.data; },
    refetchInterval: 10_000,
    staleTime:       5_000,
  });

  const feedsQ = useQuery<FeedHealth>({
    queryKey: ['orchestrator', 'feeds'],
    queryFn:  async () => { const r = await dataLayerApi.feeds(); return r.data; },
    refetchInterval: 15_000,
    staleTime:       7_500,
    enabled: tab === 'feeds',
  });

  const health = healthQ.data;

  const headerRight = health ? <OverallBadge health={health} /> : undefined;

  return (
    <Panel title="Orchestrator Health" headerRight={headerRight}>
      <div className="flex flex-col gap-3">

        {/* Tab bar */}
        <div className="flex gap-1">
          {(['components', 'feeds'] as Tab[]).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={cn(
                'px-3 py-1 rounded text-[11px] font-semibold border transition-colors capitalize',
                tab === t
                  ? 'bg-accent-soft border-accent text-[var(--link)]'
                  : 'bg-transparent border-[var(--border)] text-[var(--text-muted)] hover:border-[var(--border-strong)]',
              )}
            >
              {t}
            </button>
          ))}
        </div>

        {/* ── Components tab ───────────────────────────────────────────────── */}
        {tab === 'components' && (
          <>
            {healthQ.isLoading && <PanelSkeleton rows={6} />}
            {healthQ.isError && (
              <div className="text-[11px] text-[var(--bear)]">Failed to load health data</div>
            )}
            {health && (
              <>
                {Object.keys(health.components ?? {}).length === 0 ? (
                  <div className="text-[11px] text-[var(--text-muted)] text-center py-4">
                    No component data available
                  </div>
                ) : (
                  <div className="grid grid-cols-2 gap-1.5">
                    {Object.entries(health.components).map(([name, comp]) => (
                      <ComponentCell key={name} name={name} health={comp} />
                    ))}
                  </div>
                )}

                {/* Latest tick strip */}
                {health.latest_tick && (
                  <div className="flex gap-3 px-2.5 py-2 rounded bg-[var(--surface)] border border-[var(--border)] text-[10px]">
                    <div className="flex flex-col gap-0.5">
                      <span className="text-[var(--text-muted)]">Symbol</span>
                      <span className="text-[var(--text-strong)] font-semibold">{health.latest_tick.symbol}</span>
                    </div>
                    <div className="flex flex-col gap-0.5">
                      <span className="text-[var(--text-muted)]">Mid</span>
                      <span className="text-[var(--text-strong)] tabular-nums">{health.latest_tick.mid?.toFixed(2)}</span>
                    </div>
                    <div className="flex flex-col gap-0.5">
                      <span className="text-[var(--text-muted)]">Source</span>
                      <span className="text-[var(--link)]">{health.latest_tick.source}</span>
                    </div>
                    <div className="flex flex-col gap-0.5">
                      <span className="text-[var(--text-muted)]">Quality</span>
                      <span className="text-[var(--bull)]">{health.latest_tick.quality}</span>
                    </div>
                  </div>
                )}
              </>
            )}
          </>
        )}

        {/* ── Feeds tab ────────────────────────────────────────────────────── */}
        {tab === 'feeds' && (
          <>
            {feedsQ.isLoading && <PanelSkeleton rows={5} />}
            {feedsQ.isError && (
              <div className="text-[11px] text-[var(--bear)]">Failed to load feed health</div>
            )}
            {feedsQ.data && (
              <div className="flex flex-col gap-3">
                {/* Multi-symbol feed — every non-gold instrument */}
                {feedsQ.data.multi_source_feed && (
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-1.5">
                      Multi-Symbol Feed{' '}
                      <span style={{ color: feedsQ.data.multi_source_feed.running ? 'var(--gain)' : 'var(--loss)' }}>
                        {feedsQ.data.multi_source_feed.running ? 'running' : 'stopped'}
                      </span>
                    </div>
                    {Object.keys(feedsQ.data.multi_source_feed.symbols ?? {}).length === 0 ? (
                      <div className="text-[10px] text-[var(--text-muted)]">
                        {feedsQ.data.multi_source_feed.message ?? 'No symbols are being polled.'}
                      </div>
                    ) : (
                      <div className="flex flex-col gap-1">
                        {Object.entries(feedsQ.data.multi_source_feed.symbols ?? {}).map(([sym, st]) => {
                          const { tone, label } = multiSymbolState(st);
                          return (
                            <div
                              key={sym}
                              className="flex items-center gap-2 px-2.5 py-1.5 rounded bg-[var(--surface)] border border-[var(--border)]"
                              title={st?.last_update ? `last tick ${st.last_update}` : undefined}
                            >
                              <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ background: MULTI_TONE_COLOR[tone] }} />
                              <span className="text-[10px] text-[var(--text)] font-semibold flex-1 truncate">{sym}</span>
                              <span className="text-[9px] uppercase tracking-wider" style={{ color: MULTI_TONE_COLOR[tone] }}>
                                {label}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}

                {/* Gold feeds */}
                {Object.keys(goldFeeds(feedsQ.data)).length > 0 && (
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-1.5">
                      Gold Feeds
                    </div>
                    <div className="flex flex-col gap-1">
                      {Object.entries(goldFeeds(feedsQ.data)).map(([name, data]) => (
                        <FeedRow key={name} name={name} data={data} />
                      ))}
                    </div>
                  </div>
                )}

                {/* News feeds */}
                {Object.keys(feedsQ.data.news_feeds ?? {}).length > 0 && (
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-1.5">
                      News Feeds
                    </div>
                    <div className="flex flex-col gap-1">
                      {Object.entries(feedsQ.data.news_feeds ?? {}).map(([name, data]) => (
                        <FeedRow key={name} name={name} data={data} />
                      ))}
                    </div>
                  </div>
                )}

                {/* Cache stats */}
                {Object.keys(feedsQ.data.cache_stats ?? {}).length > 0 && (
                  <div>
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-[var(--text-muted)] mb-1.5">
                      Cache
                    </div>
                    <div className="grid grid-cols-2 gap-1.5">
                      {Object.entries(feedsQ.data.cache_stats ?? {}).map(([k, v]) => (
                        <div key={k} className="flex justify-between px-2 py-1 rounded bg-[var(--surface)] border border-[var(--border)]">
                          <span className="text-[10px] text-[var(--text-muted)] capitalize">{k.replace(/_/g, ' ')}</span>
                          <span className="text-[10px] text-[var(--text)] tabular-nums font-mono">
                            {typeof v === 'number' ? v.toLocaleString() : String(v)}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </>
        )}

        {/* Every list above leads somewhere — the grid is a doorway, not a wall */}
        <div className="flex items-center gap-s4 pt-row border-t border-[var(--border)]">
          <Link to="/status" className="text-label font-semibold text-[var(--link)] no-underline">
            Full status report →
          </Link>
          <Link to="/news" className="text-label text-[var(--text-dim)] no-underline hover:text-[var(--link)]">
            What the news feeds produce →
          </Link>
          <Link to="/trade?symbol=XAU%2FUSD" className="text-label text-[var(--text-dim)] no-underline hover:text-[var(--link)]">
            Trade the instrument these feeds price →
          </Link>
        </div>
      </div>
    </Panel>
  );
}

// ── Exports ───────────────────────────────────────────────────────────────────

export { OrchestratorHealthGridInner as OrchestratorHealthGrid };
export const OrchestratorHealthGridGuarded = withPanelGuard(OrchestratorHealthGridInner, 'Orchestrator Health', 6);
export default OrchestratorHealthGridInner;

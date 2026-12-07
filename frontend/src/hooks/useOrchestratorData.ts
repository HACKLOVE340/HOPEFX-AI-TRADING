/**
 * hooks/useOrchestratorData.ts
 * TanStack Query hooks for all data-layer REST endpoints.
 * Polls at appropriate intervals and writes directly into Zustand store.
 *
 * Bootstrap staggering
 * --------------------
 * Critical queries (health, microstructure, account, positions, signals) fire
 * immediately on mount.  Non-critical queries (sentiment, macro, quality,
 * equity curve, performance summary, weekly, signal analytics, ML health,
 * calendar, data feeds, signal summary) are delayed by BOOTSTRAP_DELAY_MS so
 * they do not all race the API at the same time as the critical ones.
 */

import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useStore, useHasHydrated, selectIsAuth, selectFeedLive } from '../store';
import { riskSnapshotFromRest } from '../lib/riskSnapshot';
import {
  dataLayerApi, performanceApi, tradingApi, signalsApi, mlExtendedApi, calendarApi,
  newsApi, regimeApi, positionSizingApi, drawdownApi, allocatorApi,
  signalEngineApi, llmApi, securityHealingApi, profilesListApi,
} from '../lib/api';

// Non-critical queries are held back for this many milliseconds after mount
// so the initial burst of critical requests can complete first.
const BOOTSTRAP_DELAY_MS = 3_000;

/**
 * Returns false for the first `delayMs` milliseconds after the component
 * mounts, then true.  Used to stagger non-critical bootstrap queries so they
 * do not all fire simultaneously with the critical ones.
 */
function useDelayedEnabled(delayMs: number): boolean {
  const [ready, setReady] = useState(false);

  useEffect(() => {
    const id = setTimeout(() => setReady(true), delayMs);
    return () => clearTimeout(id);
  }, [delayMs]);

  return ready;
}
import type {
  OrchestratorHealth,
  QualityReport,
  MicrostructureSnapshot,
  SentimentResponse,
  MacroResponse,
  EquityPoint,
  PerformanceSummary,
  AccountMetrics,
  Signal,
  Position,
} from '../types';

// ── Orchestrator health (every 10s) ───────────────────────────────────────────

export function useOrchestratorHealth() {
  const setOrchestratorHealth = useStore((s) => s.setOrchestratorHealth);
  const setQualityReport      = useStore((s) => s.setQualityReport);
  const isAuth                = useStore(selectIsAuth);
  const hydrated              = useHasHydrated();

  const query = useQuery<OrchestratorHealth>({
    queryKey: ['orchestrator', 'health'],
    queryFn:  async () => {
      const res = await dataLayerApi.health();
      return res.data;
    },
    enabled:         hydrated && isAuth,
    // 30 s, not 10 s: see SHELL POLLING BUDGET below.
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  useEffect(() => {
    if (query.data) {
      setOrchestratorHealth(query.data);
      if (query.data.data_quality) {
        setQualityReport(query.data.data_quality as QualityReport);
      }
    }
  }, [query.data, setOrchestratorHealth, setQualityReport]);

  return query;
}

// ── Microstructure (every 3s) ─────────────────────────────────────────────────

export function useMicrostructure(symbol = 'XAU_USD') {
  const setMicrostructure = useStore((s) => s.setMicrostructure);
  const isAuth            = useStore(selectIsAuth);
  const hydrated          = useHasHydrated();

  const query = useQuery<{ snapshot: MicrostructureSnapshot | null; features: Record<string, number> }>({
    queryKey: ['microstructure', symbol],
    queryFn:  async () => {
      const res = await dataLayerApi.microstructure(symbol);
      return res.data as { snapshot: MicrostructureSnapshot | null; features: Record<string, number> };
    },
    enabled:         hydrated && isAuth,
    // 15 s, not 3 s. At 3 s this one query was 20 of the shell's ~75 calls a
    // minute (audit T-02). Pages that draw microstructure live read the
    // feature module's own hook (features/chart-bot), not this store copy.
    refetchInterval: 15_000,
    staleTime:       7_500,
  });

  useEffect(() => {
    if (query.data?.snapshot) {
      setMicrostructure(query.data.snapshot);
    }
  }, [query.data, setMicrostructure]);

  return query;
}

// ── Sentiment (every 30s, delayed 3s) ────────────────────────────────────────

export function useSentiment() {
  const setSentiment = useStore((s) => s.setSentiment);
  const isAuth       = useStore(selectIsAuth);
  const hydrated     = useHasHydrated();
  const delayed      = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  const query = useQuery<SentimentResponse>({
    queryKey: ['sentiment'],
    queryFn:  async () => {
      const res = await dataLayerApi.sentiment();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  useEffect(() => {
    if (query.data) setSentiment(query.data);
  }, [query.data, setSentiment]);

  return query;
}

// ── Macro calendar (every 60s, delayed 3s) ───────────────────────────────────

export function useMacro() {
  const setMacro = useStore((s) => s.setMacro);
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  const query = useQuery<MacroResponse>({
    queryKey: ['macro'],
    queryFn:  async () => {
      const res = await dataLayerApi.macro();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });

  useEffect(() => {
    if (query.data) setMacro(query.data);
  }, [query.data, setMacro]);

  return query;
}

// ── Quality report (every 15s, delayed 3s) ───────────────────────────────────

export function useQualityReport(symbol = 'XAU_USD') {
  const setQualityReport = useStore((s) => s.setQualityReport);
  const isAuth           = useStore(selectIsAuth);
  const hydrated         = useHasHydrated();
  const delayed          = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  const query = useQuery<QualityReport>({
    queryKey: ['quality', symbol],
    queryFn:  async () => {
      const res = await dataLayerApi.quality(symbol);
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       7_500,
  });

  useEffect(() => {
    if (query.data) setQualityReport(query.data);
  }, [query.data, setQualityReport]);

  return query;
}

// ── Equity curve (every 30s, delayed 3s) ─────────────────────────────────────

export function useEquityCurve() {
  const userId         = useStore((s) => s.user?.id);
  const setEquityCurve = useStore((s) => s.setEquityCurve);
  const isAuth         = useStore(selectIsAuth);
  const hydrated       = useHasHydrated();
  const delayed        = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  const query = useQuery<EquityPoint[]>({
    queryKey: ['performance', 'equity-curve', userId],
    queryFn:  async () => {
      const res = await performanceApi.equityCurve();
      // Defend against malformed payloads (non-array, missing/NaN fields) so a
      // bad response can never crash the chart — keep only valid points.
      const raw = Array.isArray(res.data) ? res.data : [];
      return raw.filter(
        (p): p is EquityPoint =>
          p != null && typeof p.timestamp === 'string' &&
          Number.isFinite(p.equity) && Number.isFinite(p.drawdown),
      );
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  useEffect(() => {
    if (query.data) setEquityCurve(query.data);
  }, [query.data, setEquityCurve]);

  return query;
}

// ── Performance summary (every 30s, delayed 3s) ──────────────────────────────

export function usePerformanceSummary() {
  const userId                = useStore((s) => s.user?.id);
  const setPerformanceSummary = useStore((s) => s.setPerformanceSummary);
  const isAuth                = useStore(selectIsAuth);
  const hydrated              = useHasHydrated();
  const delayed               = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  const query = useQuery<PerformanceSummary>({
    queryKey: ['performance', 'summary', userId],
    queryFn:  async () => {
      const res = await performanceApi.tradingSummary();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });

  useEffect(() => {
    // Only store if the response contains at least one numeric field — guards
    // against empty-object responses from the API during cold-start.
    if (query.data && typeof query.data.total_trades === 'number') {
      setPerformanceSummary(query.data);
    }
  }, [query.data, setPerformanceSummary]);

  return query;
}

// ── Account (every 10s — fallback when WS is down) ────────────────────────────
// Always fetches once on mount so the account bar is populated immediately.
// The WS account_update message only fires on state *changes*, not on initial
// subscription — so without this initial fetch, account stays null until the
// first trade event arrives.

export function useAccount() {
  const userId     = useStore((s) => s.user?.id);
  const setAccount = useStore((s) => s.setAccount);
  const account    = useStore((s) => s.account);
  const feedLive   = useStore(selectFeedLive);
  const isAuth     = useStore(selectIsAuth);
  const hydrated   = useHasHydrated();

  const query = useQuery<AccountMetrics>({
    queryKey: ['account', userId],
    queryFn:  async () => {
      const res = await tradingApi.account();
      return res.data as AccountMetrics;
    },
    enabled: hydrated && isAuth,
    // When WS is connected: suppress interval polling (WS pushes changes),
    // but still allow the initial fetch (staleTime=0 when account is null).
    // F3-01: keyed to `selectFeedLive`, not `wsStatus`. This fallback exists
    // for a dead feed, and `wsStatus` stays 'connected' through the one failure
    // mode that matters — the server's broadcast loop stalls, the socket stays
    // open, nothing errors. Keyed to the connection flag, the fallback was
    // switched off during precisely the outage it was written for. Keyed to the
    // feed, a stall now repairs itself within one interval.
    refetchInterval: feedLive ? false : 15_000,
    // If account is already populated from WS, treat cached data as fresh for
    // 30s. If account is null (first load), staleTime=0 forces an immediate fetch.
    staleTime: account !== null ? 30_000 : 0,
  });

  useEffect(() => {
    if (query.data) setAccount(query.data);
  }, [query.data, setAccount]);

  return query;
}

// ── Positions (every 10s — fallback when WS is down) ─────────────────────────
// Always fetches once on mount. WS position_update only fires on changes,
// not on initial subscription — without this, positions shows empty until
// the first trade event.

/** Normalize a raw backend position to match the frontend Position type.
 *  Backend sends `quantity`; the Position type expects `size`. */
function normalizePosition(raw: Record<string, unknown>): Position {
  return {
    ...raw,
    size: (raw.size as number) ?? (raw.quantity as number) ?? 0,
    realized_pnl: (raw.realized_pnl as number) ?? 0,
  } as Position;
}

export function usePositions() {
  const userId      = useStore((s) => s.user?.id);
  const setPositions = useStore((s) => s.setPositions);
  const feedLive     = useStore(selectFeedLive);
  const isAuth       = useStore(selectIsAuth);
  const hydrated     = useHasHydrated();

  const query = useQuery<Position[]>({
    queryKey: ['positions', userId],
    queryFn:  async () => {
      const res = await tradingApi.positions();
      // Backend may return { positions: [...] } or a bare array
      const raw = res.data as Record<string, unknown>[] | { positions: Record<string, unknown>[] };
      const arr = Array.isArray(raw) ? raw : (raw?.positions ?? []);
      return arr.map(normalizePosition);
    },
    enabled:         hydrated && isAuth,
    // F3-01: keyed to `selectFeedLive`, not `wsStatus`. This fallback exists
    // for a dead feed, and `wsStatus` stays 'connected' through the one failure
    // mode that matters — the server's broadcast loop stalls, the socket stays
    // open, nothing errors. Keyed to the connection flag, the fallback was
    // switched off during precisely the outage it was written for. Keyed to the
    // feed, a stall now repairs itself within one interval.
    refetchInterval: feedLive ? false : 15_000,
    // staleTime=0 ensures an immediate fetch on mount even when WS is up,
    // since WS only pushes changes — not the initial snapshot.
    staleTime: 0,
  });

  useEffect(() => {
    if (Array.isArray(query.data)) setPositions(query.data);
  }, [query.data, setPositions]);

  return query;
}

// ── Signals (every 15s — fallback when WS is down) ───────────────────────────
// Backend returns { signals: Signal[], count: number } — unwrap here.
// Always fetches once on mount so the signal feed is populated immediately
// even when WS is connected (WS only pushes new signals, not the backlog).

export function useSignals() {
  const setSignals = useStore((s) => s.setSignals);
  const feedLive   = useStore(selectFeedLive);
  const isAuth     = useStore(selectIsAuth);
  const hydrated   = useHasHydrated();

  const query = useQuery<Signal[]>({
    queryKey: ['signals', 'active'],
    queryFn:  async () => {
      const res = await signalsApi.active();
      // Unwrap envelope: { signals: [...], count: N } or flat array
      const raw = res.data as Signal[] | { signals: Signal[]; count: number };
      return Array.isArray(raw) ? raw : (raw.signals ?? []);
    },
    enabled:         hydrated && isAuth,
    // F3-01: keyed to `selectFeedLive`, not `wsStatus`. This fallback exists
    // for a dead feed, and `wsStatus` stays 'connected' through the one failure
    // mode that matters — the server's broadcast loop stalls, the socket stays
    // open, nothing errors. Keyed to the connection flag, the fallback was
    // switched off during precisely the outage it was written for. Keyed to the
    // feed, a stall now repairs itself within one interval.
    refetchInterval: feedLive ? false : 15_000,
    // staleTime=0 ensures an immediate fetch on mount even when WS is up,
    // since WS only pushes new signals — not the existing backlog.
    staleTime: 0,
  });

  useEffect(() => {
    if (query.data) setSignals(query.data);
  }, [query.data, setSignals]);

  return query;
}

// ── Active signals with analytics (used by signal panels, delayed 3s) ────────

export function useSignalSummary() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['signals', 'summary'],
    queryFn:  async () => {
      const res = await signalsApi.summary();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });
}

// ── Weekly performance report (every 5 min, delayed 3s) ──────────────────────

export function useWeeklyPerformance() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['performance', 'weekly'],
    queryFn:  async () => {
      const res = await performanceApi.weekly();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 5 * 60_000,
    staleTime:       2.5 * 60_000,
  });
}

// ── Signal analytics (every 60s, delayed 3s) ─────────────────────────────────

export function useSignalAnalytics() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['signals', 'analytics'],
    queryFn:  async () => {
      const res = await signalsApi.analytics();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── ML model health (every 60s, delayed 3s) ───────────────────────────────────

export function useMLHealth() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['ml', 'health'],
    queryFn:  async () => {
      const res = await mlExtendedApi.health();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── High-impact calendar events (every 15 min, delayed 3s) ───────────────────

export function useHighImpactCalendar() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['calendar', 'high-impact'],
    queryFn:  async () => {
      const res = await calendarApi.highImpact();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 15 * 60_000,
    staleTime:       7.5 * 60_000,
  });
}

// ── Data feed status (every 30s, delayed 3s) ─────────────────────────────────

export function useDataFeeds() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['data-layer', 'feeds'],
    queryFn:  async () => {
      const res = await dataLayerApi.feeds();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });
}

// ── Risk snapshot (every 15s, no delay — critical for dashboard) ──────────────

export function useRiskSnapshot() {
  const setRiskSnapshot = useStore((s) => s.setRiskSnapshot);
  const isAuth          = useStore(selectIsAuth);
  const hydrated        = useHasHydrated();

  const query = useQuery({
    queryKey: ['trading', 'risk-snapshot'],
    queryFn:  async () => {
      const res = await tradingApi.riskMetrics();
      return res.data;
    },
    enabled:         hydrated && isAuth,
    refetchInterval: 15_000,
    staleTime:       10_000,
  });

  useEffect(() => {
    if (!query.data) return;
    setRiskSnapshot(riskSnapshotFromRest(query.data as Record<string, unknown>));
  }, [query.data, setRiskSnapshot]);

  return query;
}

// ── Latest news (every 60s, delayed 3s) ──────────────────────────────────────

export function useLatestNews(symbol?: string) {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['news', 'latest', symbol ?? 'all'],
    queryFn:  async () => {
      const res = await newsApi.latest(symbol ? { symbol, limit: 20 } : { limit: 20 });
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── Geopolitical signal (every 5 min, delayed 3s) ─────────────────────────────

export function useGeopoliticalSignal() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['geopolitical', 'signal'],
    queryFn:  async () => {
      const res = await newsApi.geopoliticalSignal();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 5 * 60_000,
    staleTime:       2.5 * 60_000,
  });
}

// ── Regime detection (every 30s, delayed 3s) ─────────────────────────────────

export function useRegime(symbol?: string) {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['regime', symbol ?? 'default'],
    queryFn:  async () => {
      const res = await regimeApi.current(symbol);
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });
}

// ── Position sizing metrics (every 30s, delayed 3s) ───────────────────────────

export function usePositionSizing() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['position-sizing', 'risk-metrics'],
    queryFn:  async () => {
      const res = await positionSizingApi.riskMetrics();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });
}

// ── Drawdown curve (every 60s, delayed 3s) ────────────────────────────────────

export function useDrawdownCurve() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['drawdown', 'curve'],
    queryFn:  async () => {
      const res = await drawdownApi.curve();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── Portfolio allocator status (every 60s, delayed 3s) ────────────────────────

export function useAllocatorStatus() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['allocator', 'status'],
    queryFn:  async () => {
      const res = await allocatorApi.status();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── Signal engine status (every 30s, delayed 3s) ──────────────────────────────

export function useSignalEngineStatus() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['signal-engine', 'status'],
    queryFn:  async () => {
      const res = await signalEngineApi.status();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 30_000,
    staleTime:       15_000,
  });
}

// ── LLM / AI brain health (every 60s, delayed 3s) ────────────────────────────

export function useLLMHealth() {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['llm', 'health'],
    queryFn:  async () => {
      const res = await llmApi.health();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── Security healing status (every 60s, delayed 3s) ──────────────────────────

export function useSecurityHealStatus() {
  const isAuth   = useStore(selectIsAuth);
  // The self-healer is an operator's surface (audit S-01: its routes answer a
  // trader today, which is a backend defect). The shell polls it only for the
  // roles that can act on it, and nothing a trader sees reads it.
  const role     = useStore((s) => (s.user as { role?: string } | null)?.role);
  const operator = role === 'admin' || role === 'superadmin';
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['security', 'heal-status'],
    queryFn:  async () => {
      const res = await securityHealingApi.healStatus();
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed && operator,
    refetchInterval: 60_000,
    staleTime:       30_000,
  });
}

// ── Public profiles list (every 5 min, delayed 3s) ────────────────────────────

export function useProfilesList(params?: { limit?: number; sort_by?: string }) {
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const delayed  = useDelayedEnabled(BOOTSTRAP_DELAY_MS);

  return useQuery({
    queryKey: ['profiles', 'list', params],
    queryFn:  async () => {
      const res = await profilesListApi.list(params);
      return res.data;
    },
    enabled:         hydrated && isAuth && delayed,
    refetchInterval: 5 * 60_000,
    staleTime:       2.5 * 60_000,
  });
}

// ── Bootstrap all data on mount ───────────────────────────────────────────────
//
// SHELL POLLING BUDGET. Everything below runs on every authenticated page and
// shares the per-user limit of 120 requests a minute with the page's own
// reads and any second tab. Measured 2026-12-07 (audit T-02, and
// test/shell_polling_fits_the_rate_limit.test.tsx with fake time): 74 calls a
// minute idle before this budget, 46 after. TanStack Query already
// dedupes by key and stops interval refetches while the tab is hidden; keep
// both true. A new shell query must fit the budget the test holds.

export function useBootstrapData() {
  useOrchestratorHealth();
  useMicrostructure();
  useSentiment();
  useMacro();
  useQualityReport();
  useEquityCurve();
  usePerformanceSummary();
  useWeeklyPerformance();
  useAccount();
  usePositions();
  useSignals();
  useSignalSummary();
  useSignalAnalytics();
  useMLHealth();
  useHighImpactCalendar();
  useDataFeeds();
  useRiskSnapshot();
  // Extended hooks — non-critical, delayed
  useLatestNews();
  useGeopoliticalSignal();
  useRegime();
  usePositionSizing();
  useDrawdownCurve();
  useAllocatorStatus();
  useSignalEngineStatus();
  useLLMHealth();
  useSecurityHealStatus();
}

/**
 * Prop Firm Challenge Tracker — live drawdown, profit target, trading days.
 *
 * Wires to: GET /api/risk/prop-firm-status  (every 10s)
 *
 * Uses TanStack Query for data fetching (retry, stale-while-revalidate,
 * deduplication) and usePolling to pause polling when the tab is hidden.
 */

import { AlertTriangle, Bot, Calendar, ChartBar, Check, CheckCircle2, CircleX, ClipboardList, Shield, Siren, TrendingUp, Trophy, Zap } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import React, { useState, useCallback, useEffect, useRef } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { createChart, HistogramSeries } from 'lightweight-charts';
import type { IChartApi, ISeriesApi, Time } from 'lightweight-charts';
import { propFirmExtApi } from '../hooks/useApi';
import { usePolling } from '../hooks/usePolling';
import { useStore, selectIsAuth, useHasHydrated } from '../store';
import { extractApiError, fmtPrice, fmtPctRaw, fmtPnl } from '../lib/utils';

interface PropFirmStatus {
  daily_loss_pct: number;
  daily_loss_limit: number;
  max_drawdown_pct: number;
  max_drawdown_limit: number;
  profit_target_pct: number;
  profit_target_amount: number;
  profit_target_goal: number;
  trading_days_completed: number;
  trading_days_required: number;
  paused: boolean;
  kill_switch_active: boolean;
  ai_message: string;
  current_equity: number;
  starting_equity: number;
}

interface ChallengeRecord {
  challenge_id: string;
  account_size: number;
  phase: string;
  result: 'passed' | 'failed' | 'active';
  started_at: string;
  ended_at: string | null;
  profit_pct: number;
  max_drawdown_pct: number;
}

interface BreachAlert {
  alert_id: string;
  alert_type: string;
  message: string;
  severity: 'warning' | 'critical';
  created_at: string;
  acknowledged: boolean;
}

type AcknowledgementState = 'pending' | 'confirmed' | 'failed';

interface DailyStat {
  date: string;
  pnl: number;
  trades: number;
  drawdown_pct: number;
}

// ── Daily P&L histogram (lightweight-charts) ──────────────────────────────────

const DailyPnlChart: React.FC<{ data: DailyStat[] }> = ({ data }) => {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartApiRef  = useRef<IChartApi | null>(null);
  const seriesRef    = useRef<ISeriesApi<'Histogram'> | null>(null);
  const rafRef       = useRef<number>(0);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout:    { background: { color: tokenColor('--surface') }, textColor: tokenColor('--text-muted') },
      grid:      { vertLines: { color: tokenColor('--raised') }, horzLines: { color: tokenColor('--raised') } },
      rightPriceScale: { borderColor: tokenColor('--raised') },
      timeScale: { borderColor: tokenColor('--raised'), timeVisible: false },
      height: 200,
      width:  containerRef.current.clientWidth,
    });

    const series = chart.addSeries(HistogramSeries, {
      color: tokenColor('--gain'),
      priceFormat: { type: 'price', precision: 2, minMove: 0.01 },
    });

    chartApiRef.current = chart;
    seriesRef.current   = series;

    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (containerRef.current && chartApiRef.current) {
          chartApiRef.current.applyOptions({ width: containerRef.current.clientWidth });
        }
      });
    });
    ro.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
      chartApiRef.current = null;
      seriesRef.current   = null;
    };
  }, []);

  useEffect(() => {
    if (!seriesRef.current || !data.length) return;
    const barData = [...data]
      .sort((a, b) => a.date.localeCompare(b.date))
      .map(d => ({
        time:  d.date as Time,
        value: d.pnl,
        color: d.pnl >= 0 ? tokenColor('--gain') : tokenColor('--loss'),
      }));
    seriesRef.current.setData(barData);
    chartApiRef.current?.timeScale().fitContent();
  }, [data]);

  return <div ref={containerRef} style={{ width: '100%', height: 200 }} />;
};

// ── Progress bar ──────────────────────────────────────────────────────────────

const ProgressBar: React.FC<{
  label: string;
  value: number;
  limit: number;
  amount?: string;
  invert?: boolean;
}> = ({ label, value, limit, amount, invert = false }) => {
  const pct = Math.min((value / limit) * 100, 100);

  // `invert` means higher is better — this is the profit target, not a loss
  // limit. Reaching 100% there is passing the challenge, and it used to share
  // the `danger` branch with a blown drawdown limit: the single best moment in
  // the challenge rendered in the same red as failing it.
  const achieved = invert && pct >= 100;
  const danger   = !invert && pct >= 95;
  const warn     = !invert && pct >= 80;

  const barColor   = achieved ? tokenColor('--gain') : danger ? tokenColor('--loss') : warn ? tokenColor('--warn') : invert ? tokenColor('--gain') : tokenColor('--link');
  const labelColor = achieved ? tokenColor('--gain') : danger ? tokenColor('--loss') : warn ? tokenColor('--warn') : tokenColor('--text');

  return (
    <div style={{ marginBottom: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{label}</span>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, fontFamily: 'monospace', color: labelColor }}>
          {amount ?? `${(value * 100).toFixed(2)}% / ${(limit * 100).toFixed(0)}%`}
        </span>
      </div>
      <div style={{ width: '100%', background: 'var(--border-strong)', borderRadius: 6, height: 12, overflow: 'hidden' }}>
        <div style={{
          width: `${pct}%`, height: '100%', borderRadius: 6,
          background: barColor, transition: 'width 0.5s ease',
        }} />
      </div>
    </div>
  );
};

// ── Main component ────────────────────────────────────────────────────────────

const PropFirmTracker: React.FC = () => {
  const navigate = useNavigate();
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();
  const enabled  = hydrated && isAuth;
  const [activeTab, setActiveTab] = useState<'live' | 'history' | 'alerts' | 'daily'>('live');
  const [acknowledgements, setAcknowledgements] = useState<Record<string, AcknowledgementState>>({});

  const { data: status, error, isLoading, refetch } = useQuery<PropFirmStatus>({
    queryKey:        ['prop-firm-status'],
    queryFn:         async () => (await propFirmExtApi.status()).data as PropFirmStatus,
    enabled,
    staleTime:       8_000,
    refetchInterval: false,
    retry:           2,
  });

  const historyQ = useQuery<ChallengeRecord[]>({
    queryKey: ['prop-firm-history'],
    queryFn:  async () => {
      const r = await propFirmExtApi.history();
      const d = r.data as ChallengeRecord[] | { challenges?: ChallengeRecord[] };
      return Array.isArray(d) ? d : (d.challenges ?? []);
    },
    enabled: enabled && activeTab === 'history',
    staleTime: 60_000,
  });

  const alertsQ = useQuery<BreachAlert[]>({
    queryKey: ['prop-firm-alerts'],
    queryFn:  async () => {
      const r = await propFirmExtApi.breachAlerts();
      const d = r.data as BreachAlert[] | { alerts?: BreachAlert[] };
      return Array.isArray(d) ? d : (d.alerts ?? []);
    },
    enabled: enabled && activeTab === 'alerts',
    refetchInterval: 30_000,
    staleTime: 15_000,
  });

  const dailyQ = useQuery<DailyStat[]>({
    queryKey: ['prop-firm-daily'],
    queryFn:  async () => {
      const r = await propFirmExtApi.dailyStats();
      const d = r.data as DailyStat[] | { stats?: DailyStat[] };
      return Array.isArray(d) ? d : (d.stats ?? []);
    },
    enabled: enabled && activeTab === 'daily',
    staleTime: 60_000,
  });

  const handleAcknowledge = useCallback(async (alertId: string) => {
    setAcknowledgements((previous) => ({ ...previous, [alertId]: 'pending' }));
    try {
      await propFirmExtApi.acknowledgeAlert(alertId);
      // A successful POST is an acknowledgement receipt, not a resolution.
      setAcknowledgements((previous) => ({ ...previous, [alertId]: 'confirmed' }));
      alertsQ.refetch();
    } catch {
      // Keep the alert open and make the failed request retryable. Do not turn
      // a rejected acknowledgement into an optimistic all-clear state.
      setAcknowledgements((previous) => ({ ...previous, [alertId]: 'failed' }));
    }
  }, [alertsQ]);

  // Pause polling when the tab is hidden; resume + immediate refetch on focus.
  usePolling(() => { if (enabled) refetch(); }, 10_000);

  const statusIcon = !status ? null
    : status.kill_switch_active ? <CircleX size="1em" aria-label="Kill switch active" />
    : status.paused ? <AlertTriangle size="1em" aria-label="Paused" />
    : <CheckCircle2 size="1em" aria-label="Within limits" />;

  /* F-122: the kill-switch branch painted --loss on --loss — the ink WAS the
     ground. Each solid fill now carries its own on-colour; the paused branch
     keeps its fixed dark well (#fcd34d on color-mix(in srgb, var(--warn) 14%, var(--surface)) = 10.85:1). */
  const bannerStyle: React.CSSProperties = !status ? {} : {
    background: status.kill_switch_active ? 'var(--loss)'
      : status.paused ? 'color-mix(in srgb, var(--warn) 14%, var(--surface))'
      : 'var(--gain)',
    border: `1px solid ${status.kill_switch_active ? 'var(--loss)' : status.paused ? 'var(--warn)' : 'var(--gain)'}`,
    color: status.kill_switch_active ? 'var(--on-danger)'
      : status.paused ? '#fcd34d'
      : 'var(--on-gain)',
  };

  const errorMsg = error ? extractApiError(error, 'An error occurred') : null;

  const tabs = [
    { key: 'live',    label: 'Live',    icon: ChartBar },
    { key: 'history', label: 'History', icon: ClipboardList },
    {
      key: 'alerts',
      label: 'Alerts',
      icon: Siren,
      // The count was built inline inside a ternary that also chose the label
      // and the emoji. It is a badge; the shell has a slot for one.
      badge: alertsQ.data?.filter((a) => !a.acknowledged && acknowledgements[a.alert_id] !== 'confirmed').length || undefined,
    },
    { key: 'daily',   label: 'Daily',   icon: Calendar },
  ];

  // The four prop-firm reads behind the cards: status, history, breach alerts and daily stats.
  const board = useLiveBoard({
    id: 'prop-firm',
    title: 'Prop-firm board',
    sources: [
      { id: 'status', label: 'Challenge status', endpoint: '/api/risk/prop-firm-status' },
      { id: 'history', label: 'Trade history', endpoint: '/api/risk/prop-firm/history' },
      { id: 'alerts', label: 'Breach alerts', endpoint: '/api/risk/prop-firm/breach-alerts' },
      { id: 'daily', label: 'Daily statistics', endpoint: '/api/risk/prop-firm/daily-stats' },
    ],
  });

  return (
    <PageShell reads={false}
      title="Prop Firm Challenge Tracker"
      subtitle="Your challenge limits, and how close today has come to them."
      icon={Shield}
      width="wide"
      badge={statusIcon}
      tabs={tabs}
      activeTab={activeTab}
      onTabChange={(k) => setActiveTab(k as typeof activeTab)}
      actions={
        <>
          <button
            onClick={() => navigate('/risk-calculator')}
            style={{ background: 'color-mix(in srgb, var(--warn) 10%, var(--surface))', border: '1px solid rgb(var(--warn-rgb) / 0.3)', borderRadius: 8, color: 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 700, padding: '6px 12px', cursor: 'pointer' }}
          >
            Risk Calc
          </button>
          <button
            onClick={() => navigate('/trade')}
            style={{ background: 'color-mix(in srgb, var(--gain) 10%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.3)', borderRadius: 8, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 700, padding: '6px 12px', cursor: 'pointer' }}
          >
            Trade
          </button>
        </>
      }
    >

      <div style={{ marginBottom: 18 }}><PayloadWorkspace config={board} testId="prop-firm-workspace" height={210} /></div>
      {/* ── History Tab ── */}
      {activeTab === 'history' && (
        <div style={s.progressCard}>
          <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 16px' }}>Challenge History</h3>
          {!enabled && <div style={s.notice} role="status">Sign in to view challenge history.</div>}
          {enabled && historyQ.isLoading && <div style={s.loading}>Loading challenge history…</div>}
          {enabled && historyQ.isError && <div style={s.errorBox}>Challenge history is unavailable right now. No empty result is being inferred.</div>}
          {enabled && !historyQ.isLoading && historyQ.isError && historyQ.data && historyQ.data.length > 0 && (
            <div style={s.notice} role="status">Showing the last loaded challenge history; it may be stale.</div>
          )}
          {enabled && !historyQ.isLoading && !historyQ.isError && historyQ.isStale && (
            <div style={s.notice} role="status">Challenge history is stale; the last loaded result may not reflect the current server state.</div>
          )}
          {enabled && !historyQ.isLoading && !historyQ.isError && historyQ.isSuccess && (historyQ.data ?? []).length === 0 && (
            <div style={{ textAlign: 'center', padding: 32, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
              <div style={{ fontSize: 32 }}><Trophy size="1em" aria-hidden /></div>
              <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', fontWeight: 600 }}>No challenge history yet</div>
              <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Complete a challenge phase to see your history here.</div>
              <button onClick={() => navigate('/trade')}
                style={{ padding: '6px 16px', background: 'rgb(var(--link-rgb) / 0.15)', border: '1px solid rgb(var(--link-rgb) / 0.4)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', marginTop: 4 }}>
                <Zap size="1em" aria-hidden /> Start Trading
              </button>
            </div>
          )}
          {(enabled && !historyQ.isLoading && (historyQ.data ?? []).length > 0) && (historyQ.data ?? []).map(ch => (
            <div key={ch.challenge_id} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--raised)' }}>
              <div>
                <div style={{ fontWeight: 600, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>Phase {ch.phase} — ${fmtPrice(ch.account_size, 0)}</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2 }}>{new Date(ch.started_at).toLocaleDateString()} {ch.ended_at ? `→ ${new Date(ch.ended_at).toLocaleDateString()}` : '(active)'}</div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: ch.result === 'passed' ? 'var(--gain)' : ch.result === 'failed' ? 'var(--loss)' : 'var(--warn)' }}>
                  {ch.result.toUpperCase()}
                </div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>P&L: {fmtPctRaw(ch.profit_pct)} · DD: {fmtPctRaw(ch.max_drawdown_pct)}</div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ── Alerts Tab ── */}
      {activeTab === 'alerts' && (
        <div style={s.progressCard}>
          <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 16px' }}>Breach Alerts</h3>
          {!enabled && <div style={s.notice} role="status">Sign in to view breach alerts.</div>}
          {enabled && alertsQ.isLoading && <div style={s.loading}>Loading breach alerts…</div>}
          {enabled && alertsQ.isError && <div style={s.errorBox}>Breach alerts are unavailable right now. No empty result is being inferred.</div>}
          {enabled && !alertsQ.isLoading && alertsQ.isError && alertsQ.data && alertsQ.data.length > 0 && (
            <div style={s.notice} role="status">Showing the last loaded breach alerts; they may be stale.</div>
          )}
          {enabled && !alertsQ.isLoading && !alertsQ.isError && alertsQ.isStale && (
            <div style={s.notice} role="status">Breach alerts are stale; the last loaded result may not reflect the current server state.</div>
          )}
          {enabled && !alertsQ.isLoading && !alertsQ.isError && alertsQ.isSuccess && (alertsQ.data ?? []).length === 0 && (
            <div style={{ color: 'var(--text-dim)', textAlign: 'center', padding: 32 }}>No breach alerts were returned as of this check.</div>
          )}
          {(enabled && !alertsQ.isLoading && (alertsQ.data ?? []).length > 0) && (alertsQ.data ?? []).map(alert => {
            const acknowledgement = acknowledgements[alert.alert_id];
            return (
            <div key={alert.alert_id} style={{ background: alert.severity === 'critical' ? 'var(--loss)' : 'color-mix(in srgb, var(--warn) 14%, var(--surface))', border: `1px solid ${alert.severity === 'critical' ? 'var(--loss)' : 'var(--warn)'}`, borderRadius: 8, padding: '12px 16px', marginBottom: 10, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: alert.severity === 'critical' ? 'var(--loss)' : 'var(--warn)', marginBottom: 4 }}>
                  {alert.severity === 'critical' ? <Siren size="1em" aria-hidden /> : <AlertTriangle size="1em" aria-hidden />} {alert.alert_type}
                </div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{alert.message}</div>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 4 }}>{new Date(alert.created_at).toLocaleString()}</div>
                {acknowledgement === 'failed' && <div role="status" style={{ color: 'var(--loss)', fontSize: 'var(--fs-label)', marginTop: 6 }}>Acknowledgement failed. This alert remains open; retry when ready.</div>}
              </div>
              {!alert.acknowledged && acknowledgement !== 'confirmed' && (
                <button onClick={() => handleAcknowledge(alert.alert_id)} disabled={acknowledgement === 'pending'}
                  style={{ background: 'var(--border-strong)', border: 'none', borderRadius: 6, color: 'var(--text-dim)', cursor: acknowledgement === 'pending' ? 'wait' : 'pointer', fontSize: 'var(--fs-body)', padding: '4px 10px', flexShrink: 0, marginLeft: 12 }}>
                  {acknowledgement === 'pending' ? 'Submitting…' : acknowledgement === 'failed' ? 'Retry acknowledgement' : 'Acknowledge'}
                </button>
              )}
              {(alert.acknowledged || acknowledgement === 'confirmed') && <span style={{ fontSize: 'var(--fs-label)', color: 'var(--gain)', flexShrink: 0, marginLeft: 12 }}><Check size="1em" aria-hidden /> Acknowledged by server · alert remains open</span>}
            </div>
            );
          })}
        </div>
      )}

      {/* ── Daily Stats Tab ── */}
      {activeTab === 'daily' && (
        <div style={s.progressCard}>
          <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 16px' }}>Daily P&L Stats</h3>
          {dailyQ.isLoading && <div style={s.loading}>Loading…</div>}
          {!dailyQ.isLoading && (dailyQ.data ?? []).length === 0 && (
            <div style={{ textAlign: 'center', padding: 32, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 10 }}>
              <div style={{ fontSize: 32 }}><TrendingUp size="1em" aria-hidden /></div>
              <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', fontWeight: 600 }}>No daily stats yet</div>
              <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Trade to start building your daily P&amp;L record.</div>
              <button onClick={() => navigate('/trade')}
                style={{ padding: '6px 16px', background: 'rgb(var(--link-rgb) / 0.15)', border: '1px solid rgb(var(--link-rgb) / 0.4)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', marginTop: 4 }}>
                <Zap size="1em" aria-hidden /> Start Trading
              </button>
            </div>
          )}
          {(dailyQ.data ?? []).length > 0 && (
            <DailyPnlChart data={dailyQ.data ?? []} />
          )}
          {(dailyQ.data ?? []).map(d => (
            <div key={d.date} style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid var(--raised)', fontSize: 'var(--fs-body)'}}>
              <span style={{ color: 'var(--text-dim)' }}>{d.date}</span>
              <span style={{ color: d.pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>{fmtPnl(d.pnl)}</span>
              <span style={{ color: 'var(--text-muted)' }}>{d.trades} trades</span>
              <span style={{ color: 'var(--loss)' }}>DD: {d.drawdown_pct.toFixed(2)}%</span>
            </div>
          ))}
        </div>
      )}

      {/* ── Live Tab ── */}
      {activeTab === 'live' && (
      <>
      {isLoading && <div style={s.loading}>Loading challenge status…</div>}

      {errorMsg && (
        <div style={s.errorBox}>{errorMsg}</div>
      )}

      {status && (
        <>
          {/* AI message banner */}
          <div style={{ ...s.banner, ...bannerStyle }}>
            <Bot size="1em" aria-hidden /> AI: {status.ai_message}
          </div>

          {/* Equity summary */}
          <div style={s.equityGrid}>
            <div style={s.equityCard}>
              <div style={s.equityLabel}>Current Equity</div>
              <div style={s.equityValue}>
                ${status.current_equity.toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </div>
            </div>
            <div style={s.equityCard}>
              <div style={s.equityLabel}>Starting Equity</div>
              <div style={{ ...s.equityValue, color: 'var(--text-dim)' }}>
                ${status.starting_equity.toLocaleString('en-US', { minimumFractionDigits: 2 })}
              </div>
            </div>
          </div>

          {/* Progress bars */}
          <div style={s.progressCard}>
            <ProgressBar
              label="Daily Loss"
              value={status.daily_loss_pct}
              limit={status.daily_loss_limit}
              amount={`${(status.daily_loss_pct * 100).toFixed(2)}% / ${(status.daily_loss_limit * 100).toFixed(0)}% limit`}
            />
            <ProgressBar
              label="Max Drawdown"
              value={status.max_drawdown_pct}
              limit={status.max_drawdown_limit}
              amount={`${(status.max_drawdown_pct * 100).toFixed(2)}% / ${(status.max_drawdown_limit * 100).toFixed(0)}% limit`}
            />
            <ProgressBar
              label="Profit Target"
              value={status.profit_target_pct}
              limit={1.0}
              invert
              amount={`$${status.profit_target_amount.toFixed(0)} / $${status.profit_target_goal.toFixed(0)}`}
            />

            {/* Trading days */}
            <div style={{ marginBottom: 8 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}><Calendar size="1em" aria-hidden /> Trading Days</span>
                <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, fontFamily: 'monospace', color: tokenColor('--text') }}>
                  {status.trading_days_completed} / {status.trading_days_required}
                </span>
              </div>
              <div style={{ width: '100%', background: 'var(--border-strong)', borderRadius: 6, height: 12, overflow: 'hidden' }}>
                <div style={{
                  width: `${Math.min((status.trading_days_completed / status.trading_days_required) * 100, 100)}%`,
                  height: '100%', borderRadius: 6, background: tokenColor('--link'), transition: 'width 0.5s ease',
                }} />
              </div>
            </div>
          </div>

          {/* P&L summary */}
          <div style={s.pnlRow}>
            <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}><TrendingUp size="1em" aria-hidden /> P&L:</span>
            <span style={{
              fontSize: 'var(--fs-value)', fontWeight: 700,
              color: status.profit_target_amount >= 0 ? 'var(--gain)' : 'var(--loss)',
            }}>
              {fmtPnl(status.profit_target_amount)}
            </span>
          </div>
        </>
      )}
      </>
      )}
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:        { padding: 24, maxWidth: 700, margin: '0 auto' },
  header:      { display: 'flex', alignItems: 'center', gap: 12, marginBottom: 24 },
  title:       { fontSize: 22, fontWeight: 700, color: 'var(--text)', margin: 0, flex: 1 },
  loading:     { textAlign: 'center', color: 'var(--text-muted)', padding: 48 },
  notice:      { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-dim)', padding: '12px 16px', marginBottom: 16, fontSize: 'var(--fs-body)' },
  errorBox:    { background: 'var(--loss)', border: '1px solid var(--on-danger)', borderRadius: 8, color: 'var(--on-danger)', padding: '12px 16px', marginBottom: 16, fontSize: 13 },
  banner:      { borderRadius: 8, padding: '12px 16px', marginBottom: 20, fontSize: 14, fontWeight: 500 },
  equityGrid:  { display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 12, marginBottom: 20 },
  equityCard:  { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' },
  equityLabel: { fontSize: 11, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: 0.5, marginBottom: 6 },
  equityValue: { fontSize: 22, fontWeight: 700, fontFamily: 'monospace', color: 'var(--text)' },
  progressCard:{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: '20px 24px', marginBottom: 16 },
  pnlRow:      { display: 'flex', alignItems: 'center', gap: 10, padding: '12px 0' },
};

export default PropFirmTracker;

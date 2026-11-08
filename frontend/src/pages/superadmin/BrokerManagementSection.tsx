// superadmin/BrokerManagementSection.tsx
// Broker health, TCA, execution quality, routing controls
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, StatusBadge, ActionBtn, KpiTile, Input,
  ErrorState, LoadingRows,
} from './ui';
import type { BrokerHealth, TCAMetric } from './types';
import { asArray, extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { BarChart3, Circle, CircleDot, Landmark, Pencil, RefreshCw, Shuffle, Zap } from 'lucide-react';

const fmtDate = (iso: string | null) => iso
  ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
  : '—';

const LatencyBar: React.FC<{ ms: number | null; max?: number }> = ({ ms, max = 500 }) => {
  if (ms === null) return <span style={{ color: 'var(--text-faint)' }}>—</span>;
  const pct   = Math.min((ms / max) * 100, 100);
  const color = ms < 50 ? 'var(--gain)' : ms < 150 ? 'var(--warn)' : 'var(--loss)';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
      <div style={{ flex: 1, height: 5, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${pct}%`, background: color, borderRadius: 3, transition: 'width 0.5s' }} />
      </div>
      <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color, minWidth: 50 }}>{ms}ms</span>
    </div>
  );
};

const FillRateBar: React.FC<{ pct: number | null }> = ({ pct }) => {
  if (pct === null) return <span style={{ color: 'var(--text-faint)' }}>—</span>;
  const color = pct >= 98 ? 'var(--gain)' : pct >= 90 ? 'var(--warn)' : 'var(--loss)';
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
      <div style={{ flex: 1, height: 5, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden' }}>
        <div style={{ height: '100%', width: `${pct}%`, background: color, borderRadius: 3 }} />
      </div>
      <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color, minWidth: 40 }}>{pct.toFixed(1)}%</span>
    </div>
  );
};

interface RoutingRule {
  broker_id: string;
  symbol_pattern: string;
  weight: number;
  active: boolean;
}

const BrokerManagementSection: React.FC = () => {
  const [brokers, setBrokers]   = useState<BrokerHealth[]>([]);
  const [tca, setTca]           = useState<TCAMetric[]>([]);
  const [routing, setRouting]   = useState<RoutingRule[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [busy, setBusy]         = useState<string | null>(null);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [editRouting, setEditRouting] = useState(false);
  const [routingDraft, setRoutingDraft] = useState<RoutingRule[]>([]);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [bRes, tRes, rRes] = await Promise.all([
        superadminApi.brokerHealth(),
        superadminApi.tcaMetrics(),
        superadminApi.brokerRouting(),
      ]);
      if (!mountedRef.current) return;
      setBrokers(asArray(bRes.data, 'brokers'));
      setTca(asArray(tRes.data, 'metrics'));
      setRouting(asArray(rRes.data, 'rules'));
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load broker data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 15 s while the tab is active — live operational data.
  usePolling(load, 15_000);

  const reconnect = async (brokerId: string) => {
    setBusy(`reconnect-${brokerId}`); setMsg('');
    try {
      await superadminApi.reconnectBroker(brokerId);
      setMsgOk(true);
      setMsg(`Reconnect triggered for broker ${brokerId}`);
      setTimeout(load, 2000);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Reconnect failed'));
    } finally { setBusy(null); }
  };

  const disconnect = async (brokerId: string) => {
    setBusy(`disconnect-${brokerId}`); setMsg('');
    try {
      await superadminApi.disconnectBroker(brokerId);
      setMsgOk(true);
      setMsg(`Broker ${brokerId} disconnected`);
      setTimeout(load, 1500);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Disconnect failed'));
    } finally { setBusy(null); }
  };

  const saveRouting = async () => {
    setBusy('routing'); setMsg('');
    try {
      await superadminApi.updateBrokerRouting({ rules: routingDraft });
      setRouting(routingDraft);
      setEditRouting(false);
      setMsgOk(true);
      setMsg('Routing configuration saved');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Save routing failed'));
    } finally { setBusy(null); }
  };

  const connectedCount    = brokers.filter(b => b.status === 'connected').length;
  const degradedCount     = brokers.filter(b => b.status === 'degraded').length;
  const disconnectedCount = brokers.filter(b => b.status === 'disconnected').length;
  const unknownCount      = brokers.filter(b => b.status === 'unknown').length;
  const observedLatencies = brokers.flatMap(b => b.latency_ms === null ? [] : [b.latency_ms]);
  const avgLatency        = observedLatencies.length
    ? Math.round(observedLatencies.reduce((sum, value) => sum + value, 0) / observedLatencies.length)
    : null;

  if (loading) return <><LoadingRows rows={6} /></>;
  if (error)   return <><ErrorState message={error} onRetry={load} /></>;

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>


      {/* KPIs */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Connected"    value={connectedCount}    icon={<CircleDot size={18} aria-hidden />} accent="var(--gain)" />
        <KpiTile label="Degraded"     value={degradedCount}     icon={<Circle size={18} aria-hidden />} accent="var(--warn)" />
        <KpiTile label="Disconnected" value={disconnectedCount} icon={<Circle size={18} aria-hidden />} accent="var(--loss)" />
        <KpiTile label="Unknown"      value={unknownCount} icon={<Circle size={18} aria-hidden />} accent="var(--text-faint)" />
        <KpiTile label="Avg Latency"  value={avgLatency === null ? '—' : `${avgLatency}ms`} icon={<Zap size={18} aria-hidden />} accent='var(--link)' />
      </div>

      {/* Broker health cards */}
      <SectionCard title="Broker Connections" icon={<Landmark size={18} aria-hidden />} accent='var(--link)'
        subtitle="Real-time connection health per broker"
        actions={<ActionBtn label="Refresh" onClick={load} icon={<RefreshCw size={18} aria-hidden />} size="sm" />}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(320px, 1fr))', gap: 'var(--space-14)' }}>
          {brokers.map(b => (
            <div key={b.broker_id} style={{
              background: 'var(--raised)', borderRadius: 12, padding: '16px 18px',
              border: `1px solid ${b.status === 'connected' ? 'rgb(var(--gain-rgb) / 0.2)' : b.status === 'degraded' ? 'rgb(var(--warn-rgb) / 0.2)' : 'rgb(var(--loss-rgb) / 0.2)'}`,
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-12)' }}>
                <div>
                  <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{b.name}</div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{b.type} · {b.broker_id}</div>
                </div>
                <StatusBadge status={b.status} size="sm" />
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)', marginBottom: 'var(--space-12)' }}>
                <div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-3)' }}>Latency</div>
                  <LatencyBar ms={b.latency_ms} />
                </div>
                <div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-3)' }}>Fill Rate</div>
                  <FillRateBar pct={b.fill_rate_pct} />
                </div>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: 'var(--space-6)', marginBottom: 'var(--space-12)' }}>
                {[
                  { label: 'Slippage', value: b.slippage_avg_pips === null ? '—' : `${b.slippage_avg_pips.toFixed(1)} pips` },
                  { label: 'Orders Today', value: b.orders_today === null ? '—' : b.orders_today.toLocaleString() },
                  { label: 'Uptime', value: b.uptime_pct === null ? '—' : `${b.uptime_pct.toFixed(1)}%` },
                ].map(m => (
                  <div key={m.label} style={{ background: 'var(--surface)', borderRadius: 6, padding: '6px 8px' }}>
                    <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{m.label}</div>
                    <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-dim)' }}>{m.value}</div>
                  </div>
                ))}
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>Last heartbeat: {fmtDate(b.last_heartbeat)}</span>
                {b.status !== 'connected' && (
                  <ActionBtn label="Reconnect" onClick={() => reconnect(b.broker_id)} variant="primary" size="sm" loading={busy === `reconnect-${b.broker_id}`} />
                )}
                {b.status === 'connected' && (
                  <ActionBtn label="Disconnect" onClick={() => disconnect(b.broker_id)} variant="danger" size="sm" loading={busy === `disconnect-${b.broker_id}`} />
                )}
              </div>
            </div>
          ))}
          {brokers.length === 0 && <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>No brokers configured.</div>}
        </div>
      </SectionCard>

      {/* TCA Table */}
      <SectionCard title="Transaction Cost Analysis" icon={<BarChart3 size={18} aria-hidden />} accent='var(--accent)'
        subtitle="Execution quality comparison across brokers">
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['Broker', 'Avg Slippage', 'Fill Rate', 'Rejection Rate', 'Avg Execution', 'Total Orders', 'Period'].map(h => (
                  <th key={h} style={{ padding: '8px 12px', textAlign: 'left', fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tca.map(t => (
                <tr key={t.broker_id} className="sa-row" style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '10px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{t.broker_name}</td>
                  <td style={{ padding: '10px 12px', color: t.avg_slippage_pips === null ? 'var(--text-faint)' : t.avg_slippage_pips < 1 ? 'var(--gain)' : t.avg_slippage_pips < 3 ? 'var(--warn)' : 'var(--loss)', fontWeight: 700 }}>
                    {t.avg_slippage_pips === null ? '—' : `${t.avg_slippage_pips.toFixed(2)} pips`}
                  </td>
                  <td style={{ padding: '10px 12px', minWidth: 120 }}><FillRateBar pct={t.fill_rate_pct} /></td>
                  <td style={{ padding: '10px 12px', color: t.rejection_rate_pct === null ? 'var(--text-faint)' : t.rejection_rate_pct < 1 ? 'var(--gain)' : 'var(--loss)', fontWeight: 700 }}>
                    {t.rejection_rate_pct === null ? '—' : `${t.rejection_rate_pct.toFixed(2)}%`}
                  </td>
                  <td style={{ padding: '10px 12px', minWidth: 120 }}><LatencyBar ms={t.avg_execution_ms} /></td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-dim)' }}>{t.total_orders.toLocaleString()}</td>
                  <td style={{ padding: '10px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>{t.period}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {tca.length === 0 && <div style={{ textAlign: 'center', padding: 'var(--space-32)', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No TCA data available.</div>}
        </div>
      </SectionCard>

      {/* Order routing.
          This section's state, draft and save handler were all written and
          nothing ever rendered a control for them: `routing` was fetched and
          discarded, `routingDraft`/`setRoutingDraft` and `saveRouting` were
          unreachable, and updateBrokerRouting could not be called from the
          product at all. The rules decide which broker receives an order, so
          the page that manages brokers is exactly where they belong. */}
      <SectionCard
        title="Order Routing"
        icon={<Shuffle size={15} aria-hidden />}
        accent="var(--ai-model)"
        subtitle="Which broker receives an order, and in what proportion"
        actions={
          editRouting ? (
            <div style={{ display: 'flex', gap: 'var(--space-8)' }}>
              <ActionBtn label="Cancel" size="sm" variant="ghost"
                onClick={() => { setEditRouting(false); setRoutingDraft(routing); }} />
              <ActionBtn label={busy === 'routing' ? 'Saving…' : 'Save routing'} size="sm" variant="primary"
                disabled={busy === 'routing'} onClick={saveRouting} />
            </div>
          ) : (
            <ActionBtn label="Edit routing" size="sm" icon={<Pencil size="1em" aria-hidden />}
              onClick={() => { setRoutingDraft(routing); setEditRouting(true); }} />
          )
        }
      >
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
            <thead>
              <tr style={{ borderBottom: '1px solid var(--border)' }}>
                {['Broker', 'Symbol pattern', 'Weight', 'Active'].map(h => (
                  <th key={h} style={{ textAlign: 'left', padding: '8px 12px', color: 'var(--text-muted)', fontSize: 'var(--fs-label)', textTransform: 'uppercase', letterSpacing: '.06em' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(editRouting ? routingDraft : routing).map((r, i) => (
                <tr key={`${r.broker_id}-${r.symbol_pattern}-${i}`} style={{ borderBottom: '1px solid var(--hairline)' }}>
                  <td style={{ padding: '8px 12px', fontWeight: 600, color: 'var(--text-strong)' }}>{r.broker_id}</td>
                  <td style={{ padding: '8px 12px', fontFamily: 'monospace' }}>{r.symbol_pattern}</td>
                  <td style={{ padding: '8px 12px', width: 160 }}>
                    {editRouting ? (
                      <Input
                        type="number"
                        min={0}
                        max={100}
                        aria-label={`Routing weight for ${r.broker_id} on ${r.symbol_pattern}`}
                        value={String(r.weight)}
                        onChange={e => setRoutingDraft(prev => prev.map((x, j) =>
                          j === i ? { ...x, weight: Number(e.target.value) } : x))}
                        style={{ width: 90 }}
                      />
                    ) : (
                      <span style={{ fontFamily: 'monospace' }}>{r.weight}%</span>
                    )}
                  </td>
                  <td style={{ padding: '8px 12px' }}>
                    {editRouting ? (
                      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                        <input
                          type="checkbox"
                          checked={r.active}
                          aria-label={`Route ${r.symbol_pattern} to ${r.broker_id}`}
                          onChange={e => setRoutingDraft(prev => prev.map((x, j) =>
                            j === i ? { ...x, active: e.target.checked } : x))}
                        />
                        {r.active ? 'Active' : 'Paused'}
                      </label>
                    ) : (
                      <StatusBadge status={r.active ? 'active' : 'paused'} size="sm" />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {routing.length === 0 && (
            <div style={{ textAlign: 'center', padding: 'var(--space-32)', color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
              No routing rules configured. Orders follow the smart router&apos;s default broker selection.
            </div>
          )}
        </div>
      </SectionCard>

      <ActionBanner message={msg} ok={msgOk} />
    </div>
  );
};

export default BrokerManagementSection;

// superadmin/TradingEngineSection.tsx — engine config, kill switch, metrics
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, StatusBadge, ActionBtn, Input, Select, Toggle,
  KpiTile, ErrorState, LoadingRows, ConfirmDialog,
} from './ui';
import { extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { EngineFillHistory } from './EngineFillHistory';
import { LiveOrderApprovalQueue } from './LiveOrderApprovalQueue';
import { UnknownFillReconciliation } from './UnknownFillReconciliation';
import { engineBannerState } from '../../lib/engineHalts';
import { Ban, Banknote, BarChart3, OctagonAlert, Pause, Play, Settings, Shield, Target, Timer, TrendingUp, Zap } from 'lucide-react';

interface EngineConfig {
  paper_trading_mode: boolean;
  live_trading_enabled: boolean;
  max_open_positions: number;
  max_risk_per_trade: number;
  max_daily_loss_pct: number;
  max_drawdown_pct: number;
  default_lot_size: number;
  slippage_tolerance: number;
  default_leverage: number;
  auto_trade_enabled: boolean;
  signal_confidence_threshold: number;
  kill_switch_active: boolean;
  engine_status: string;
  broker_type: string;
  execution_mode: string;
}

interface EngineMetrics {
  trades_today: number;
  open_positions: number;
  pnl_today: number;
  win_rate_today: number;
  avg_execution_ms: number;
  rejected_orders: number;
  kill_switch_triggers: number;
  uptime_hours: number;
}

interface EngineStatus {
  running: boolean;
  status?: string;  // 'running' | 'standby' | 'stopped' | 'paused'
  uptime_seconds: number;
  last_signal_at: string | null;
  positions_open: number;
  heartbeat_ok: boolean;
  mode: string;
  // The live kill switch (not the persisted config copy); null when unreadable.
  kill_switch_active?: boolean | null;
  // Optional live fields from HopeFXEngine._get_status()
  last_signal_direction?: string;
  last_signal_confidence?: number;
}

const TradingEngineSection: React.FC = () => {
  const [cfg, setCfg]         = useState<EngineConfig | null>(null);
  const [metrics, setMetrics] = useState<EngineMetrics | null>(null);
  const [status, setStatus]   = useState<EngineStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving]   = useState(false);
  const [error, setError]     = useState('');
  const [msg, setMsg]         = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [confirm, setConfirm] = useState<string | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [cfgRes, metRes, stRes] = await Promise.all([
        superadminApi.engineConfig(),
        superadminApi.engineMetrics(),
        superadminApi.engineStatus(),
      ]);
      if (!mountedRef.current) return;
      setCfg(cfgRes.data);
      setMetrics(metRes.data);
      setStatus(stRes.data);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load engine data'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh engine status and metrics every 15 s — engine state changes rapidly
  // (positions open/close, PnL updates, kill-switch triggers).
  usePolling(load, 15_000);

  const save = async () => {
    if (!cfg) return;
    setSaving(true); setMsg('');
    try {
      await superadminApi.updateEngineConfig(cfg);
      setMsgOk(true);
      setMsg('Engine configuration saved');
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Save failed'));
    } finally { setSaving(false); }
  };

  const toggleKillSwitch = async () => {
    if (!cfg) return;
    setSaving(true); setMsg('');
    try {
      await superadminApi.killSwitch(!cfg.kill_switch_active);
      setCfg(c => c ? { ...c, kill_switch_active: !c.kill_switch_active } : c);
      setMsgOk(true);
      setMsg(`Kill switch ${!cfg.kill_switch_active ? 'ACTIVATED — all trading halted' : 'deactivated — trading resumed'}`);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Kill switch failed'));
    } finally { setSaving(false); setConfirm(null); }
  };

  const pauseResume = async (action: 'pause' | 'resume') => {
    setSaving(true); setMsg('');
    try {
      if (action === 'pause') await superadminApi.pauseTrading('Superadmin manual pause');
      else                    await superadminApi.resumeTrading();
      setMsgOk(true);
      setMsg(`Trading ${action === 'pause' ? 'paused' : 'resumed'}`);
      setTimeout(load, 1000);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, `${action} failed`));
    } finally { setSaving(false); setConfirm(null); }
  };

  const set = (k: keyof EngineConfig, v: unknown) => setCfg(c => c ? { ...c, [k]: v } : c);

  if (loading) return <><LoadingRows rows={8} /></>;
  if (error)   return <><ErrorState message={error} onRetry={load} /></>;
  if (!cfg)    return null;

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>


      {/* ── Live engine status banner ── */}
      {status && (() => {
        // A pause and the kill switch both leave the loop running; the banner
        // names which control is holding rather than reading `running` alone.
        const banner     = engineBannerState(status);
        const isRunning  = banner.state === 'running';
        const isStandby  = banner.tone === 'warn';
        const dotColor   = isRunning ? 'var(--gain)' : isStandby ? 'var(--warn)' : 'var(--loss)';
        const textColor  = dotColor;
        const label      = banner.label;
        // F-105's rule: the hue belongs to the ink and the edge, the ground stays
        // a palette surface, which is the pair the F-38 gate measures.
        const bgColor    = 'var(--raised)';
        const borderColor = isRunning ? 'rgb(var(--gain-rgb) / 0.27)' : isStandby ? 'rgb(var(--warn-rgb) / 0.27)' : 'rgb(var(--loss-rgb) / 0.27)';
        return (
        <div style={{
          display: 'flex', alignItems: 'center', gap: 'var(--space-16)', flexWrap: 'wrap',
          padding: '12px 18px', borderRadius: 10, marginBottom: 'var(--space-16)',
          background: bgColor,
          border: `1px solid ${borderColor}`,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
            <span style={{ width: 9, height: 9, borderRadius: '50%', background: dotColor, display: 'inline-block', boxShadow: isRunning ? '0 0 6px var(--gain)' : 'none' }} />
            <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: textColor }}>
              Engine {label}
            </span>
            {banner.reason && (
              <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{banner.reason}</span>
            )}
            <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginLeft: 'var(--space-4)' }}>{status.mode}</span>
          </div>
          {[
            { label: 'Uptime',         value: `${Math.floor(status.uptime_seconds / 3600)}h ${Math.floor((status.uptime_seconds % 3600) / 60)}m` },
            { label: 'Open Positions', value: status.positions_open },
            { label: 'Last Signal',    value: status.last_signal_at ? new Date(status.last_signal_at).toLocaleTimeString() : 'N/A' },
            { label: 'Heartbeat',      value: status.heartbeat_ok ? 'OK' : 'Miss' },
          ].map(s => (
            <div key={s.label} style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span style={{ color: 'var(--text-faint)' }}>{s.label}: </span>
              <span style={{ fontWeight: 600, color: 'var(--text-strong)' }}>{s.value}</span>
            </div>
          ))}

          {/* Last-signal direction chip + confidence bar (shown when live engine data available) */}
          {status.last_signal_direction && status.last_signal_direction !== 'hold' && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginLeft: 'var(--space-4)' }}>
              <span style={{
                fontSize: 'var(--fs-label)', fontWeight: 800, padding: '2px 8px', borderRadius: 4,
                // Was a 53% dark-green veil with the role ink on it, so a light
                // theme read --gain on #7b9a86. A signal chip says one thing, so
                // it is a SOLID role fill carrying that fill's own on-colour:
                // the veil-cap question disappears (5.3:1 / 6.5:1 light,
                // 8.0:1 / 4.1:1 dark) and the chip is legible in both themes.
                background: status.last_signal_direction === 'buy' ? 'var(--gain)' : 'var(--loss)',
                color: status.last_signal_direction === 'buy' ? 'var(--on-gain)' : 'var(--on-danger)',
                border: 'none',
                textTransform: 'uppercase' as const,
              }}>
                {status.last_signal_direction === 'buy' ? '▲' : '▼'} {status.last_signal_direction}
              </span>
              {typeof status.last_signal_confidence === 'number' && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-5)' }}>
                  <div style={{ width: 60, height: 5, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden' }}>
                    <div style={{
                      width: `${Math.round(status.last_signal_confidence * 100)}%`,
                      height: '100%',
                      background: status.last_signal_confidence >= 0.7 ? 'var(--gain)' : status.last_signal_confidence >= 0.55 ? 'var(--warn)' : 'var(--loss)',
                      borderRadius: 3,
                    }} />
                  </div>
                  <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', fontVariantNumeric: 'tabular-nums' }}>
                    {Math.round(status.last_signal_confidence * 100)}%
                  </span>
                </div>
              )}
            </div>
          )}
        </div>
        );
      })()}

      {confirm === 'kill' && (
        <ConfirmDialog
          title={cfg.kill_switch_active ? 'Deactivate Kill Switch' : 'Activate Kill Switch'}
          message={cfg.kill_switch_active
            ? 'This will resume all trading activity. Ensure market conditions are safe before proceeding.'
            : 'This will IMMEDIATELY halt ALL trading across the entire platform. All open orders will be cancelled. This affects every user.'}
          confirmLabel={cfg.kill_switch_active ? 'Resume Trading' : 'ACTIVATE KILL SWITCH'}
          variant="danger"
          onConfirm={toggleKillSwitch}
          onCancel={() => setConfirm(null)}
        />
      )}
      {confirm === 'pause' && (
        <ConfirmDialog
          title="Pause Trading Engine"
          message="This will pause the trading engine. No new orders will be placed but existing positions remain open."
          confirmLabel="Pause Engine"
          variant="warning"
          onConfirm={() => pauseResume('pause')}
          onCancel={() => setConfirm(null)}
        />
      )}

      {/* Kill switch banner: the live switch (status) or the saved copy (cfg).
          The saved copy misses activations made outside this page. */}
      {(cfg.kill_switch_active || status?.kill_switch_active === true) && (
        <div style={{
          background: 'var(--loss)', border: '1px solid var(--loss)', borderRadius: 10,
          padding: '14px 18px', marginBottom: 'var(--space-20)',
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)' }}>
            <span style={{ fontSize: 'var(--fs-head)'}}><OctagonAlert size="1em" aria-hidden /></span>
            <div>
              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--loss)' }}>KILL SWITCH ACTIVE</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>All trading is halted across the entire platform</div>
            </div>
          </div>
          <ActionBtn label="Resume Trading" onClick={() => setConfirm('kill')} variant="success" icon={<Play size={18} aria-hidden />} loading={saving} />
        </div>
      )}

      {/* Metrics */}
      {metrics && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
          <KpiTile label="Trades Today"      value={metrics.trades_today}                    icon={<BarChart3 size={18} aria-hidden />} accent='var(--link)' />
          <KpiTile label="Open Positions"    value={metrics.open_positions}                  icon={<TrendingUp size={18} aria-hidden />} accent="var(--gain)" />
          <KpiTile label="PnL Today"         value={`$${metrics.pnl_today.toFixed(2)}`}      icon={<Banknote size={18} aria-hidden />} accent={metrics.pnl_today >= 0 ? 'var(--gain)' : 'var(--loss)'} />
          <KpiTile label="Win Rate"          value={`${(metrics.win_rate_today * 100).toFixed(1)}%`} icon={<Target size={18} aria-hidden />} accent='var(--accent)' />
          <KpiTile label="Avg Execution"     value={`${metrics.avg_execution_ms}ms`}         icon={<Zap size={18} aria-hidden />} accent="var(--warn)" />
          <KpiTile label="Rejected Orders"   value={metrics.rejected_orders}                 icon={<Ban size={18} aria-hidden />} accent="var(--loss)" />
          <KpiTile label="Kill Triggers"     value={metrics.kill_switch_triggers}            icon={<OctagonAlert size={18} aria-hidden />} accent="var(--loss)" />
          <KpiTile label="Uptime"            value={`${metrics.uptime_hours.toFixed(1)}h`}   icon={<Timer size={18} aria-hidden />} accent='var(--link)' />
        </div>
      )}

      {/* Engine status + controls */}
      <SectionCard title="Engine Controls" icon={<Settings size={18} aria-hidden />} accent="var(--loss)"
        subtitle={`Status: ${cfg.engine_status} · Broker: ${cfg.broker_type}`}>
        <div style={{ display: 'flex', gap: 'var(--space-10)', flexWrap: 'wrap', marginBottom: 'var(--space-16)' }}>
          <StatusBadge status={cfg.engine_status} />
          <ActionBtn
            label={cfg.kill_switch_active ? 'Kill Switch ACTIVE' : 'Activate Kill Switch'}
          icon={cfg.kill_switch_active ? <OctagonAlert size="1em" aria-hidden /> : undefined}
            onClick={() => setConfirm('kill')}
            variant={cfg.kill_switch_active ? 'success' : 'danger'}
            loading={saving}
          />
          {cfg.engine_status === 'running'
            ? <ActionBtn label="Pause Engine" onClick={() => setConfirm('pause')} variant="warning" icon={<Pause size={18} aria-hidden />} loading={saving} />
            : <ActionBtn label="Resume Engine" onClick={() => pauseResume('resume')} variant="success" icon={<Play size={18} aria-hidden />} loading={saving} />
          }
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-12)' }}>
          <Toggle label="Paper Trading Mode"   checked={cfg.paper_trading_mode}    onChange={v => set('paper_trading_mode', v)} accent="var(--warn)" />
          <Toggle label="Live Trading Enabled" checked={cfg.live_trading_enabled}  onChange={v => set('live_trading_enabled', v)} accent="var(--gain)" />
          <Toggle label="Auto-Trade Enabled"   checked={cfg.auto_trade_enabled}    onChange={v => set('auto_trade_enabled', v)} />
        </div>
      </SectionCard>

      {/* Risk parameters */}
      <SectionCard title="Risk Parameters" icon={<Shield size={18} aria-hidden />} accent="var(--warn)"
        actions={<ActionBtn label={saving ? 'Saving…' : 'Save'} onClick={save} variant="primary" loading={saving} size="sm" />}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-14)' }}>
          <Input label="Max Open Positions"        value={cfg.max_open_positions}           onChange={e => set('max_open_positions', Number(e.target.value))}           type="number" />
          <Input label="Max Risk Per Trade (%)"    value={cfg.max_risk_per_trade}           onChange={e => set('max_risk_per_trade', Number(e.target.value))}           type="number" step="0.1" />
          <Input label="Max Daily Loss (%)"        value={cfg.max_daily_loss_pct}           onChange={e => set('max_daily_loss_pct', Number(e.target.value))}           type="number" step="0.1" />
          <Input label="Max Drawdown (%)"          value={cfg.max_drawdown_pct}             onChange={e => set('max_drawdown_pct', Number(e.target.value))}             type="number" step="0.1" />
          <Input label="Default Lot Size"          value={cfg.default_lot_size}             onChange={e => set('default_lot_size', Number(e.target.value))}             type="number" step="0.01" />
          <Input label="Slippage Tolerance (pips)" value={cfg.slippage_tolerance}           onChange={e => set('slippage_tolerance', Number(e.target.value))}           type="number" step="0.1" />
          <Input label="Default Leverage"          value={cfg.default_leverage}             onChange={e => set('default_leverage', Number(e.target.value))}             type="number" />
          <Input label="Signal Confidence Threshold" value={cfg.signal_confidence_threshold} onChange={e => set('signal_confidence_threshold', Number(e.target.value))} type="number" step="0.01" min="0" max="1" />
        </div>
        <div style={{ marginTop: 'var(--space-14)', display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-14)' }}>
          <Select label="Broker Type"
            value={cfg.broker_type}
            onChange={e => set('broker_type', e.target.value)}
            options={[
              { value: 'paper',  label: 'Paper Trading' },
              { value: 'oanda',  label: 'OANDA' },
              { value: 'alpaca', label: 'Alpaca' },
            ]}
          />
          <Select label="Execution Mode"
            value={cfg.execution_mode}
            onChange={e => set('execution_mode', e.target.value)}
            options={[
              { value: 'market', label: 'Market Orders' },
              { value: 'limit',  label: 'Limit Orders' },
              { value: 'smart',  label: 'Smart Routing' },
            ]}
          />
        </div>
      </SectionCard>

      <ActionBanner message={msg} ok={msgOk} />

      {/* ── Decision Engine & Gatekeeper Status ── */}
      <DecisionEnginePanel />
      <UnknownFillReconciliation />
      <EngineFillHistory />
      <LiveOrderApprovalQueue />
    </div>
  );
};

// ── Decision Engine & Gatekeeper Panel ───────────────────────────────────────

const DecisionEnginePanel: React.FC = () => {
  const [status, setStatus] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadErr, setLoadErr] = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await superadminApi.engineStatus();
      if (!mountedRef.current) return;
      setStatus(res.data);
      setLoadErr('');
    } catch (e) {
      if (mountedRef.current) setLoadErr(extractApiError(e, 'Failed to load decision-engine status'));
    }
    finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const phases = [
    { id: 1, name: 'StrategyBrain Consensus', desc: 'Multi-strategy signal aggregation' },
    { id: 2, name: 'ML Enrichment', desc: 'XGBoost + LightGBM + LSTM ensemble + anomaly weighting + online blend' },
    { id: 3, name: 'Gatekeeper (11 checks)', desc: 'Kill switch, news blackout, spread, data quality, sentiment, macro, FIA compliance' },
    { id: 4, name: 'Trade Execution', desc: 'Smart broker router with circuit breaker + failover' },
    { id: 5, name: 'Post-Trade', desc: 'EventBus broadcast + compliance audit + online learner feedback' },
  ];

  const gatekeeperChecks = [
    'Kill switch active', 'Post-breach pause', 'News blackout window', 'Spread limit exceeded',
    'Data quality gate', 'Sentiment blackout', 'Macro impact gate', 'Max daily trades',
    'FIA 2024 compliance', 'Confidence threshold', 'Position correlation',
  ];

  return (
    <>
      <SectionCard title="Decision Engine Pipeline" icon={<Zap size={18} aria-hidden />} accent="var(--warn)">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-16)' }}>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>5-phase HOPEFXDecisionEngine — runs on every market tick</div>
          <button onClick={load} disabled={loading} style={{ padding: '4px 10px', borderRadius: 6, border: '1px solid var(--border-strong)', background: 'transparent', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)'}}>
            {loading ? '…' : '↻'}
          </button>
        </div>
        {loadErr && <ActionBanner message={loadErr} ok={false} onDismiss={() => setLoadErr('')} />}
        <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
          {phases.map(p => (
            <div key={p.id} style={{ display: 'flex', alignItems: 'flex-start', gap: 'var(--space-12)', padding: '10px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border)' }}>
              <div style={{ width: 28, height: 28, borderRadius: '50%', background: 'var(--accent-soft)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)', fontWeight: 800, color: 'var(--link)', flexShrink: 0 }}>
                {p.id}
              </div>
              <div>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{p.name}</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>{p.desc}</div>
              </div>
            </div>
          ))}
        </div>
        {status && (
          <div style={{ marginTop: 'var(--space-16)', display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-8)' }}>
            {Object.entries(status as Record<string, unknown>).filter(([, v]) => typeof v !== 'object').map(([key, val]) => (
              <div key={key} style={{ background: 'var(--raised)', borderRadius: 6, padding: '8px 12px' }}>
                <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: 'var(--space-2)' }}>{key.replace(/_/g, ' ')}</div>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{String(val)}</div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      <SectionCard title="Gatekeeper Checks (11)" icon={<Shield size={18} aria-hidden />} accent="var(--gain)">
        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-12)' }}>
          Reference list of the checks the gatekeeper applies — all 11 must pass before any trade is
          executed, and failures are logged to the audit trail. This panel does not report live check
          state; see the engine status above.
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))', gap: 'var(--space-6)' }}>
          {gatekeeperChecks.map((check, i) => (
            <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', padding: '8px 12px', borderRadius: 6, background: 'var(--surface)', border: '1px solid var(--border)' }}>
              <span style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>•</span>
              <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>{check}</span>
            </div>
          ))}
        </div>
        <div style={{ marginTop: 'var(--space-12)', padding: '10px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border)' }}>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-6)' }}>Decision Outcomes</div>
          <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
            {['NO_SIGNAL', 'ML_FILTERED', 'RISK_BLOCKED', 'SIZING_REJECTED', 'EXECUTED', 'EXECUTION_ERROR'].map(o => (
              <span key={o} style={{ fontSize: 'var(--fs-label)', padding: '3px 8px', borderRadius: 4, background: 'var(--raised)', color: 'var(--text-dim)', fontFamily: 'monospace' }}>{o}</span>
            ))}
          </div>
        </div>
      </SectionCard>
    </>
  );
};

export default TradingEngineSection;

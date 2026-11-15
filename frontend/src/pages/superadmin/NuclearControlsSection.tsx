// superadmin/NuclearControlsSection.tsx
// Emergency halt, hedge activation, max-risk override, nuclear log
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, ActionBtn, KpiTile, ErrorState, LoadingRows,
  ConfirmDialog, Input,
} from './ui';
import { extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { AlertTriangle, BarChart3, CheckCircle2, ClipboardList, OctagonAlert, Shield, Zap } from 'lucide-react';
const fmtDate = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';

interface NuclearStatus {
  halted: boolean;
  halt_reason: string | null;
  halted_at: string | null;
  hedge_active: boolean;
  hedge_ratio: number;
  risk_override: boolean;
  max_risk_fraction: number;
  kill_switch_active: boolean;
}

interface NuclearLogEntry {
  action: string;
  reason?: string;
  actor: string;
  timestamp: string;
}

const ACTION_COLORS: Record<string, string> = {
  halt:             'var(--loss)',
  resume:           'var(--gain)',
  hedge_activate:   'var(--warn)',
  hedge_deactivate: 'var(--text-dim)',
  risk_override:    'var(--warn)',
};

const NuclearControlsSection: React.FC = () => {
  const [status, setStatus]     = useState<NuclearStatus | null>(null);
  const [log, setLog]           = useState<NuclearLogEntry[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [busy, setBusy]         = useState<string | null>(null);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [haltReason, setHaltReason] = useState('');
  const [hedgeRatio, setHedgeRatio] = useState('1.0');
  const [riskFraction, setRiskFraction] = useState('0.5');
  const [confirm, setConfirm]   = useState<{ action: string; label: string; message?: string; danger?: boolean } | null>(null);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const [sRes, lRes] = await Promise.all([
        superadminApi.nuclearStatus(),
        superadminApi.nuclearLog(),
      ]);
      if (!mountedRef.current) return;
      setStatus(sRes.data);
      setLog(lRes.data.log ?? lRes.data.entries ?? []);
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load nuclear status'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 15 s while the tab is active — live operational data.
  usePolling(load, 15_000);

  const act = async (action: string) => {
    // Validate BEFORE setBusy, so an early return cannot leave the button spinning.
    // The inputs carry min/max attributes, but those do not constrain a pasted or
    // programmatic value, and an empty field parses to NaN — which was previously
    // sent straight to the API.
    if (action === 'hedge_activate') {
      const ratio = parseFloat(hedgeRatio);
      if (!Number.isFinite(ratio) || ratio <= 0 || ratio > 1) {
        setMsgOk(false); setMsg('Hedge ratio must be between 0 and 1.'); setConfirm(null); return;
      }
    }
    if (action === 'risk_override') {
      const frac = parseFloat(riskFraction);
      if (!Number.isFinite(frac) || frac <= 0 || frac > 1) {
        setMsgOk(false); setMsg('Max risk fraction must be between 0 and 1.'); setConfirm(null); return;
      }
    }

    setBusy(action); setMsg('');
    try {
      if (action === 'halt') {
        await superadminApi.nuclearHalt(haltReason || 'Superadmin emergency halt');
        setMsgOk(true);
        setMsg('Emergency halt activated — all trading stopped');
      } else if (action === 'resume') {
        await superadminApi.nuclearResume();
        setMsgOk(true);
        setMsg('Trading resumed');
      } else if (action === 'hedge_activate') {
        await superadminApi.activateHedge({ hedge_ratio: parseFloat(hedgeRatio), instrument: 'XAUUSD' });
        setMsgOk(true);
        setMsg(`Hedge activated at ${hedgeRatio}x ratio`);
      } else if (action === 'hedge_deactivate') {
        await superadminApi.deactivateHedge();
        setMsgOk(true);
        setMsg('Hedge deactivated');
      } else if (action === 'risk_override') {
        await superadminApi.maxRiskOverride({ max_risk_fraction: parseFloat(riskFraction), reason: 'Superadmin override' });
        setMsgOk(true);
        setMsg(`Max risk set to ${(parseFloat(riskFraction) * 100).toFixed(0)}%`);
      }
      await load();
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, `Action "${action}" failed`));
    } finally { setBusy(null); setConfirm(null); }
  };

  if (loading) return <LoadingRows rows={6} />;
  if (error)   return <ErrorState message={error} onRetry={load} />;

  const halted = status?.halted || status?.kill_switch_active;

  return (
    <>

      {confirm && (
        <ConfirmDialog
          title={confirm.label}
          message={confirm.message ?? (confirm.danger
            ? 'This will immediately halt ALL trading activity across the entire platform. Are you absolutely sure?'
            : 'Confirm this action?')}
          confirmLabel={confirm.label}
          danger={confirm.danger}
          onConfirm={() => act(confirm.action)}
          onCancel={() => setConfirm(null)}
        />
      )}

      <ActionBanner message={msg} ok={msgOk} onDismiss={() => setMsg('')} />

      {/* Status KPIs */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-14)', marginBottom: 'var(--space-20)' }}>
        <KpiTile label="Platform Status" value={halted ? 'HALTED' : 'RUNNING'} icon={halted ? <OctagonAlert size={18} aria-hidden /> : <CheckCircle2 size={18} aria-hidden />} accent={halted ? 'var(--loss)' : 'var(--gain)'} />
        <KpiTile label="Kill Switch" value={status?.kill_switch_active ? 'ACTIVE' : 'INACTIVE'} icon={<Zap size={18} aria-hidden />} accent={status?.kill_switch_active ? 'var(--loss)' : 'var(--gain)'} />
        <KpiTile label="Hedge" value={status?.hedge_active ? `${((status.hedge_ratio ?? 0) * 100).toFixed(0)}%` : 'OFF'} icon={<Shield size={18} aria-hidden />} accent={status?.hedge_active ? 'var(--warn)' : 'var(--text-dim)'} />
        <KpiTile label="Risk Override" value={status?.risk_override ? `${((status.max_risk_fraction ?? 1) * 100).toFixed(0)}%` : 'NORMAL'} icon={<AlertTriangle size={18} aria-hidden />} accent={status?.risk_override ? 'var(--degraded)' : 'var(--text-dim)'} />
      </div>

      {/* Emergency Halt */}
      <SectionCard title="Emergency Halt" icon={<OctagonAlert size={18} aria-hidden />} accent="var(--loss)"
        subtitle={halted ? `Halted: ${status?.halt_reason ?? 'unknown reason'}` : 'Immediately stops all trading platform-wide'}>
        <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ flex: 1, minWidth: 240 }}>
            <Input
              label="Halt reason"
              placeholder="e.g. Market circuit breaker, regulatory order…"
              value={haltReason}
              onChange={e => setHaltReason(e.target.value)}
              disabled={!!halted}
            />
          </div>
          {!halted ? (
            <ActionBtn
              label="EMERGENCY HALT"
              onClick={() => setConfirm({ action: 'halt', label: 'EMERGENCY HALT', danger: true })}
              loading={busy === 'halt'}
              accent="var(--loss)"
              style={{ minWidth: 160, fontWeight: 800, letterSpacing: '0.05em' }}
            />
          ) : (
            <ActionBtn
              label="Resume Trading"
              onClick={() => setConfirm({ action: 'resume', label: 'Resume Trading' })}
              loading={busy === 'resume'}
              accent="var(--gain)"
              style={{ minWidth: 160 }}
            />
          )}
        </div>
        {halted && status?.halted_at && (
          <div style={{ marginTop: 'var(--space-12)', fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>
            Halted at {fmtDate(status.halted_at)} — reason: {status.halt_reason ?? 'not specified'}
          </div>
        )}
      </SectionCard>

      {/* Hedge Activation */}
      <SectionCard title="Emergency Hedge" icon={<Shield size={18} aria-hidden />} accent="var(--warn)"
        subtitle="Activate a counter-position hedge to neutralise open exposure">
        <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ width: 160 }}>
            <Input
              label="Hedge ratio (0–1)"
              type="number"
              min="0" max="1" step="0.1"
              value={hedgeRatio}
              onChange={e => setHedgeRatio(e.target.value)}
              disabled={!!status?.hedge_active}
            />
          </div>
          {!status?.hedge_active ? (
            <ActionBtn
              label="Activate Hedge"
              onClick={() => setConfirm({
                action: 'hedge_activate',
                label: `Activate ${hedgeRatio}x hedge`,
                message: `This opens counter-positions in XAUUSD across the platform at a ${hedgeRatio}x ratio.`,
              })}
              loading={busy === 'hedge_activate'}
              accent="var(--warn)"
            />
          ) : (
            <ActionBtn
              label="Deactivate Hedge"
              onClick={() => setConfirm({
                action: 'hedge_deactivate',
                label: 'Deactivate hedge',
                // Closing the hedge re-exposes every open position — arguably as
                // consequential as the halt, and it was one unguarded click.
                message: 'This closes the hedge. Every open position is immediately re-exposed to market risk.',
                danger: true,
              })}
              loading={busy === 'hedge_deactivate'}
              accent="var(--text-dim)"
            />
          )}
        </div>
      </SectionCard>

      {/* Max Risk Override */}
      <SectionCard title="Max Risk Override" icon={<AlertTriangle size={18} aria-hidden />} accent="var(--warn)"
        subtitle="Override the platform-wide maximum risk fraction for all new positions">
        <div style={{ display: 'flex', gap: 'var(--space-12)', alignItems: 'flex-end', flexWrap: 'wrap' }}>
          <div style={{ width: 200 }}>
            <Input
              label="Max risk fraction (0–1)"
              type="number"
              min="0" max="1" step="0.05"
              value={riskFraction}
              onChange={e => setRiskFraction(e.target.value)}
            />
          </div>
          <ActionBtn
            label="Apply Override"
            onClick={() => setConfirm({
              action: 'risk_override',
              label: `Set max risk to ${(parseFloat(riskFraction) * 100 || 0).toFixed(0)}%`,
              message: `This changes the maximum risk fraction for ALL new positions platform-wide.`,
              danger: parseFloat(riskFraction) > 0.5,
            })}
            loading={busy === 'risk_override'}
            accent="var(--warn)"
          />
        </div>
        {status?.risk_override && (
          <div style={{ marginTop: 'var(--space-10)', fontSize: 'var(--fs-body)', color: 'var(--warn)' }}>
            Active override: max risk = {((status.max_risk_fraction ?? 1) * 100).toFixed(0)}%
          </div>
        )}
      </SectionCard>

      {/* Nuclear Log */}
      <SectionCard title="Nuclear Action Log" icon={<ClipboardList size={18} aria-hidden />} accent="var(--text-muted)"
        subtitle="Immutable log of all emergency actions">
        {log.length === 0 ? (
          <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 'var(--space-24)' }}>No nuclear actions recorded</div>
        ) : (
          <div>
            {log.slice(0, 50).map((entry, i) => (
              <div key={i} style={{
                display: 'flex', alignItems: 'flex-start', gap: 'var(--space-12)',
                padding: '10px 0', borderBottom: '1px solid var(--hairline)',
              }}>
                <div style={{
                  width: 8, height: 8, borderRadius: '50%', marginTop: 'var(--space-5)', flexShrink: 0,
                  background: ACTION_COLORS[entry.action] ?? 'var(--text-muted)',
                }} />
                <div style={{ flex: 1 }}>
                  <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
                    <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: ACTION_COLORS[entry.action] ?? 'var(--text-dim)', textTransform: 'uppercase' }}>
                      {entry.action.replace(/_/g, ' ')}
                    </span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>{entry.actor}</span>
                  </div>
                  {entry.reason && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-2)' }}>{entry.reason}</div>}
                </div>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', flexShrink: 0 }}>{fmtDate(entry.timestamp)}</div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>

      {/* ── Prop Firm Breach Tracker ── */}
      <PropFirmBreachPanel />
    </>
  );
};

// ── Prop Firm Breach Tracker Panel ────────────────────────────────────────────

const PropFirmBreachPanel: React.FC = () => {
  const [breaches, setBreaches] = useState<Array<Record<string, unknown>>>([]);
  const [drawdown, setDrawdown] = useState<Record<string, unknown> | null>(null);
  const [loading, setLoading]   = useState(false);
  // "No breaches" and "we could not check" are different answers, and only one of
  // them means it is safe to look away. This panel asserted the first when the
  // fetch failed.
  const [loadErr, setLoadErr]   = useState('');

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [b, d] = await Promise.allSettled([
        superadminApi.propBreaches(),
        superadminApi.drawdownStats(),
      ]);
      if (!mountedRef.current) return;
      // Promise.allSettled never rejects, so the outer catch only fires on a real
      // bug — the per-promise rejections were dropped silently, which is what made
      // a failed breach fetch render as "no breaches".
      if (b.status === 'fulfilled') {
        setBreaches(b.value.data.breaches ?? b.value.data ?? []);
        setLoadErr('');
      } else {
        setLoadErr('Breach data unavailable — this list may be incomplete.');
      }
      if (d.status === 'fulfilled') setDrawdown(d.value.data);
    } catch (err) {
      if (!mountedRef.current) return;
      setLoadErr(extractApiError(err, 'Breach data unavailable — this list may be incomplete.'));
    }
    finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  const severityColor = (s: string) =>
    s === 'disqualified' ? 'var(--loss)' : s === 'breach' ? 'var(--loss)' : 'var(--warn)';

  return (
    <SectionCard title="Prop Firm Breach Tracker" icon={<BarChart3 size={18} aria-hidden />} accent="var(--warn)">
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-16)' }}>
        <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Real-time prop firm rule violation monitoring</div>
        <button onClick={load} disabled={loading} style={{ padding: '4px 10px', borderRadius: 6, border: '1px solid var(--border-strong)', background: 'transparent', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)'}}>
          {loading ? '…' : '↻'}
        </button>
      </div>

      {drawdown && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(150px, 1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-16)' }}>
          {[
            { label: 'Current DD', value: `${Number(drawdown.current_drawdown_pct ?? 0).toFixed(2)}%`, color: Number(drawdown.current_drawdown_pct ?? 0) > 5 ? 'var(--loss)' : 'var(--gain)' },
            { label: 'Max DD', value: `${Number(drawdown.max_drawdown_pct ?? 0).toFixed(2)}%`, color: 'var(--warn)' },
            { label: 'Accounts in DD', value: String(drawdown.accounts_in_drawdown ?? 0), color: 'var(--text-muted)' },
            { label: 'Near Limit', value: String(drawdown.accounts_near_limit ?? 0), color: 'var(--loss)' },
          ].map(m => (
            <div key={m.label} style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 14px', textAlign: 'center' }}>
              <div style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: m.color }}>{m.value}</div>
              <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 'var(--space-2)', textTransform: 'uppercase' }}>{m.label}</div>
            </div>
          ))}
        </div>
      )}

      {loadErr && (
        <div style={{
          background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', border: '1px solid var(--loss)', borderRadius: 8,
          padding: '10px 14px', marginBottom: 'var(--space-12)', fontSize: 'var(--fs-body)', color: 'var(--loss)',
        }} role="alert">
          <AlertTriangle size="1em" aria-hidden /> {loadErr}
        </div>
      )}

      {breaches.length === 0 && !loading && !loadErr && (
        <div style={{ textAlign: 'center', color: 'var(--text-faint)', fontSize: 'var(--fs-body)', padding: '16px 0' }}>
          <CheckCircle2 size="1em" aria-hidden /> No active prop firm breaches detected
        </div>
      )}

      {breaches.map((b, i) => (
        <div key={i} style={{
          padding: '12px 14px', borderRadius: 8, marginBottom: 'var(--space-6)',
          background: 'color-mix(in srgb, var(--loss) 1%, var(--bg))', border: `1px solid ${severityColor(String(b.severity ?? ''))}44`,
        }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <div>
              <span style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{String(b.username ?? b.user_id ?? '')}</span>
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginLeft: 'var(--space-8)' }}>{String(b.breach_type ?? '').replace(/_/g, ' ')}</span>
            </div>
            <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: severityColor(String(b.severity ?? '')), textTransform: 'uppercase' }}>
              {String(b.severity ?? '')}
            </span>
          </div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-4)' }}>
            Threshold: {String(b.threshold ?? '')} | Actual: {String(b.actual_value ?? '')}
          </div>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-2)' }}>{String(b.detected_at ?? '')}</div>
        </div>
      ))}

      {/* Prop firm modes info */}
      <div style={{ marginTop: 'var(--space-16)', padding: '12px 14px', borderRadius: 8, background: 'var(--surface)', border: '1px solid var(--border)' }}>
        <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-8)' }}>Supported Prop Firm Modes</div>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-6)' }}>
          {[
            { name: 'FTMO Standard', dd: '10%', daily: '5%', target: '10%' },
            { name: 'FTMO Aggressive', dd: '20%', daily: '10%', target: '10%' },
            { name: 'Goat Funded Standard', dd: '10%', daily: '5%', target: '8%' },
            { name: 'Goat Funded Swing', dd: '15%', daily: '—', target: '8%' },
          ].map(f => (
            <div key={f.name} style={{ padding: '8px 10px', borderRadius: 6, background: 'var(--raised)' }}>
              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>{f.name}</div>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>DD: {f.dd} | Daily: {f.daily} | Target: {f.target}</div>
            </div>
          ))}
        </div>
      </div>
    </SectionCard>
  );
};

export default NuclearControlsSection;

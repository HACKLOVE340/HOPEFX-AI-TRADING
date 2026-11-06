// superadmin/FeatureFlagsSection.tsx — global feature flags + per-user overrides
import React, { useEffect, useState, useCallback, useRef } from 'react';
import { superadminApi } from '../../hooks/useApi';
import { usePolling } from '../../hooks/usePolling';
import {
  SectionCard, ActionBtn, Input,
  ErrorState, LoadingRows,
} from './ui';
import type { FeatureFlag } from './types';
import { asArray, extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { Flag, RefreshCw, User } from 'lucide-react';

interface UserOverride { flag: string; enabled: boolean }

const FeatureFlagsSection: React.FC = () => {
  const [flags, setFlags]       = useState<FeatureFlag[]>([]);
  const [loading, setLoading]   = useState(true);
  const [error, setError]       = useState('');
  const [busy, setBusy]         = useState<string | null>(null);
  const [msg, setMsg]           = useState('');
  const [msgOk, setMsgOk] = useState(true);
  const [userIdInput, setUserIdInput] = useState('');
  const [userOverrides, setUserOverrides] = useState<UserOverride[]>([]);
  const [overrideLoading, setOverrideLoading] = useState(false);
  const [overrideMsg, setOverrideMsg] = useState('');
  const [overrideMsgOk, setOverrideMsgOk] = useState(true);

  const mountedRef = useRef(true);
  useEffect(() => { mountedRef.current = true; return () => { mountedRef.current = false; }; }, []);

  const load = useCallback(async () => {
    setLoading(true); setError('');
    try {
      const res = await superadminApi.featureFlags();
      if (!mountedRef.current) return;
      setFlags(asArray(res.data, 'flags'));
    } catch (e: unknown) {
      if (!mountedRef.current) return;
      setError(extractApiError(e, 'Failed to load feature flags'));
    } finally { if (mountedRef.current) setLoading(false); }
  }, []);

  useEffect(() => { load(); }, [load]);
  // Refresh every 60 s — compliance and financial data is not real-time.
  usePolling(load, 60_000);

  const toggleFlag = async (name: string, enabled: boolean) => {
    setBusy(name); setMsg('');
    try {
      await superadminApi.setFeatureFlag(name, enabled);
      setFlags(prev => prev.map(f => f.name === name ? { ...f, enabled } : f));
      setMsgOk(true);
      setMsg(`Flag "${name}" ${enabled ? 'enabled' : 'disabled'}`);
    } catch (e: unknown) {
      setMsgOk(false);
      setMsg(extractApiError(e, 'Toggle failed'));
    } finally { setBusy(null); }
  };

  const loadUserOverrides = async () => {
    if (!userIdInput.trim()) return;
    setOverrideLoading(true); setOverrideMsg('');
    try {
      const res = await superadminApi.userFlagOverrides(userIdInput.trim());
      setUserOverrides(asArray(res.data, 'overrides'));
    } catch (e: unknown) {
      setOverrideMsgOk(false);
      setOverrideMsg(extractApiError(e, 'Failed to load overrides'));
    } finally { setOverrideLoading(false); }
  };

  const setUserOverride = async (flag: string, enabled: boolean) => {
    setBusy(`user-${flag}`); setOverrideMsg('');
    try {
      await superadminApi.setUserFlagOverride(userIdInput.trim(), flag, enabled);
      setUserOverrides(prev => {
        const exists = prev.find(o => o.flag === flag);
        if (exists) return prev.map(o => o.flag === flag ? { ...o, enabled } : o);
        return [...prev, { flag, enabled }];
      });
      setOverrideMsgOk(true);
      setOverrideMsg(`Override for "${flag}" set to ${enabled ? 'enabled' : 'disabled'}`);
    } catch (e: unknown) {
      setOverrideMsgOk(false);
      setOverrideMsg(extractApiError(e, 'Override failed'));
    } finally { setBusy(null); }
  };

  if (loading) return <><LoadingRows rows={8} /></>;
  if (error)   return <><ErrorState message={error} onRetry={load} /></>;

  const enabledCount  = flags.filter(f => f.enabled).length;
  const disabledCount = flags.length - enabledCount;

  return (
    <div style={{ animation: 'sa-fadein 0.2s ease' }}>


      {/* Summary */}
      <div style={{ display: 'flex', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
        {[
          { label: 'Total Flags',  value: flags.length,   color: 'var(--link)' },
          { label: 'Enabled',      value: enabledCount,   color: 'var(--gain)' },
          { label: 'Disabled',     value: disabledCount,  color: 'var(--text-muted)' },
          { label: 'With Overrides', value: flags.filter(f => f.user_overrides > 0).length, color: 'var(--warn)' },
        ].map(s => (
          <div key={s.label} style={{
            flex: 1, background: 'var(--surface)', border: '1px solid var(--border)',
            borderTop: `3px solid ${s.color}`, borderRadius: 10, padding: '14px 16px',
          }}>
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em' }}>{s.label}</div>
            <div style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: s.color, marginTop: 'var(--space-4)' }}>{s.value}</div>
          </div>
        ))}
      </div>

      {/* Global flags */}
      <SectionCard title="Global Feature Flags" icon={<Flag size={18} aria-hidden />} accent='var(--link)'
        subtitle="Changes take effect immediately for all users"
        actions={<ActionBtn label="Refresh" onClick={load} icon={<RefreshCw size={18} aria-hidden />} size="sm" />}>
        {flags.map(flag => (
          <div key={flag.name} style={{
            display: 'flex', alignItems: 'center', justifyContent: 'space-between',
            padding: '12px 0', borderBottom: '1px solid var(--border)',
          }}>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{flag.name}</span>
                {flag.user_overrides > 0 && (
                  <span style={{
                    fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--warn)',
                    background: 'var(--raised)', border: '1px solid var(--warn)',
                    borderRadius: 4, padding: '1px 6px',
                  }}>
                    {flag.user_overrides} override{flag.user_overrides !== 1 ? 's' : ''}
                  </span>
                )}
                {flag.rollout_pct < 100 && flag.enabled && (
                  <span style={{
                    fontSize: 'var(--fs-micro)', fontWeight: 700, color: 'var(--link)',
                    background: 'var(--accent-soft)', border: '1px solid var(--focus)',
                    borderRadius: 4, padding: '1px 6px',
                  }}>
                    {flag.rollout_pct}% rollout
                  </span>
                )}
              </div>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-2)' }}>{flag.description}</div>
              <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 'var(--space-1)', fontFamily: 'monospace' }}>{flag.env_var}</div>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', marginLeft: 'var(--space-16)' }}>
              {busy === flag.name && (
                <div style={{ width: 14, height: 14, border: '2px solid var(--border-strong)', borderTopColor: 'var(--link)', borderRadius: '50%', animation: 'sa-spin 0.7s linear infinite' }} />
              )}
              <div
                role="switch"
                aria-checked={flag.enabled}
                aria-label={`Enable ${flag.name}`}
                tabIndex={0}
                onClick={() => !busy && toggleFlag(flag.name, !flag.enabled)}
                onKeyDown={e => !busy && (e.key === 'Enter' || e.key === ' ') && toggleFlag(flag.name, !flag.enabled)}
                style={{
                  width: 44, height: 24, borderRadius: 12, flexShrink: 0,
                  background: flag.enabled ? 'var(--gain)' : 'var(--border-strong)',
                  position: 'relative', cursor: busy ? 'not-allowed' : 'pointer',
                  transition: 'background 0.2s', opacity: busy === flag.name ? 0.5 : 1,
                }}
              >
                <div style={{
                  position: 'absolute', top: 2, width: 20, height: 20, borderRadius: '50%',
                  background: '#fff', transition: 'transform 0.2s',
                  transform: flag.enabled ? 'translateX(20px)' : 'translateX(2px)',
                  boxShadow: '0 1px 3px rgba(0,0,0,0.4)',
                }} />
              </div>
            </div>
          </div>
        ))}
        {flags.length === 0 && (
          <div style={{ textAlign: 'center', padding: 'var(--space-32)', color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No feature flags configured.</div>
        )}
        <ActionBanner message={msg} ok={msgOk} />
      </SectionCard>

      {/* Per-user overrides */}
      <SectionCard title="Per-User Flag Overrides" icon={<User size={18} aria-hidden />} accent="var(--warn)"
        subtitle="Override global flags for a specific user">
        <div style={{ display: 'flex', gap: 'var(--space-10)', marginBottom: 'var(--space-16)' }}>
          <Input
            placeholder="User ID or username…"
            value={userIdInput}
            onChange={e => setUserIdInput(e.target.value)}
            style={{ flex: 1 }}
          />
          <ActionBtn
            label={overrideLoading ? 'Loading…' : 'Load Overrides'}
            onClick={loadUserOverrides}
            variant="primary"
            loading={overrideLoading}
            disabled={!userIdInput.trim()}
          />
        </div>

        {userOverrides.length > 0 && (
          <div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-10)' }}>
              Overrides for user: <span style={{ color: 'var(--link)', fontWeight: 600 }}>{userIdInput}</span>
            </div>
            {flags.map(flag => {
              const override = userOverrides.find(o => o.flag === flag.name);
              const effectiveValue = override !== undefined ? override.enabled : flag.enabled;
              const hasOverride = override !== undefined;
              return (
                <div key={flag.name} style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  padding: '10px 0', borderBottom: '1px solid var(--border)',
                }}>
                  <div>
                    <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-strong)', fontWeight: 500 }}>{flag.name}</span>
                    {hasOverride && (
                      <span style={{ marginLeft: 'var(--space-8)', fontSize: 'var(--fs-micro)', color: 'var(--warn)', fontWeight: 700 }}>OVERRIDDEN</span>
                    )}
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
                      Global: {flag.enabled ? 'on' : 'off'} → User: {effectiveValue ? 'on' : 'off'}
                    </div>
                  </div>
                  <div
                    role="switch"
                    aria-checked={effectiveValue}
                    aria-label={`Override ${flag.name} for this user`}
                    tabIndex={0}
                    onClick={() => !busy && setUserOverride(flag.name, !effectiveValue)}
                    onKeyDown={e => !busy && (e.key === 'Enter' || e.key === ' ') && setUserOverride(flag.name, !effectiveValue)}
                    style={{
                      width: 44, height: 24, borderRadius: 12, flexShrink: 0,
                      background: effectiveValue ? 'var(--warn)' : 'var(--border-strong)',
                      position: 'relative', cursor: 'pointer', transition: 'background 0.2s',
                      opacity: busy === `user-${flag.name}` ? 0.5 : 1,
                    }}
                  >
                    <div style={{
                      position: 'absolute', top: 2, width: 20, height: 20, borderRadius: '50%',
                      background: '#fff', transition: 'transform 0.2s',
                      transform: effectiveValue ? 'translateX(20px)' : 'translateX(2px)',
                      boxShadow: '0 1px 3px rgba(0,0,0,0.4)',
                    }} />
                  </div>
                </div>
              );
            })}
          </div>
        )}

        <ActionBanner message={overrideMsg} ok={overrideMsgOk} />
      </SectionCard>
    </div>
  );
};

export default FeatureFlagsSection;

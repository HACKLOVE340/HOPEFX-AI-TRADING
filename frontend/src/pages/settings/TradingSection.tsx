// settings/TradingSection.tsx — Trading preferences, risk defaults, auto-trade
import React, { useState, useEffect, useCallback } from 'react';
import { api } from '../../hooks/useApi';
import { useStore } from '../../store';
import type { TradingPreferences } from './types';
import { mergeOverDefaults } from './types';
import { TIMEFRAMES } from './types';
import { useTradeableSymbols, toUnderscore } from '../../hooks/useTradeableSymbols';
import { Card, SectionHeader, Field, Input, Select, Toggle, Button, SaveBar } from './ui';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { AlertTriangle, TrendingUp } from 'lucide-react';
const DEFAULT: TradingPreferences = {
  default_symbol: 'XAU_USD',
  default_timeframe: '1h',
  default_lot_size: 0.01,
  max_risk_per_trade: 1.0,
  max_daily_drawdown: 5.0,
  auto_trade_enabled: false,
  kill_switch_enabled: false,
  slippage_tolerance: 3,
  default_leverage: 50,
};

const TradingSection: React.FC = () => {
  // Every traded instrument, in the settings vocabulary.
  const tradeable = useTradeableSymbols();
  const account = useStore((s) => s.account);
  const [form, setForm] = useState<TradingPreferences>(DEFAULT);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState('');
  const [loadFailed, setLoadFailed] = useState(false);
  const [killSwitchBusy, setKillSwitchBusy] = useState(false);
  const [killSwitchError, setKillSwitchError] = useState('');

  const load = useCallback(() => {
    setLoading(true);
    setLoadFailed(false);
    api.get<TradingPreferences>('/settings/trading')
      .then((r) => setForm(mergeOverDefaults(DEFAULT, r.data)))
      .catch((err: unknown) => {
        console.warn('[Settings/Trading] load:', err);
        // Never render DEFAULT as though it were saved configuration. These are
        // risk limits: a failed GET followed by any edit would save
        // max_risk_per_trade and max_daily_drawdown back to defaults, and report
        // the kill switch as off.
        setLoadFailed(true);
      })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(); }, [load]);

  const update = useCallback((patch: Partial<TradingPreferences>) =>
    setForm((prev) => ({ ...prev, ...patch })), []);

  const handleSave = async () => {
    setSaving(true);
    setError('');
    try {
      // The kill switch is deliberately NOT in this payload — it has its own
      // control below. Bulk-saving it meant a stale or defaulted value could
      // silently disengage the halt while the user was editing a lot size.
      const { kill_switch_enabled: _killSwitch, ...payload } = form;
      await api.post('/settings/trading', payload);
      setSaved(true);
      setTimeout(() => setSaved(false), 3000);
    } catch (err: unknown) {
      setError(extractApiError(err, 'Failed to save trading preferences.'));
    } finally {
      setSaving(false);
    }
  };

  /**
   * Engage the kill switch as its own explicit, immediate action.
   *
   * Not part of Save, and the engine call is no longer swallowed: this halts
   * live trading, so "it didn't work" has to reach whoever asked for it. Both
   * halting and resuming are administrator actions, so a non-admin gets a clear
   * message rather than a green tick over nothing.
   */
  const engageKillSwitch = async () => {
    if (!window.confirm(
      'Halt all automated trading now?\n\n' +
      'This engages the kill switch across the trading engine. ' +
      'Resuming requires an administrator.'
    )) return;

    setKillSwitchBusy(true);
    setKillSwitchError('');
    try {
      await api.post('/trading/emergency-stop');
      update({ kill_switch_enabled: true });
    } catch (err: unknown) {
      setKillSwitchError(extractApiError(
        err,
        'Could not halt trading — automated trading is still running. Contact an administrator.',
      ));
    } finally {
      setKillSwitchBusy(false);
    }
  };

  if (loading) return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 10, color: 'var(--text-muted)', padding: 20 }}>
      <div style={{ width: 18, height: 18, border: '2px solid var(--border-strong)', borderTopColor: 'var(--link)', borderRadius: '50%', animation: 'spin 0.7s linear infinite' }} />
      Loading trading preferences…
    </div>
  );

  // Refuse to render an editable form we could not populate — these are risk
  // limits, and defaults are indistinguishable from saved values.
  if (loadFailed) return (
    <div>
      <SectionHeader icon={<TrendingUp size={18} aria-hidden />} title="Trading Preferences" description="Default symbols, risk limits, and automation settings." />
      <ErrorBanner message="Couldn't load your trading preferences. Nothing has been changed — reload to try again." />
      <div style={{ marginTop: 14 }}>
        <Button variant="secondary" onClick={load}>Retry</Button>
      </div>
    </div>
  );

  return (
    <div>
      <SectionHeader icon={<TrendingUp size={18} aria-hidden />} title="Trading Preferences" description="Default symbols, risk limits, and automation settings." />

      {/* Account snapshot */}
      {account && (
        <div style={{
          display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))', gap: 12, marginBottom: 20,
        }}>
          {[
            { label: 'Balance', value: `$${account.balance?.toLocaleString(undefined, { minimumFractionDigits: 2 }) ?? '—'}` },
            { label: 'Equity', value: `$${account.equity?.toLocaleString(undefined, { minimumFractionDigits: 2 }) ?? '—'}` },
            { label: 'Daily P&L', value: `$${account.daily_pnl?.toFixed(2) ?? '—'}`, color: (account.daily_pnl ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' },
          ].map(({ label, value, color }) => (
            <div key={label} style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '12px 16px' }}>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 4 }}>{label}</div>
              <div style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: color ?? 'var(--text-strong)', fontFamily: 'JetBrains Mono, monospace' }}>{value}</div>
            </div>
          ))}
        </div>
      )}

      {/* Defaults */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 16 }}>Defaults</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
          <Field label="Default symbol">
            <Select
              value={form.default_symbol}
              onChange={(e) => update({ default_symbol: e.target.value })}
              options={tradeable.symbols.map((r) => ({ value: toUnderscore(r.pair), label: r.label }))}
            />
          </Field>
          <Field label="Default timeframe">
            <Select
              value={form.default_timeframe}
              onChange={(e) => update({ default_timeframe: e.target.value })}
              options={TIMEFRAMES.map((t) => ({ value: t, label: t }))}
            />
          </Field>
          <Field label="Default lot size">
            <Input
              type="number"
              min={0.001}
              max={100}
              step={0.001}
              value={form.default_lot_size}
              onChange={(e) => update({ default_lot_size: parseFloat(e.target.value) || 0.01 })}
            />
          </Field>
          <Field label="Default leverage">
            <Select
              value={String(form.default_leverage)}
              onChange={(e) => update({ default_leverage: parseInt(e.target.value) })}
              options={[1, 5, 10, 20, 30, 50, 100, 200, 500].map((l) => ({ value: String(l), label: `${l}:1` }))}
            />
          </Field>
        </div>
      </Card>

      {/* Risk limits */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 16 }}>Risk Limits</h3>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 16 }}>
          <Field label="Max risk per trade (%)" description="% of account balance risked per trade.">
            <Input
              type="number"
              min={0.1}
              max={10}
              step={0.1}
              value={form.max_risk_per_trade}
              onChange={(e) => update({ max_risk_per_trade: parseFloat(e.target.value) || 1 })}
            />
          </Field>
          <Field label="Max daily drawdown (%)" description="Auto-pause trading if daily loss exceeds this.">
            <Input
              type="number"
              min={1}
              max={50}
              step={0.5}
              value={form.max_daily_drawdown}
              onChange={(e) => update({ max_daily_drawdown: parseFloat(e.target.value) || 5 })}
            />
          </Field>
          <Field label="Slippage tolerance (pips)" description="Maximum acceptable slippage on order fill.">
            <Input
              type="number"
              min={0}
              max={50}
              step={1}
              value={form.slippage_tolerance}
              onChange={(e) => update({ slippage_tolerance: parseInt(e.target.value) || 3 })}
            />
          </Field>
        </div>

        {/* Risk bar visual */}
        <div style={{ marginTop: 16 }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 4 }}>
            <span>Risk per trade</span>
            <span style={{ color: form.max_risk_per_trade > 3 ? 'var(--warn)' : 'var(--gain)', fontWeight: 600 }}>
              {form.max_risk_per_trade}%
            </span>
          </div>
          <div style={{ height: 6, background: 'var(--surface)', borderRadius: 3, overflow: 'hidden' }}>
            <div style={{
              height: '100%', borderRadius: 3,
              width: `${Math.min(form.max_risk_per_trade * 10, 100)}%`,
              background: form.max_risk_per_trade > 3 ? 'var(--warn)' : 'var(--gain)',
              transition: 'width 0.3s, background 0.3s',
            }} />
          </div>
        </div>
      </Card>

      {/* Automation */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 8 }}>Automation</h3>
        <Toggle
          id="auto-trade"
          label="Auto-trade enabled"
          description="Allow the AI engine to place trades automatically based on signals."
          checked={form.auto_trade_enabled}
          onChange={(v) => update({ auto_trade_enabled: v })}
        />
        {/* Not a form field. This is engine state, applied immediately and
            reported from the server — never saved along with lot size. */}
        <div style={{ marginTop: 14 }}>
          <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)', marginBottom: 2 }}>Kill switch</div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 10 }}>
            Immediately halt all automated trading. Resuming requires an administrator.
          </div>
          {form.kill_switch_enabled ? (
            <div style={{
              padding: '10px 14px', background: 'var(--raised)',
              border: '1px solid var(--loss)', borderRadius: 8, fontSize: 'var(--fs-body)', color: 'var(--loss)',
            }}>
              <AlertTriangle size="1em" aria-hidden style={{ verticalAlign: '-2px' }} /> Kill switch is active. All automated trading is halted.
            </div>
          ) : (
            <Button variant="danger" onClick={engageKillSwitch} disabled={killSwitchBusy}>
              {killSwitchBusy ? 'Halting…' : 'Halt all automated trading'}
            </Button>
          )}
          {killSwitchError && (
            <div style={{ marginTop: 10 }}>
              <ErrorBanner message={killSwitchError} onDismiss={() => setKillSwitchError('')} />
            </div>
          )}
        </div>
      </Card>

      <SaveBar onSave={handleSave} saving={saving} saved={saved} error={error} />
    </div>
  );
};

export default TradingSection;

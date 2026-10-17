/**
 * Onboarding Wizard — 5-step guided setup.
 * Shown on first login, skip-able, resumable via localStorage.
 * Steps: broker → risk level → prop firm rules → first backtest → paper trading
 *
 * Post-onboarding destination is role-aware:
 *   superadmin → /superadmin
 *   admin      → /audit
 *   trader/user → /dashboard
 */

import React, { useState, useEffect } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { useStore } from '../store';
import { extractApiError } from '../lib/utils';
import type { UserRole } from '../store';
import { BarChart3, Check, Play, Shield, TrendingUp, X, Zap } from 'lucide-react';
import { PageReads } from '../components/system/PageReads';
function resolvePostOnboardingPath(role: UserRole | undefined): string {
  if (role === 'superadmin') return '/superadmin';
  if (role === 'admin') return '/audit';
  return '/dashboard';
}

const STORAGE_KEY = 'hopefx_onboarding_step';
const ANSWERS_KEY = 'hopefx_onboarding_answers';
const COMPLETE_KEY = 'hopefx_onboarding_complete';

/**
 * Read the saved step defensively.
 *
 * `parseInt(localStorage.getItem(...) ?? '0', 10)` returns NaN for anything
 * non-numeric, and `Math.min(NaN, 4)` is NaN — so every `step === n` check
 * failed and the wizard rendered a header, a progress bar and no step at all.
 * A returning user with a stale or corrupted key saw a blank page with no way
 * forward.
 */
function readSavedStep(maxIndex: number): number {
  const raw = Number.parseInt(localStorage.getItem(STORAGE_KEY) ?? '0', 10);
  if (!Number.isFinite(raw)) return 0;
  return Math.min(Math.max(raw, 0), maxIndex);
}

type Broker        = 'oanda' | 'alpaca' | 'paper';
type RiskLevel     = 'conservative' | 'moderate' | 'aggressive';
type PropFirmChoice = 'ftmo' | 'the5ers' | 'none';

interface WizardState {
  broker: Broker | null;
  riskLevel: RiskLevel | null;
  propFirm: PropFirmChoice | null;
  backtestDone: boolean;
  paperStarted: boolean;
}

const STEPS = [
  { icon: <Zap size={16} aria-hidden />, label: 'Connect Broker' },
  { icon: <Shield size={16} aria-hidden />, label: 'Risk Level' },
  { icon: <BarChart3 size={16} aria-hidden />, label: 'Prop Firm Rules' },
  { icon: <Play size={16} aria-hidden />, label: 'First Backtest' },
  { icon: <TrendingUp size={16} aria-hidden />, label: 'Paper Trading' },
];

// ── Step indicator ────────────────────────────────────────────────────────────

const StepIndicator: React.FC<{ current: number; total: number }> = ({ current, total }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: 4, marginBottom: 32 }}>
    {Array.from({ length: total }).map((_, i) => {
      const done   = i < current;
      const active = i === current;
      return (
        <React.Fragment key={i}>
          <div style={{
            width: 36, height: 36, borderRadius: '50%',
            display: 'flex', alignItems: 'center', justifyContent: 'center',
            fontSize: 'var(--fs-body)', fontWeight: 700,
            background: done ? 'var(--warn)' : active ? 'transparent' : 'transparent',
            border: `2px solid ${done ? 'var(--warn)' : active ? 'var(--warn)' : 'var(--border-strong)'}`,
            color: done ? 'var(--sunken)' : active ? 'var(--warn)' : 'var(--text-faint)',
            flexShrink: 0,
          }}>
            {done ? <Check size="1em" aria-hidden="true" /> : STEPS[i]?.icon ?? ''}
          </div>
          {i < total - 1 && (
            <div style={{ flex: 1, height: 2, background: i < current ? 'var(--warn)' : 'var(--surface-hover)' }} />
          )}
        </React.Fragment>
      );
    })}
  </div>
);

// ── Step 1: Broker ────────────────────────────────────────────────────────────

const Step1Broker: React.FC<{ state: WizardState; setState: (s: WizardState) => void }> = ({ state, setState }) => {
  const brokers: { id: Broker; name: string; desc: string }[] = [
    { id: 'oanda',  name: 'OANDA',         desc: 'Best for XAUUSD — free practice account, instant setup' },
    { id: 'alpaca', name: 'Alpaca',         desc: 'US stocks & crypto — commission-free paper trading' },
    { id: 'paper',  name: 'Paper Trading',  desc: 'No broker needed — simulated fills, zero risk' },
  ];
  return (
    <div>
      <h2 style={s.stepTitle}>Connect your broker</h2>
      <p style={s.stepSub}>Choose where HOPEFX will place trades. You can change this later.</p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {brokers.map((b) => (
          <button key={b.id} onClick={() => setState({ ...state, broker: b.id })}
            // F-35: the choice was drawn in CSS only, so nothing announced it and
            // no reader could tell a selected option from an unselected one.
            aria-pressed={state.broker === b.id}
            style={{
              ...s.optionBtn,
              border: `1px solid ${state.broker === b.id ? 'var(--warn)' : 'var(--border-strong)'}`,
              background: state.broker === b.id ? '#1c1a0a' : 'var(--raised)',
            }}>
            <div style={{ fontWeight: 600, color: 'var(--text-strong)', textAlign: 'left' }}>{b.name}</div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2, textAlign: 'left' }}>{b.desc}</div>
          </button>
        ))}
      </div>
      {state.broker === 'oanda' && (
        <div style={s.infoBox}>
          {/* This used to instruct users to add env vars to a .env file — a
              hosted customer has no filesystem and no such file. Credentials
              belong in Settings → Broker, which stores them per account. */}
          Connect your OANDA account under{' '}
          <Link to="/settings?tab=broker" style={{ color: 'var(--link)' }}>Settings → Broker</Link>.{' '}
          <a href="https://www.oanda.com/us-en/trading/accounts/open-account/" target="_blank" rel="noreferrer" style={{ color: 'var(--link)' }}>
            Get a free practice account →
          </a>
        </div>
      )}
      <div style={{ marginTop: 18 }}><PageReads testId="onboarding-reads" height={180} /></div>
    </div>
  );
};

// ── Step 2: Risk Level ────────────────────────────────────────────────────────

const Step2Risk: React.FC<{ state: WizardState; setState: (s: WizardState) => void }> = ({ state, setState }) => {
  const levels: { id: RiskLevel; name: string; desc: string; risk: string }[] = [
    { id: 'conservative', name: 'Conservative', desc: '0.5% risk per trade, max 2% daily loss', risk: '0.5%' },
    { id: 'moderate',     name: 'Moderate',     desc: '1% risk per trade, max 3% daily loss',   risk: '1%'   },
    { id: 'aggressive',   name: 'Aggressive',   desc: '2% risk per trade, max 5% daily loss',   risk: '2%'   },
  ];
  return (
    <div>
      <h2 style={s.stepTitle}>Set your risk level</h2>
      <p style={s.stepSub}>This controls position sizing and kill-switch thresholds.</p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {levels.map((l) => (
          <button key={l.id} onClick={() => setState({ ...state, riskLevel: l.id })}
            style={{
              ...s.optionBtn,
              border: `1px solid ${state.riskLevel === l.id ? 'var(--warn)' : 'var(--border-strong)'}`,
              background: state.riskLevel === l.id ? '#1c1a0a' : 'var(--raised)',
            }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span style={{ fontWeight: 600, color: 'var(--text-strong)' }}>{l.name}</span>
              <span style={{ fontSize: 'var(--fs-body)', color: 'var(--warn)', fontWeight: 700 }}>{l.risk} / trade</span>
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2, textAlign: 'left' }}>{l.desc}</div>
          </button>
        ))}
      </div>
    </div>
  );
};

// ── Step 3: Prop Firm ─────────────────────────────────────────────────────────

const Step3PropFirm: React.FC<{ state: WizardState; setState: (s: WizardState) => void }> = ({ state, setState }) => {
  const firms: { id: PropFirmChoice; name: string; desc: string }[] = [
    { id: 'ftmo',     name: 'FTMO',     desc: '5% daily loss, 10% max drawdown, 10% profit target' },
    { id: 'the5ers',  name: 'The5ers',  desc: '4% daily loss, 6% max drawdown, 8% profit target'  },
    { id: 'none',     name: 'No Prop Firm', desc: 'Personal account — custom risk rules'          },
  ];
  return (
    <div>
      <h2 style={s.stepTitle}>Prop firm rules</h2>
      {/* Was: "you can never accidentally breach them". Pre-trade limits reduce
          breaches; they cannot eliminate them — gaps, slippage and overnight
          moves all happen after the check. Promising the absolute on the
          prop-firm page is the worst place to overstate it. */}
      <p style={s.stepSub}>
        HOPEFX applies these limits to every order before it is placed, and halts trading when one is hit.
        Market gaps and slippage can still move an account beyond a limit after the fact.
      </p>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
        {firms.map((f) => (
          <button key={f.id} onClick={() => setState({ ...state, propFirm: f.id })}
            style={{
              ...s.optionBtn,
              border: `1px solid ${state.propFirm === f.id ? 'var(--warn)' : 'var(--border-strong)'}`,
              background: state.propFirm === f.id ? '#1c1a0a' : 'var(--raised)',
            }}>
            <div style={{ fontWeight: 600, color: 'var(--text-strong)', textAlign: 'left' }}>{f.name}</div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 2, textAlign: 'left' }}>{f.desc}</div>
          </button>
        ))}
      </div>
    </div>
  );
};

// ── Step 4: Backtest ──────────────────────────────────────────────────────────

const Step4Backtest: React.FC<{ state: WizardState; setState: (s: WizardState) => void }> = ({ state, setState }) => {
  const [running, setRunning]       = useState(false);
  const [result, setResult]         = useState<{ return_pct: number; trades: number; win_rate: number } | null>(null);
  const [backtestErr, setBacktestErr] = useState<string | null>(null);

  const runBacktest = async () => {
    setRunning(true);
    setBacktestErr(null);
    try {
      // The API requires explicit start_date/end_date (both `Field(...)` in
      // api/backtesting.py::BacktestRequest). This sent `period_days: 30`
      // instead, which the model does not declare, so every run 422'd with
      // "Field required" for both dates and the onboarding wizard could never
      // complete step 4. Derive the window here rather than inventing a
      // `period_days` the backend does not accept.
      const PERIOD_DAYS = 30;
      const end = new Date();
      const start = new Date(end.getTime() - PERIOD_DAYS * 24 * 60 * 60 * 1000);
      const isoDate = (d: Date) => d.toISOString().slice(0, 10);

      const res = await api.post<{ total_return?: number; total_trades?: number; win_rate?: number; metrics?: { total_return?: number; total_trades?: number; win_rate?: number } }>('/backtesting/run',
        {
          symbol: 'XAUUSD',
          strategy: 'ml_ensemble',
          start_date: isoDate(start),
          end_date: isoDate(end),
        }
      );
      const data = res.data;
      setResult({
        return_pct: data.total_return ?? data.metrics?.total_return ?? 0,
        trades:     data.total_trades ?? data.metrics?.total_trades ?? 0,
        win_rate:   data.win_rate ?? data.metrics?.win_rate ?? 0,
      });
      setState({ ...state, backtestDone: true });
    } catch (err: unknown) {
      setBacktestErr(extractApiError(err, 'Backtest failed. Ensure the backtesting API is running.'));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div>
      <h2 style={s.stepTitle}>Run your first backtest</h2>
      <p style={s.stepSub}>Test the ML ensemble strategy on 30 days of XAUUSD data.</p>
      {backtestErr && (
        <div style={s.errorBox}>{backtestErr}</div>
      )}
      {!result ? (
        <button onClick={runBacktest} disabled={running} style={{ ...s.primaryBtn, opacity: running ? 0.6 : 1 }}>
          {running ? '⟳ Running backtest…' : '▶ Run Backtest (XAUUSD, 30 days)'}
        </button>
      ) : (
        <div style={s.resultBox}>
          <div style={{ color: 'var(--gain)', fontWeight: 600, marginBottom: 12 }}><Check size="1em" aria-hidden /> Backtest complete</div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(160px,1fr))', gap: 12, textAlign: 'center' }}>
            <div>
              <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)' }}>{result.return_pct.toFixed(1)}%</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Return</div>
            </div>
            <div>
              <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)' }}>{result.trades}</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Trades</div>
            </div>
            <div>
              <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)' }}>{result.win_rate.toFixed(0)}%</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Win Rate</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

// ── Step 5: Paper Trading ─────────────────────────────────────────────────────

const Step5Paper: React.FC<{ state: WizardState; setState: (s: WizardState) => void }> = ({ state, setState }) => {
  const [starting, setStarting] = useState(false);
  const [paperErr, setPaperErr] = useState<string | null>(null);

  const startPaper = async () => {
    setStarting(true);
    setPaperErr(null);
    try {
      await api.post('/trading/paper/start');
      setState({ ...state, paperStarted: true });
    } catch (err: unknown) {
      setPaperErr(extractApiError(err, 'Failed to start paper trading. Ensure the trading API is running.'));
    } finally {
      setStarting(false);
    }
  };

  return (
    <div>
      <h2 style={s.stepTitle}>Start paper trading</h2>
      <p style={s.stepSub}>HOPEFX will begin generating AI signals and placing simulated orders. No real money at risk.</p>
      {paperErr && <div style={s.errorBox}>{paperErr}</div>}
      {!state.paperStarted ? (
        <button onClick={startPaper} disabled={starting}
          style={{ ...s.primaryBtn, background: 'var(--gain)', opacity: starting ? 0.6 : 1 }}>
          {starting ? '⟳ Starting…' : <><TrendingUp size="1em" aria-hidden="true" /> Launch Paper Trading</>}
        </button>
      ) : (
        <div style={{ ...s.resultBox, border: '1px solid var(--gain)', background: 'var(--gain)' }}>
          <div style={{ color: 'var(--gain)', fontWeight: 600 }}><Check size="1em" aria-hidden /> Paper trading active!</div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--gain)', marginTop: 4 }}>
            Head to the Dashboard to watch your first AI signals.
          </div>
        </div>
      )}
    </div>
  );
};

// ── Main wizard ───────────────────────────────────────────────────────────────

const Onboarding: React.FC = () => {
  const navigate  = useNavigate();
  const user      = useStore((s) => s.user);
  const [step, setStep] = useState(() => readSavedStep(STEPS.length - 1));
  // Answers are restored too. Only the step index was persisted, so resuming at
  // step 4 replayed a wizard whose earlier answers were all null — every
  // previously made choice appeared unmade, and canAdvance() blocked on steps
  // the user had already completed.
  const [state, setState] = useState<WizardState>(() => {
    const blank: WizardState = {
      broker: null, riskLevel: null, propFirm: null, backtestDone: false, paperStarted: false,
    };
    try {
      const raw = localStorage.getItem(ANSWERS_KEY);
      return raw ? { ...blank, ...(JSON.parse(raw) as Partial<WizardState>) } : blank;
    } catch {
      return blank;   // corrupt JSON must not blank the wizard either
    }
  });

  // Persist answers as they change, so a refresh mid-wizard loses nothing.
  useEffect(() => {
    try { localStorage.setItem(ANSWERS_KEY, JSON.stringify(state)); } catch { /* private mode */ }
  }, [state]);

  const destination = resolvePostOnboardingPath(user?.role);
  const saveStep = (n: number) => { setStep(n); localStorage.setItem(STORAGE_KEY, String(n)); };

  // Persist the chosen risk level into the user's trading preferences so the
  // onboarding selection actually takes effect (previously the wizard's choices
  // were discarded on finish). Merge into existing prefs to avoid clobbering
  // other settings; best-effort so completing onboarding is never blocked.
  const RISK_MAP: Record<RiskLevel, { max_risk_per_trade: number; max_daily_drawdown: number }> = {
    conservative: { max_risk_per_trade: 0.5, max_daily_drawdown: 2 },
    moderate:     { max_risk_per_trade: 1,   max_daily_drawdown: 3 },
    aggressive:   { max_risk_per_trade: 2,   max_daily_drawdown: 5 },
  };
  const persistOnboarding = async () => {
    if (!state.riskLevel) return;
    try {
      const cur = await api.get('/settings/trading').then((r) => r.data).catch(() => ({}));
      await api.post('/settings/trading', { ...(cur ?? {}), ...RISK_MAP[state.riskLevel] });
    } catch { /* non-fatal — never block completing onboarding */ }
  };

  // Persist best-effort in the background — never block navigation on it.
  /**
   * Completion is recorded under its own key.
   *
   * Both of these used to write the string 'done' into the STEP key, which the
   * next visit read back through parseInt — giving NaN, and a wizard where no
   * step matched and nothing rendered. So finishing onboarding was itself what
   * produced the blank page; it was the normal path, not a corrupted-storage
   * edge case. Nothing else in the app ever read that marker.
   */
  const markComplete = () => {
    try {
      localStorage.setItem(COMPLETE_KEY, new Date().toISOString());
      localStorage.removeItem(STORAGE_KEY);
      localStorage.removeItem(ANSWERS_KEY);
    } catch { /* private mode — navigation must still happen */ }
  };

  const finish = () => { void persistOnboarding(); markComplete(); navigate(destination); };
  const skip   = () => { markComplete(); navigate(destination); };

  const canAdvance = () => {
    if (step === 0) return state.broker !== null;
    if (step === 1) return state.riskLevel !== null;
    if (step === 2) return state.propFirm !== null;
    if (step === 3) return state.backtestDone;
    return true;
  };

  const stepProps = { state, setState };

  return (
    <div style={s.shell}>
      <div style={s.wizard}>
        {/* Header */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 24 }}>
          <div>
            <h1 style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--warn)', margin: '0 0 4px' }}>HOPEFX Setup</h1>
            <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', margin: 0 }}>Step {step + 1} of {STEPS.length}</p>
          </div>
          {/* F-35: "Skip" named no destination, and the destination is role-dependent
              (/superadmin for a superadmin, /dashboard otherwise). The label says
              which page this control opens. */}
          <button onClick={skip} style={s.skipBtn}>
            <X size="1em" aria-hidden /> Skip to {destination.replace(/^\//, '') || 'home'}
          </button>
        </div>

        <StepIndicator current={step} total={STEPS.length} />

        {/* Step content */}
        <div style={s.stepCard}>
          {step === 0 && <Step1Broker {...stepProps} />}
          {step === 1 && <Step2Risk {...stepProps} />}
          {step === 2 && <Step3PropFirm {...stepProps} />}
          {step === 3 && <Step4Backtest {...stepProps} />}
          {step === 4 && <Step5Paper {...stepProps} />}
        </div>

        {/* Navigation */}
        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 16 }}>
          <button onClick={() => saveStep(step - 1)} disabled={step === 0}
            style={{ ...s.navBtn, opacity: step === 0 ? 0.3 : 1 }}>
            ‹ Back
          </button>
          {step < STEPS.length - 1 ? (
            <button onClick={() => saveStep(step + 1)} disabled={!canAdvance()}
              style={{ ...s.nextBtn, opacity: !canAdvance() ? 0.4 : 1 }}>
              Next ›
            </button>
          ) : (
            <button onClick={finish} style={{ ...s.nextBtn, background: 'var(--gain)' }}>
              Go to Dashboard ›
            </button>
          )}
        </div>
      </div>
    </div>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  shell:      { minHeight: '100vh', background: 'var(--bg)', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 16 },
  wizard:     { width: '100%', maxWidth: 520 },
  stepCard:   { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 24, minHeight: 280 },
  stepTitle:  { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 8px' },
  stepSub:    { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: '0 0 20px' },
  optionBtn:  { width: '100%', background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px', cursor: 'pointer', transition: 'border-color 0.15s' },
  infoBox:    { background: 'var(--raised)', border: '1px solid var(--accent-edge)', borderRadius: 8, padding: '10px 14px', fontSize: 'var(--fs-body)', color: 'var(--focus)', marginTop: 12 },
  code:       { background: 'var(--raised)', borderRadius: 4, padding: '1px 5px', fontFamily: 'monospace', fontSize: 'var(--fs-body)'},
  primaryBtn: { width: '100%', background: 'var(--warn)', border: 'none', borderRadius: 8, color: 'var(--on-warn)', fontSize: 'var(--fs-value)', fontWeight: 700, cursor: 'pointer', padding: '14px 0' },
  resultBox:  { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: 16 },
  errorBox:   { background: 'rgb(var(--loss-rgb) / 0.10)', border: '1px solid var(--loss)', borderRadius: 6, padding: '8px 12px', fontSize: 'var(--fs-body)', color: 'var(--loss)', marginBottom: 12 },
  skipBtn:    { background: 'transparent', border: 'none', color: 'var(--text-faint)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '4px 8px' },
  navBtn:     { background: 'transparent', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '8px 12px' },
  nextBtn:    { background: 'var(--warn)', border: 'none', borderRadius: 8, color: 'var(--on-warn)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', padding: '10px 24px' },
};

export default Onboarding;

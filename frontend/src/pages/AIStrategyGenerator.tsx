/**
 * AI Strategy Generator — plain-English prompt → generated strategy code
 * → auto-backtest → deploy to paper trading.
 *
 * Wires to: POST /api/brain/generate-strategy
 *           POST /api/brain/deploy-strategy
 *           GET  /api/brain/health   (which model the chain would use)
 *
 * The model is whatever the gateway chain on AI Core resolves to — a hosted
 * vendor or a local Ollama model. A generation can take minutes (up to three
 * model calls), so the request is allowed that long and the page shows the
 * elapsed time. A strategy that was checked but not run (model-code execution
 * is off by default) or that missed its Sharpe target is still SHOWN, with
 * the server's notice, rather than reported as a failure.
 */

import { Check, ClipboardList, Hourglass, Rocket, TrendingUp } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Sparkles, Radar, FlaskConical, LineChart, Loader2,
   Activity,
} from 'lucide-react';
import { aiStrategyApi, llmApi } from '../hooks/useApi';
import { AlertTriangle } from 'lucide-react';
import { extractApiError } from '../lib/utils';
import { useConfirm } from '../components/ConfirmDialog';
import { useToast } from '../components/Toast';

// ── Types ─────────────────────────────────────────────────────────────────────

interface BacktestResult {
  total_return_pct: number;
  sharpe_ratio: number;
  max_drawdown_pct: number;
  win_rate: number;
  total_trades: number;
}

interface GenerateResponse {
  success: boolean;
  strategy_name: string;
  strategy_code: string;
  backtest: BacktestResult | null;
  iterations: number;
  error?: string;
  /** "executed" or "static_only" (checked, never run). */
  execution?: string | null;
  notice?: string | null;
  provider?: string | null;
  model?: string | null;
}

type Stage = 'idle' | 'generating' | 'done' | 'error';

interface StrategyRecord {
  strategy_id: string;
  strategy_name: string;
  symbol: string;
  timeframe: string;
  created_at: string;
  status: string;
  backtest?: BacktestResult | null;
}

// ── Helpers ───────────────────────────────────────────────────────────────────

const EXAMPLE_PROMPTS = [
  'Buy gold when RSI drops below 30 and DXY is falling. Exit when RSI crosses above 60.',
  'Trend-following strategy: enter long when 20 EMA crosses above 50 EMA on H1. Use 1.5% stop loss.',
  'Mean-reversion: sell when price is 2 standard deviations above the 20-period Bollinger Band.',
  'Momentum strategy: buy when MACD histogram turns positive and volume is above 20-period average.',
];

const fmt = (n: number, decimals = 2) => (Number.isFinite(n) ? n.toFixed(decimals) : '—');
const pct = (n: number) => (Number.isFinite(n) ? `${n >= 0 ? '+' : ''}${n.toFixed(2)}%` : '—');

// ── Component ─────────────────────────────────────────────────────────────────

const AIStrategyGenerator: React.FC = () => {
  const navigate = useNavigate();
  const confirm = useConfirm();
  const toast = useToast();

  const [prompt, setPrompt]         = useState('');
  const [symbol, setSymbol]         = useState('XAU_USD');
  const [timeframe, setTimeframe]   = useState('H1');
  const [stage, setStage]           = useState<Stage>('idle');
  const [result, setResult]         = useState<GenerateResponse | null>(null);
  const [deploying, setDeploying]   = useState(false);
  const [deployMsg, setDeployMsg]   = useState('');
  const [codeExpanded, setCodeExpanded] = useState(false);
  const [copied, setCopied]         = useState(false);
  const [history, setHistory]       = useState<StrategyRecord[]>([]);
  const [histLoading, setHistLoading] = useState(false);
  const [activeTab, setActiveTab]   = useState<'generate' | 'history'>('generate');
  const [llmStatus, setLlmStatus]   = useState<'checking' | 'ok' | 'unavailable'>('checking');
  const [llmBackend, setLlmBackend] = useState<string>('');
  const [llmModel, setLlmModel]     = useState<string>('');
  const [llmDetail, setLlmDetail]   = useState<string>('');
  const [elapsed, setElapsed]       = useState(0);

  // A generation can take minutes; a still spinner reads as a hang.
  useEffect(() => {
    if (stage !== 'generating') return undefined;
    setElapsed(0);
    const started = Date.now();
    const id = window.setInterval(() => setElapsed(Math.round((Date.now() - started) / 1000)), 1000);
    return () => window.clearInterval(id);
  }, [stage]);

  // Pre-flight LLM health check — shows a clear banner when no LLM is configured
  // instead of letting the user wait 3 minutes for a timeout.
  useEffect(() => {
    llmApi.health()
      .then((res) => {
        // GET /brain/health returns { available, backend, model, detail } — there
        // is no `status` field, so the old `status === 'ok'` check was always
        // false and the page was permanently stuck on "AI not configured".
        const d = res.data as { available?: boolean; backend?: string | null; model?: string | null; detail?: string | null };
        setLlmStatus(d?.available === true ? 'ok' : 'unavailable');
        setLlmBackend(d?.backend ?? '');
        setLlmModel(d?.model ?? '');
        setLlmDetail(d?.detail ?? '');
      })
      .catch(() => setLlmStatus('unavailable'));
  }, []);

  const loadHistory = useCallback(async () => {
    setHistLoading(true);
    try {
      const res = await aiStrategyApi.history({ limit: 20 });
      const d = res.data as { strategies?: StrategyRecord[] } | StrategyRecord[];
      setHistory(Array.isArray(d) ? d : (d.strategies ?? []));
    } catch { setHistory([]); }
    finally { setHistLoading(false); }
  }, []);

  useEffect(() => { loadHistory(); }, [loadHistory]);

  const handleGenerate = async () => {
    if (!prompt.trim()) return;
    setStage('generating');
    setResult(null);
    setDeployMsg('');

    try {
      const res = await aiStrategyApi.generate({ prompt, symbol, timeframe });
      const d = res.data as GenerateResponse;
      setResult(d);
      // Code is the deliverable. A best attempt that missed its Sharpe target
      // still has code worth showing; only "no code at all" is an error.
      setStage(d.success || d.strategy_code ? 'done' : 'error');
      if (d.strategy_code) loadHistory();
    } catch (err: unknown) {
      setResult({
        success: false,
        strategy_name: '',
        strategy_code: '',
        backtest: null,
        iterations: 0,
        // The server's reason (an admin gate, no model configured) — not
        // axios's "Request failed with status code 403".
        error: extractApiError(err, 'Strategy generation failed.'),
      });
      setStage('error');
    }
  };

  const handleDeploy = async () => {
    if (!result?.strategy_code) return;
    setDeploying(true);
    setDeployMsg('');

    try {
      const res = await aiStrategyApi.deploy({
        strategy_name: result.strategy_name,
        strategy_code: result.strategy_code,
        symbol,
        mode: 'paper',
      });
      // The server answers a refusal with HTTP 200 and `success: false`
      // (validation_failed, dry_run_failed, validated_not_activated), so a
      // resolved request is not a deployment. Show the server's own words.
      const body = (res?.data ?? {}) as { success?: boolean; message?: string };
      if (body.success === false) {
        setDeployMsg(`Deploy failed: ${body.message || 'the server refused the deployment'}`);
      } else {
        setDeployMsg(body.message || 'Strategy deployed to paper trading.');
        loadHistory();
      }
    } catch (err: unknown) {
      setDeployMsg(`Deploy failed: ${extractApiError(err, 'Unknown error')}`);
    } finally {
      setDeploying(false);
    }
  };

  const handleDeleteStrategy = async (strategyId: string) => {
    const ok = await confirm({
      title: 'Delete strategy?',
      description: 'This permanently removes the strategy and cannot be undone.',
      confirmLabel: 'Delete',
      variant: 'danger',
    });
    if (!ok) return;
    try {
      await aiStrategyApi.deleteStrategy(strategyId);
      setHistory(prev => prev.filter(s => s.strategy_id !== strategyId));
      toast.success('Strategy deleted.');
    } catch (e) {
      toast.error(extractApiError(e, 'Failed to delete strategy.'));
    }
  };

  return (
    <PageShell
      title="AI Strategy Generator"
      subtitle="Describe your trading idea in plain English. The AI generates Python strategy code, runs a backtest, and lets you deploy it to paper trading in one click."
      icon={Sparkles}
      width="standard"
      tabs={[
        { key: 'generate', label: 'Generate', icon: Sparkles },
        { key: 'history',  label: 'History',  icon: ClipboardList, badge: history.length || undefined },
      ]}
      activeTab={activeTab}
      related={[
        { to: '/backtest', label: 'Backtest', hint: 'Test the generated strategy', icon: FlaskConical },
        { to: '/intelligence', label: 'AI intelligence', hint: 'What the live model knows', icon: Sparkles },
        { to: '/ab-testing', label: 'A/B testing', hint: 'Run two strategies side by side', icon: Activity },
        { to: '/signals', label: 'Signal feed', hint: 'Signals the engine is publishing', icon: Radar },
        { to: '/walk-forward', label: 'Walk-forward', hint: 'Validate out of sample', icon: LineChart },
      ]}
      onTabChange={(k) => setActiveTab(k as typeof activeTab)}
      actions={
        <>
          <button onClick={() => navigate('/pattern-detector')}
            style={{ padding: '6px 13px', background: 'color-mix(in srgb, var(--warn) 12%, var(--surface))', border: '1px solid rgb(var(--warn-rgb) / 0.35)', borderRadius: 7, color: 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            Patterns
          </button>
          <button onClick={() => navigate('/ab-testing')}
            style={{ padding: '6px 13px', background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.35)', borderRadius: 7, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            A/B Test
          </button>
        </>
      }
    >
      {/* LLM health banner — shown while checking and when unavailable */}
      {llmStatus === 'checking' && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, padding: '10px 16px', marginBottom: 'var(--space-16)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
          Checking AI backend availability…
        </div>
      )}
      {llmStatus === 'unavailable' && (
        <div style={{ background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: '12px 16px', marginBottom: 'var(--space-16)', fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>
          <strong>AI backend not configured.</strong>{' '}
          {llmDetail
            ? <span>{llmDetail}</span>
            : <>Set <code>ANTHROPIC_API_KEY</code>, <code>OPENAI_API_KEY</code> or <code>GOOGLE_API_KEY</code>, or run a local model with Ollama (<code>LOCAL_MODEL_AUTOSTART=true</code>), to enable strategy generation.</>}
          {' '}Strategy generation will return an error until a model is available.
        </div>
      )}
      {llmStatus === 'ok' && llmBackend && (
        <div style={{ background: 'var(--gain)', border: '1px solid var(--gain)', borderRadius: 8, padding: '8px 16px', marginBottom: 'var(--space-16)', fontSize: 'var(--fs-body)', color: 'var(--on-gain)' }}>
          AI backend: <strong>{llmBackend}</strong>{llmModel ? ` · ${llmModel}` : ''} — ready
        </div>
      )}
      {/* ── History tab ── */}
      {activeTab === 'history' && (
        <div style={s.card}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-16)' }}>
            <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 }}>Strategy History</h3>
            <button onClick={loadHistory} disabled={histLoading} style={{ ...s.btn, width: 'auto', padding: '6px 14px', fontSize: 'var(--fs-body)'}}>
              {histLoading ? '⟳' : '↻'} Refresh
            </button>
          </div>
          {histLoading && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Loading…</div>}
          {!histLoading && history.length === 0 && (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', padding: 'var(--space-32)' }}>
              No strategies generated yet. Use the Generate tab to create your first strategy.
            </div>
          )}
          {history.map(str => (
            <div key={str.strategy_id} style={{ ...s.histRow }}>
              <div style={{ flex: 1 }}>
                <div style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-body)'}}>{str.strategy_name}</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>
                  {str.symbol} · {str.timeframe} · {new Date(str.created_at).toLocaleDateString()}
                </div>
                {str.backtest && (
                  <div style={{ display: 'flex', gap: 'var(--space-12)', marginTop: 'var(--space-6)' }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: (str.backtest.total_return_pct ?? 0) >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                      {pct(str.backtest.total_return_pct)} return
                    </span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>Sharpe {fmt(str.backtest.sharpe_ratio)}</span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>WR {fmt(str.backtest.win_rate, 0)}%</span>
                  </div>
                )}
              </div>
              <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
                <span style={{
                  fontSize: 'var(--fs-label)', padding: '2px 8px', borderRadius: 4,
                  background: str.status === 'active' ? 'var(--gain)' : 'var(--raised)',
                  color: str.status === 'active' ? 'var(--gain)' : 'var(--text-muted)',
                }}>
                  {str.status}
                </span>
                <button onClick={() => handleDeleteStrategy(str.strategy_id)} style={s.delBtn}>Delete</button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ── Generate tab ── */}
      {activeTab === 'generate' && (
      <>
      {/* Input panel */}
      <div style={s.card}>
        <div style={s.row}>
          <div style={{ flex: 1 }}>
            <label style={s.label}>Symbol</label>
            <select value={symbol} onChange={(e) => setSymbol(e.target.value)} style={s.select}>
              <option value="XAU_USD">XAUUSD (Gold)</option>
              <option value="EUR_USD">EURUSD</option>
              <option value="GBP_USD">GBPUSD</option>
              <option value="USD_JPY">USDJPY</option>
            </select>
          </div>
          <div style={{ flex: 1 }}>
            <label style={s.label}>Timeframe</label>
            <select value={timeframe} onChange={(e) => setTimeframe(e.target.value)} style={s.select}>
              <option value="M15">M15</option>
              <option value="H1">H1</option>
              <option value="H4">H4</option>
              <option value="D">Daily</option>
            </select>
          </div>
        </div>

        <label id="aistrategygenerator-describe-your-strategy-label" htmlFor="aistrategygenerator-describe-your-strategy" style={s.label}>Describe your strategy</label>
        <textarea id="aistrategygenerator-describe-your-strategy" aria-labelledby="aistrategygenerator-describe-your-strategy-label"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="e.g. Buy gold when RSI drops below 30 and DXY is falling..."
          style={s.textarea}
          rows={4}
        />

        {/* Example prompts */}
        <div style={s.examples}>
          <span style={s.examplesLabel}>Examples:</span>
          {EXAMPLE_PROMPTS.map((ex, i) => (
            <button key={i} onClick={() => setPrompt(ex)} style={s.exampleBtn}>
              {ex.slice(0, 55)}…
            </button>
          ))}
        </div>

        <button
          onClick={handleGenerate}
          disabled={!prompt.trim() || stage === 'generating'}
          style={{
            ...s.btn,
            opacity: !prompt.trim() || stage === 'generating' ? 0.5 : 1,
          }}
        >
          {stage === 'generating'
              ? <><Loader2 size={14} strokeWidth={2} aria-hidden className="animate-spin" /> {`Generating… ${elapsed}s`}</>
              : <><Sparkles size={14} strokeWidth={2} aria-hidden /> Generate strategy</>}
        </button>
      </div>

      {/* Results */}
      {result && (
        <div style={s.card}>
          {result.success || result.strategy_code ? (
            <>
              <div style={s.resultHeader}>
                <span style={s.strategyName}>{result.strategy_name}</span>
                {result.success
                  ? <span style={s.badge}><Check size="1em" aria-hidden /> Generated in {result.iterations} iteration{result.iterations !== 1 ? 's' : ''}</span>
                  : <span style={{ ...s.badge, background: 'var(--raised)', color: 'var(--warn)' }}><AlertTriangle size="1em" aria-hidden /> Best attempt of {result.iterations}</span>}
              </div>
              {(result.provider || result.model) && (
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginBottom: 'var(--sp-3)' }}>
                  {`Written by ${[result.provider, result.model].filter(Boolean).join(' · ')}`}
                </div>
              )}
              {result.notice && (
                <div role="status" style={{ border: '1px solid var(--warn)', borderRadius: 'var(--r-md)', padding: 'var(--sp-3)', marginBottom: 'var(--sp-4)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                  {result.notice}
                </div>
              )}

              {/* Backtest metrics */}
              {result.backtest && (
                <div style={s.metricsGrid}>
                  <MetricCard label="Total Return" value={pct(result.backtest.total_return_pct)} positive={result.backtest.total_return_pct >= 0} />
                  <MetricCard label="Sharpe Ratio" value={fmt(result.backtest.sharpe_ratio)} positive={result.backtest.sharpe_ratio >= 1} />
                  <MetricCard label="Max Drawdown" value={pct(result.backtest.max_drawdown_pct)} positive={false} />
                  <MetricCard label="Win Rate" value={`${fmt(result.backtest.win_rate)}%`} positive={result.backtest.win_rate >= 50} />
                  <MetricCard label="Total Trades" value={String(result.backtest.total_trades)} positive={result.backtest.total_trades > 0} />
                </div>
              )}

              {/* Generated code — collapsible with copy button */}
              <div style={{ marginBottom: 'var(--space-16)' }}>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-6)' }}>
                  <button
                    onClick={() => setCodeExpanded(v => !v)}
                    style={{ background: 'transparent', border: 'none', color: 'var(--link)', fontSize: 'var(--fs-body)', cursor: 'pointer', padding: 0, fontFamily: 'inherit', fontWeight: 600 }}
                  >
                    {codeExpanded ? '▼ Hide Python code' : '▶ Show generated Python code'}
                  </button>
                  <button
                    onClick={() => {
                      navigator.clipboard.writeText(result.strategy_code ?? '').then(() => {
                        setCopied(true);
                        setTimeout(() => setCopied(false), 2000);
                      }).catch(() => {});
                    }}
                    style={{
                      background: copied ? 'rgb(var(--gain-rgb) / 0.1)' : 'rgb(var(--link-rgb) / 0.1)',
                      border: `1px solid ${copied ? 'rgb(var(--gain-rgb) / 0.25)' : 'rgb(var(--info-rgb) / 0.25)'}`,
                      borderRadius: 5, color: copied ? 'var(--gain)' : 'var(--link)',
                      fontSize: 'var(--fs-label)', fontWeight: 700, cursor: 'pointer', padding: '3px 10px',
                      fontFamily: 'inherit', transition: 'all 0.2s',
                    }}
                  >
                    {copied ? <><Check size="1em" aria-hidden="true" /> Copied!</> : '⎘ Copy'}
                  </button>
                </div>
                {codeExpanded && (
                  <pre style={s.code}>{result.strategy_code}</pre>
                )}
              </div>

              {/* Deploy button + Walk-Forward link */}
              <div style={s.deployRow}>
                <button
                  onClick={handleDeploy}
                  disabled={deploying}
                  style={{ ...s.deployBtn, opacity: deploying ? 0.5 : 1 }}
                >
                  {deploying ? <><Hourglass size="1em" aria-hidden="true" /> Deploying…</> : <><Rocket size="1em" aria-hidden="true" /> Deploy to Paper Trading</>}
                </button>
                <button
                  onClick={() => navigate('/walk-forward')}
                  style={{
                    background: 'color-mix(in srgb, var(--ai-model) 10%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.3)',
                    borderRadius: 8, color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 600,
                    cursor: 'pointer', padding: '9px 16px', fontFamily: 'inherit',
                  }}
                  title="Validate this strategy with walk-forward testing"
                >
                  <TrendingUp size="1em" aria-hidden /> Walk-Forward Validate
                </button>
                {deployMsg && (
                  <span style={{ color: deployMsg.startsWith('Deploy failed') ? 'var(--loss)' : 'var(--gain)', fontSize: 'var(--fs-body)'}}>
                    {deployMsg}
                  </span>
                )}
              </div>
            </>
          ) : (
            <div style={s.errorBox}>
              <strong>Generation failed</strong>
              <p style={{ margin: '8px 0 0', color: 'var(--text-dim)' }}>{result.error}</p>
            </div>
          )}
        </div>
      )}
      </>
      )}
    </PageShell>
  );
};

// ── Sub-components ────────────────────────────────────────────────────────────

const MetricCard: React.FC<{ label: string; value: string; positive: boolean }> = ({ label, value, positive }) => (
  <div style={s.metricCard}>
    <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-4)' }}>{label}</div>
    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: positive ? 'var(--gain)' : 'var(--loss)' }}>{value}</div>

  </div>
);

// ── Styles ────────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page:          { padding: '24px', maxWidth: 900, margin: '0 auto' },
  header:        { marginBottom: 'var(--space-24)', display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: 'var(--space-16)' },
  title:         { fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', margin: '0 0 8px' },
  subtitle:      { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', margin: 0 },
  card:          { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 'var(--space-24)', marginBottom: 'var(--space-20)' },
  row:           { display: 'flex', gap: 'var(--space-16)', marginBottom: 'var(--space-16)' },
  label:         { display: 'block', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 'var(--space-6)', fontWeight: 500 },
  select:        { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '8px 12px', fontSize: 'var(--fs-body)'},
  textarea:      { width: '100%', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-strong)', padding: '10px 12px', fontSize: 'var(--fs-body)', resize: 'vertical', boxSizing: 'border-box', fontFamily: 'inherit' },
  examples:      { display: 'flex', flexDirection: 'column', gap: 'var(--space-6)', margin: '12px 0 16px' },
  examplesLabel: { fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginBottom: 'var(--space-4)' },
  exampleBtn:    { background: 'transparent', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-muted)', fontSize: 'var(--fs-body)', cursor: 'pointer', padding: '6px 10px', textAlign: 'left' },
  btn:           { background: 'var(--link)', border: 'none', borderRadius: 8, color: 'var(--accent-ink)', fontSize: 'var(--fs-value)', fontWeight: 600, cursor: 'pointer', padding: '12px 24px', width: '100%' },
  resultHeader:  { display: 'flex', alignItems: 'center', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' },
  strategyName:  { fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)' },
  badge:         { background: 'var(--gain)', color: 'var(--on-gain)', fontSize: 'var(--fs-body)', padding: '3px 10px', borderRadius: 20 },
  metricsGrid:   { display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' },
  metricCard:    { background: 'var(--surface)', border: '1px solid #1e3a5f', borderRadius: 8, padding: '12px 16px' },
  codeDetails:   { marginBottom: 'var(--space-20)' },
  codeSummary:   { cursor: 'pointer', color: 'var(--link)', fontSize: 'var(--fs-body)', padding: '8px 0' },
  code:          { background: 'var(--surface)', border: '1px solid #1e3a5f', borderRadius: 8, padding: 'var(--space-16)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', overflowX: 'auto', marginTop: 'var(--space-8)' },
  deployRow:     { display: 'flex', alignItems: 'center', gap: 'var(--space-16)' },
  deployBtn:     { background: 'var(--gain)', border: 'none', borderRadius: 8, color: 'var(--on-gain)', fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer', padding: '10px 20px' },
  errorBox:      { background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: 'var(--space-16)', color: 'var(--loss)' },
  tabBtn:        { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 8, color: 'var(--text-muted)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '8px 16px' },
  tabBtnActive:  { background: 'var(--accent-soft)', border: '1px solid var(--info)', color: 'var(--link)' },
  histRow:       { display: 'flex', alignItems: 'flex-start', gap: 'var(--space-12)', padding: '12px 0', borderBottom: '1px solid var(--border)' },
  delBtn:        { background: 'transparent', border: '1px solid var(--loss)', borderRadius: 6, color: 'var(--loss)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '4px 10px' },
};

export default AIStrategyGenerator;

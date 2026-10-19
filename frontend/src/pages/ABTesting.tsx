/**
 * Strategy A/B Testing (Task 42)
 * Run two strategies in parallel on paper, auto-select winner.
 */
import { PageShell } from '../components/system/PageShell';
import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { RelatedPages } from '../components';
import { BarChart3, Bot, FlaskConical, LineChart, Sparkles, TrendingUp } from 'lucide-react';
import { api } from '../hooks/useApi';
import { backtestApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';

interface ABResult {
  test_id: string;
  symbol: string;
  status: string;
  winner: string;
  p_value: number;
  significant: boolean;
  recommendation: string;
  strategy_a: StratResult;
  strategy_b: StratResult;
  created_at: string;
}

interface StratResult {
  strategy: string;
  final_equity: number;
  total_return: number;
  sharpe_ratio: number;
  max_drawdown: number;
  total_trades: number;
  win_rate: number;
}

interface RunOutcome {
  kind: 'success' | 'refusal' | 'error';
  message: string;
  code?: string;
  remedy: string[];
}

function runOutcome(error: unknown): RunOutcome {
  const response = (error as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = response?.data?.detail;
  const objectDetail = detail && typeof detail === 'object' ? detail as Record<string, unknown> : null;
  const message = typeof detail === 'string'
    ? detail
    : typeof objectDetail?.message === 'string'
      ? objectDetail.message
      : extractApiError(error, 'Failed to start A/B test. Check strategy names and try again.');
  const status = response?.status;
  return {
    kind: status === 401 || status === 403 || status === 404 || status === 409 || status === 422 || Boolean(objectDetail?.error)
      ? 'refusal'
      : 'error',
    message,
    code: typeof objectDetail?.error === 'string' ? objectDetail.error : undefined,
    remedy: Array.isArray(objectDetail?.remedy)
      ? objectDetail.remedy.filter((item): item is string => typeof item === 'string')
      : [],
  };
}

const MetricRow: React.FC<{ label: string; a: string; b: string; winner: string; stratA: string; stratB: string }> = ({
  label, a, b, winner, stratA, stratB,
}) => (
  <div style={{ display:'flex', gap:8, padding:'8px 0', borderBottom:'1px solid var(--hairline)', alignItems:'center' }}>
    <div style={{ width:140, fontSize: 'var(--fs-body)', color:'var(--text-muted)' }}>{label}</div>
    <div style={{ flex:1, textAlign:'center', fontSize: 'var(--fs-body)', fontWeight:600,
      color: winner === stratA ? 'var(--gain)' : 'var(--text-strong)' }}>{a}</div>
    <div style={{ flex:1, textAlign:'center', fontSize: 'var(--fs-body)', fontWeight:600,
      color: winner === stratB ? 'var(--gain)' : 'var(--text-strong)' }}>{b}</div>
  </div>
);

const ABTesting: React.FC = () => {
  const navigate = useNavigate();
  const [tests, setTests]       = useState<ABResult[]>([]);
  const [strategies, setStrategies] = useState<string[]>([]);
  const [strategiesLoading, setStrategiesLoading] = useState(true);
  const [strategiesError, setStrategiesError] = useState<string | null>(null);
  const [stratA, setStratA]     = useState('');
  const [stratB, setStratB]     = useState('');
  // The A/B symbol picker offers every traded symbol, not four of them.
  const tradeable = useTradeableSymbols();
  const [symbol, setSymbol]     = useState('');
  const [days, setDays]         = useState('30');
  const [running, setRunning]   = useState(false);
  const [loadingTests, setLoadingTests] = useState(true);
  const [runOutcomeState, setRunOutcome] = useState<RunOutcome | null>(null);
  const [loadErr, setLoadErr]   = useState<string | null>(null);
  const [selected, setSelected] = useState<ABResult | null>(null);

  const load = useCallback(async () => {
    setLoadErr(null);
    setLoadingTests(true);
    try {
      const res = await api.get('/advanced/ab-tests');
      setTests(res.data.tests || res.data || []);
    } catch (err) {
      setTests([]);
      setLoadErr(extractApiError(err, 'Failed to load test history. Ensure the API is running.'));
    } finally {
      setLoadingTests(false);
    }
  }, []);

  const loadStrategies = useCallback(async () => {
    setStrategiesLoading(true);
    setStrategiesError(null);
    try {
      const res = await backtestApi.strategies();
      const available = Array.isArray(res.data?.strategies) ? res.data.strategies.filter((item: unknown): item is string => typeof item === 'string') : [];
      setStrategies(available);
      setStratA((current) => available.includes(current) ? current : (available[0] ?? ''));
      setStratB((current) => available.includes(current) ? current : (available[1] ?? available[0] ?? ''));
    } catch (err) {
      setStrategiesError(extractApiError(err, 'Failed to load the available strategy registry.'));
      setStrategies([]);
    } finally {
      setStrategiesLoading(false);
    }
  }, []);

  useEffect(() => { void load(); void loadStrategies(); }, [load, loadStrategies]);

  useEffect(() => {
    const first = tradeable.symbols[0]?.pair;
    if (first && !tradeable.pairs.includes(symbol)) setSymbol(first);
  }, [tradeable.pairs, tradeable.symbols, symbol]);

  const run = async () => {
    setRunning(true);
    setRunOutcome(null);
    if (!stratA || !stratB) {
      setRunOutcome({ kind: 'refusal', message: 'Choose two strategies from the server registry before running a test.', remedy: [] });
      setRunning(false);
      return;
    }
    try {
      const res = await api.post('/advanced/ab-tests/run', {
        strategy_a: stratA, strategy_b: stratB,
        symbol, duration_days: parseInt(days) || 30,
      });
      setTests(prev => [res.data, ...prev]);
      setSelected(res.data);
      setRunOutcome({ kind: 'success', message: `A/B test ${res.data?.test_id ? `(${res.data.test_id}) ` : ''}completed.`, remedy: [] });
    } catch (err) {
      setRunOutcome(runOutcome(err));
    } finally {
      setRunning(false);
    }
  };

  const sel = selected || tests[0];

  return (
    <PageShell
      width="wide" title="Strategy A/B Testing"
      subtitle="Run two strategies in parallel on paper. Auto-select winner after N days."
      actions={<><div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button onClick={() => navigate('/ai-strategy')}
            style={{ padding: '7px 14px', background: 'rgba(6,182,212,0.12)', border: '1px solid rgba(6,182,212,0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            <Bot size="1em" aria-hidden style={{ verticalAlign: '-2px' }} /> AI Strategy
          </button>
          <button onClick={() => navigate('/walk-forward')}
            style={{ padding: '7px 14px', background: 'rgb(var(--ai-model-rgb) / 0.12)', border: '1px solid rgb(var(--ai-model-rgb) / 0.35)', borderRadius: 7, color: 'var(--text)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            <TrendingUp size="1em" aria-hidden style={{ verticalAlign: '-2px' }} /> Walk-Forward
          </button>
        </div></>}
    >


      <div style={s.grid}>
        {/* Config */}
        <div style={s.card}>
          <div style={s.cardTitle}>New Test</div>
          {strategiesError && <div style={s.errorBox}><div>{strategiesError}</div><button style={s.retryBtn} onClick={() => void loadStrategies()}>↻ Retry strategy registry</button></div>}
          {strategiesLoading && <div style={{ color: 'var(--text-muted)', marginBottom: 10 }}>Loading available strategies…</div>}
          <label style={s.label}>Strategy A</label>
          <select style={s.select} value={stratA} onChange={e => setStratA(e.target.value)}>
            {strategies.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <label style={s.label}>Strategy B</label>
          <select style={s.select} value={stratB} onChange={e => setStratB(e.target.value)}>
            {strategies.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <label style={s.label}>Symbol</label>
          <select style={s.select} value={symbol} onChange={e => setSymbol(e.target.value)}>
            {tradeable.pairs.map(s => <option key={s} value={s}>{s}</option>)}
          </select>
          <label id="abtesting-duration-days-label" htmlFor="abtesting-duration-days" style={s.label}>Duration (days)</label>
          <input id="abtesting-duration-days" aria-labelledby="abtesting-duration-days-label" style={s.input} type="number" value={days} onChange={e => setDays(e.target.value)} min="1" max="365" />
          <button style={{ ...s.btn, marginTop:16, opacity: running || strategiesLoading || strategies.length < 2 || !symbol ? 0.6 : 1 }} onClick={run} disabled={running || strategiesLoading || strategies.length < 2 || !symbol}>
            {running ? 'Running…' : 'Run A/B Test'}
          </button>
          {runOutcomeState && (
            <div style={{ ...s.errorBox, color: runOutcomeState.kind === 'success' ? 'var(--gain)' : 'var(--loss)', borderColor: runOutcomeState.kind === 'success' ? 'var(--gain)' : 'var(--loss)' }}>
              <strong>{runOutcomeState.kind === 'success' ? 'Run succeeded' : runOutcomeState.kind === 'refusal' ? 'Run refused' : 'Run failed'}</strong>
              <div>{runOutcomeState.message}</div>
              {runOutcomeState.code && <div style={{ fontSize: 'var(--fs-micro)', marginTop: 4 }}>Code: {runOutcomeState.code}</div>}
              {runOutcomeState.remedy.length > 0 && <ul style={{ margin: '6px 0 0 18px' }}>{runOutcomeState.remedy.map((item) => <li key={item}>{item}</li>)}</ul>}
              {runOutcomeState.kind === 'error' && <button style={s.retryBtn} onClick={() => void run()}>↻ Retry A/B test</button>}
            </div>
          )}
        </div>

        {/* Results */}
        {sel && (
          <div style={s.card}>
            <div style={s.cardTitle}>Results — {sel.symbol}</div>
            <div style={{ ...s.winnerBanner, border: `1px solid ${sel.significant ? 'var(--gain)' : 'var(--warn)'}` }}>
              <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-dim)' }}>Winner</div>
              <div style={{ fontSize: 'var(--fs-head)', fontWeight:800, color: sel.significant ? 'var(--gain)' : 'var(--warn)' }}>
                {sel.winner}
              </div>
              <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)' }}>
                p={Number.isFinite(sel.p_value) ? sel.p_value.toFixed(4) : '—'} · {sel.significant ? 'Statistically significant' : 'Not significant yet'}
              </div>
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-dim)', margin:'12px 0 4px' }}>{sel.recommendation}</div>
            <div style={{ display:'flex', gap:8, marginBottom:8 }}>
              <div style={{ flex:1, textAlign:'center', fontSize: 'var(--fs-body)', fontWeight:700, color:'var(--link)' }}>{sel.strategy_a.strategy}</div>
              <div style={{ width:140 }} />
              <div style={{ flex:1, textAlign:'center', fontSize: 'var(--fs-body)', fontWeight:700, color:'var(--ai-model)' }}>{sel.strategy_b.strategy}</div>
            </div>
            <MetricRow label="Total Return" a={`${sel.strategy_a.total_return}%`} b={`${sel.strategy_b.total_return}%`}
              winner={sel.winner} stratA={sel.strategy_a.strategy} stratB={sel.strategy_b.strategy} />
            <MetricRow label="Sharpe Ratio" a={Number.isFinite(sel.strategy_a.sharpe_ratio) ? sel.strategy_a.sharpe_ratio.toFixed(2) : '—'} b={Number.isFinite(sel.strategy_b.sharpe_ratio) ? sel.strategy_b.sharpe_ratio.toFixed(2) : '—'}
              winner={sel.winner} stratA={sel.strategy_a.strategy} stratB={sel.strategy_b.strategy} />
            <MetricRow label="Max Drawdown" a={`${sel.strategy_a.max_drawdown}%`} b={`${sel.strategy_b.max_drawdown}%`}
              winner={sel.winner} stratA={sel.strategy_a.strategy} stratB={sel.strategy_b.strategy} />
            <MetricRow label="Win Rate" a={`${sel.strategy_a.win_rate}%`} b={`${sel.strategy_b.win_rate}%`}
              winner={sel.winner} stratA={sel.strategy_a.strategy} stratB={sel.strategy_b.strategy} />
            <MetricRow label="Total Trades" a={String(sel.strategy_a.total_trades)} b={String(sel.strategy_b.total_trades)}
              winner={sel.winner} stratA={sel.strategy_a.strategy} stratB={sel.strategy_b.strategy} />
          </div>
        )}
        {!sel && !loadingTests && !loadErr && (
          <div style={s.card}>
            <div style={s.cardTitle}>Results</div>
            <div style={{ color: 'var(--text-muted)' }}>No A/B test result yet. Configure two registered strategies and run a test here.</div>
          </div>
        )}
      </div>

      {/* History */}
      {loadingTests && (
        <div style={{ ...s.card, textAlign: 'center', color: 'var(--text-muted)', padding: 24 }}>
          Loading test history…
        </div>
      )}
      {loadErr && (
        <div style={{ ...s.card }}>
          <div style={s.errorBox}>
            <div>{loadErr}</div>
            <button style={s.retryBtn} onClick={() => void load()}>↻ Retry test history</button>
          </div>
        </div>
      )}
      {!loadErr && !loadingTests && (
        <div style={s.card}>
          <div style={s.cardTitle}>Test History</div>
          {tests.length === 0 ? <div style={{ color: 'var(--text-muted)' }}>No A/B tests have been run yet.</div> : tests.map(t => (
            <div key={t.test_id} style={{ ...s.histRow, background: sel?.test_id === t.test_id ? 'var(--surface)' : 'transparent' }}
              onClick={() => setSelected(t)}>
              <span style={{ fontSize: 'var(--fs-body)'}}>{t.strategy_a.strategy} vs {t.strategy_b.strategy}</span>
              <span style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)' }}>{t.symbol}</span>
              <span style={{ fontSize: 'var(--fs-body)', color:'var(--gain)' }}>Winner: {t.winner}</span>
            </div>
          ))}
        </div>
      )}
      <RelatedPages
        links={[
          { to: '/ai-strategy', label: 'AI strategy', hint: 'Generate a challenger strategy', icon: Sparkles },
          { to: '/walk-forward', label: 'Walk-forward', hint: 'Out-of-sample validation', icon: LineChart },
          { to: '/backtest', label: 'Backtest', hint: 'Single-strategy run', icon: FlaskConical },
          { to: '/performance', label: 'Performance', hint: 'How the winner actually did', icon: BarChart3 },
        ]}
      />

    </PageShell>
  );
};

const s: Record<string, React.CSSProperties> = {
  page: { minHeight:'100vh', background:'var(--surface)', color:'var(--text-strong)', fontFamily:"'Inter',system-ui,sans-serif", padding:24 },
  header: { marginBottom:24, display:'flex', justifyContent:'space-between', alignItems:'flex-start', flexWrap:'wrap', gap:12 },
  title: { fontSize: 'var(--fs-hero)', fontWeight:700, margin:0 },
  subtitle: { fontSize: 'var(--fs-body)', color:'var(--text-dim)', marginTop:4 },
  grid: { display:'grid', gridTemplateColumns:'repeat(auto-fit,minmax(320px,1fr))', gap:20, marginBottom:20 },
  card: { background:'var(--raised)', borderRadius:12, padding:24, border:'1px solid var(--border-strong)', marginBottom:20 },
  cardTitle: { fontSize: 'var(--fs-body)', fontWeight:600, color:'var(--text-dim)', textTransform:'uppercase', letterSpacing:'0.05em', marginBottom:16 },
  label: { fontSize: 'var(--fs-body)', color:'var(--text-dim)', display:'block', marginBottom:6, marginTop:12 },
  select: { width:'100%', background:'var(--surface)', border:'1px solid var(--border-strong)', borderRadius:8, color:'var(--text-strong)', padding:'9px 12px', fontSize: 'var(--fs-body)', outline:'none' },
  input: { width:'100%', background:'var(--surface)', border:'1px solid var(--border-strong)', borderRadius:8, color:'var(--text-strong)', padding:'9px 12px', fontSize: 'var(--fs-body)', outline:'none', boxSizing:'border-box' },
  btn: { width:'100%', background:'var(--link)', border:'none', borderRadius:8, color:'var(--accent-ink)', padding:'10px', fontSize: 'var(--fs-body)', cursor:'pointer', fontWeight:600 },
  winnerBanner: { background:'color-mix(in srgb, var(--gain) 8%, var(--surface))', border:'1px solid var(--border-strong)', borderRadius:8, padding:'14px 16px', marginBottom:12 },
  histRow: { display:'flex', gap:16, alignItems:'center', padding:'10px 12px', borderRadius:6, cursor:'pointer', flexWrap:'wrap' },
  errorBox: {
    background:'rgb(var(--loss-rgb) / 0.10)', border:'1px solid var(--loss)', borderRadius:6,
    padding:'8px 12px', marginTop:12, fontSize: 'var(--fs-body)', color:'var(--loss)',
  },
  retryBtn: {
    background:'transparent', border:'1px solid currentColor', borderRadius:6,
    color:'inherit', padding:'5px 9px', marginTop:8, cursor:'pointer', fontSize:'var(--fs-micro)',
  },
};

export default ABTesting;

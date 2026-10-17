/**
 * Backtest — run a strategy over this deployment's own history.
 *
 * The route existed as an alias: `/backtest` redirected to `/ai-strategy`, while four
 * pages linked to it promising a run ("Test the generated strategy", "Single-strategy
 * run", "Test a research idea"). `/ai-strategy` generates a strategy and shows the
 * backtest the generator happened to run; it cannot run one. So asking for a backtest
 * returned you to the page you were on (F-39).
 *
 * What this page does instead, against the API that already existed:
 *   - lists the strategies the API can actually build (the old list advertised fourteen
 *     names and `POST /run` could construct none of them);
 *   - runs one over a date range on the deployment's own data;
 *   - renders the metrics the engine returned, with their units;
 *   - renders a refusal as a refusal: the message the backend sent, its remedies, and no
 *     zero-filled metric block standing in for a run that did not happen.
 *
 * Honest states, in the order they are reached: no strategies advertised → say so and
 * stop; nothing run yet → say that, with the form ready; refused → the reason and what
 * would fix it; completed → the numbers, and "0 trades" shown as 0 trades rather than as
 * a 0.00% return dressed up as performance.
 */

import { useCallback, useEffect, useState } from 'react'
import { Check, FlaskConical, Layers, Play, RefreshCw, X } from 'lucide-react'
import { PageShell } from '../components/system/PageShell'
import { PayloadWorkspace } from '../components/system/PayloadWorkspace'
import { useLiveBoard } from '../hub/spatial/liveBoard'
import { backtestApi, tradingApi } from '../hooks/useApi'
import type { MultiSymbolBacktestResponse, SymbolSpec } from '../hooks/useApi'
import { extractApiError } from '../lib/utils'
import { formatDate, formatNumber } from '../lib/locale'

interface BacktestMetrics {
  run_id: string
  strategy: string
  symbol: string
  start_date: string
  end_date: string
  initial_capital: number
  final_equity: number
  total_return_pct: number
  max_drawdown_pct: number
  sharpe_ratio: number
  total_trades: number
  win_rate_pct: number
  status: string
  error: string | null
  created_at: string
}

interface Refusal {
  message: string
  remedy: string[]
  code: string
}

const inputStyle: React.CSSProperties = {
  background: 'var(--raised)',
  border: '1px solid var(--border-strong)',
  borderRadius: 6,
  color: 'var(--text)',
  fontSize: 'var(--fs-body)',
  padding: '7px 10px',
  width: '100%',
}

const labelStyle: React.CSSProperties = {
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  display: 'block',
  marginBottom: 4,
}

function Metric({ label, value, unit, tone }: { label: string; value: string; unit: string; tone?: string }) {
  return (
    <div style={{ background: 'var(--raised)', border: '1px solid var(--border)', borderRadius: 8, padding: '10px 12px' }}>
      <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{label}</div>
      <div style={{ color: tone ?? 'var(--text)', fontSize: 'var(--fs-title)', fontVariantNumeric: 'tabular-nums' }}>
        {value}
      </div>
      <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>{unit}</div>
    </div>
  )
}

/** The page's three reads as one board. A component so the hook sits in a stable position. */
function Board() {
  const board = useLiveBoard({
    id: 'backtest',
    title: 'Backtest board',
    sources: [
      { id: 'runs', label: 'Run history', endpoint: '/api/backtesting/list' },
      { id: 'strategies', label: 'Strategies', endpoint: '/api/backtesting/strategies' },
      { id: 'universe', label: 'Symbol universe', endpoint: '/api/trading/symbols' },
    ],
  })
  return <div style={{ marginBottom: 18 }}><PayloadWorkspace config={board} testId="backtest-workspace" height={210} /></div>
}

export default function Backtest() {
  const [strategies, setStrategies] = useState<string[]>([])
  const [strategiesError, setStrategiesError] = useState<string>('')
  const [strategy, setStrategy] = useState('bollinger')
  const [symbol, setSymbol] = useState('XAUUSD')
  const [startDate, setStartDate] = useState('2022-01-03')
  const [endDate, setEndDate] = useState('2022-12-31')
  const [capital, setCapital] = useState(10000)
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<BacktestMetrics | null>(null)
  const [refusal, setRefusal] = useState<Refusal | null>(null)
  const [runs, setRuns] = useState<BacktestMetrics[]>([])
  const [runsNote, setRunsNote] = useState<string>('')

  // ── All-symbols (multi-symbol pooled run) ─────────────────────────────
  // Owner directive 2026-10-15: "Backtest must backtest ALL available
  // symbols." The universe comes from the backend (GET /trading/symbols) —
  // never a hardcoded list, so a new instrument the platform lists becomes
  // backtestable here without a frontend change.
  const [universe, setUniverse] = useState<SymbolSpec[]>([])
  const [universeNote, setUniverseNote] = useState<string>('')
  const [selected, setSelected] = useState<string[]>([])
  const [msYears, setMsYears] = useState(10)
  const [msSmoke, setMsSmoke] = useState(false)
  const [msRunning, setMsRunning] = useState(false)
  const [msResult, setMsResult] = useState<MultiSymbolBacktestResponse | null>(null)
  const [msRefusal, setMsRefusal] = useState<Refusal | null>(null)

  const loadRuns = useCallback(async () => {
    try {
      const res = await backtestApi.list()
      const rows = Array.isArray(res.data) ? (res.data as BacktestMetrics[]) : []
      setRuns(rows.slice(0, 12))
      setRunsNote(rows.length === 0 ? 'No backtest has been run on this deployment yet.' : '')
    } catch (err) {
      setRuns([])
      setRunsNote(extractApiError(err, 'The run history could not be read.'))
    }
  }, [])

  useEffect(() => {
    let alive = true
    backtestApi
      .strategies()
      .then((res) => {
        if (!alive) return
        const list: string[] = Array.isArray(res.data?.strategies) ? res.data.strategies : []
        setStrategies(list)
        const first = list[0]
        if (first !== undefined && !list.includes(strategy)) setStrategy(first)
      })
      .catch((err) => alive && setStrategiesError(extractApiError(err, 'The strategy list could not be read.')))
    tradingApi
      .symbols()
      .then((res) => {
        if (!alive) return
        const list = Array.isArray(res.data) ? res.data : []
        setUniverse(list)
        setSelected(list.map((s) => s.symbol)) // all selected by default — the directive is ALL
        if (list.length === 0) setUniverseNote('This deployment advertises no traded symbols yet.')
      })
      .catch((err) =>
        alive && setUniverseNote(extractApiError(err, 'The symbol universe could not be read.')),
      )
    void loadRuns()
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadRuns])

  const toggleSymbol = (sym: string) =>
    setSelected((prev) => (prev.includes(sym) ? prev.filter((s) => s !== sym) : [...prev, sym]))

  const runMulti = async () => {
    setMsRunning(true)
    setMsResult(null)
    setMsRefusal(null)
    try {
      const res = await backtestApi.multiSymbol({
        symbols: selected,
        years: msYears,
        smoke: msSmoke,
      })
      setMsResult(res.data as MultiSymbolBacktestResponse)
    } catch (err) {
      // The plan gate (403) and the unknown-symbol refusal (400) both arrive
      // as a structured detail — show it whole, the same way the single run
      // shows its refusals. A refused run is not a flat result.
      const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail
      const d = (detail ?? {}) as Record<string, unknown>
      setMsRefusal({
        message:
          typeof detail === 'string'
            ? detail
            : typeof d.message === 'string'
              ? d.message
              : extractApiError(err, 'The multi-symbol backtest could not be run.'),
        remedy: Array.isArray(d.remedy) ? (d.remedy.filter((r): r is string => typeof r === 'string')) : [],
        code: typeof d.error === 'string' ? d.error : '',
      })
    } finally {
      setMsRunning(false)
    }
  }

  const run = async () => {
    setRunning(true)
    setResult(null)
    setRefusal(null)
    try {
      const res = await backtestApi.run({
        strategy,
        symbol: symbol.trim().toUpperCase(),
        start_date: startDate,
        end_date: endDate,
        initial_capital: capital,
      })
      setResult(res.data as BacktestMetrics)
      void loadRuns()
    } catch (err) {
      // The backend sends { error, message, remedy[] } for the two refusals it can name.
      // Read them; do not reduce every failure to one grey sentence.
      const detail = (err as { response?: { data?: { detail?: Record<string, unknown> } } })?.response?.data?.detail
      const remedyRaw = detail && Array.isArray(detail.remedy) ? (detail.remedy as unknown[]) : []
      setRefusal({
        message: extractApiError(err, 'The backtest could not be run.'),
        remedy: remedyRaw.filter((r): r is string => typeof r === 'string'),
        code: typeof detail?.error === 'string' ? (detail.error as string) : '',
      })
    } finally {
      setRunning(false)
    }
  }

  const shown = result && result.status === 'completed' ? result : null
  const positive = shown ? shown.total_return_pct >= 0 : true

  return (
    <PageShell reads={false}
      title="Backtest"
      icon={FlaskConical}
      subtitle="Run one strategy over a date range on this deployment's own price history — on any symbol the platform trades, one at a time or all of them pooled. A run that cannot happen is refused with the reason, never returned as a zero-filled result."
      width="wide"
    >
      {/* The reads this page already makes, openable where they are: the run history, the
          strategy list the form is built from, and the symbol universe it offers. The board
          opens the bodies the page received — it asks nothing a second time. */}
      <Board />
      <div className="grid gap-s5" style={{ gridTemplateColumns: 'minmax(280px, 1fr) 2fr' }}>
        {/* ── the run form ─────────────────────────────────────────────── */}
        <section style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10, padding: 14 }}>
          <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-title)', margin: '0 0 10px' }}>Run</h2>

          {strategiesError ? (
            <p style={{ color: 'var(--warn)', fontSize: 'var(--fs-body)' }}>
              The strategy list could not be read: {strategiesError}
            </p>
          ) : null}

          <label style={labelStyle} htmlFor="bt-strategy">Strategy</label>
          <select id="bt-strategy" aria-label="Strategy to run" value={strategy} onChange={(e) => setStrategy(e.target.value)} style={inputStyle}>
            {strategies.length === 0 ? <option value="">none advertised</option> : null}
            {strategies.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>

          <div style={{ height: 10 }} />
          <label style={labelStyle} htmlFor="bt-symbol">Symbol</label>
          <input
            id="bt-symbol"
            aria-label="Symbol"
            value={symbol}
            onChange={(e) => setSymbol(e.target.value)}
            style={inputStyle}
            list="bt-universe"
            autoComplete="off"
          />
          {/* The whole traded universe, offered — free typing still works for
              anything this deployment adds later. */}
          <datalist id="bt-universe">
            {universe.map((s) => (
              <option key={s.symbol} value={s.symbol}>
                {s.description} · {s.category}
              </option>
            ))}
          </datalist>
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', margin: '4px 0 0' }}>
            Every symbol the platform trades is backtestable — pick one from the list
            ({universe.length > 0 ? `${universe.length} available` : 'universe loading…'}) or use
            All-symbols below. Daily history ships for XAUUSD; any other symbol needs a
            market-data feed, and a run without bars says so rather than substituting
            another instrument&rsquo;s history.
          </p>

          <div style={{ height: 10 }} />
          <label style={labelStyle} htmlFor="bt-start">Range</label>
          <div className="grid gap-s3" style={{ gridTemplateColumns: '1fr 1fr' }}>
            <input id="bt-start" type="date" aria-label="Range start" value={startDate} onChange={(e) => setStartDate(e.target.value)} style={inputStyle} />
            <input type="date" aria-label="Range end" value={endDate} onChange={(e) => setEndDate(e.target.value)} style={inputStyle} />
          </div>

          <div style={{ height: 10 }} />
          <label style={labelStyle} htmlFor="bt-capital">Initial capital (USD)</label>
          <input
            id="bt-capital"
            aria-label="Initial capital in US dollars"
            type="number"
            min={1}
            value={capital}
            onChange={(e) => setCapital(Number(e.target.value))}
            style={inputStyle}
          />

          <div style={{ height: 14 }} />
          <button
            aria-label="Run backtest"
            onClick={() => void run()}
            disabled={running || strategies.length === 0}
            style={{
              alignItems: 'center',
              background: running ? 'var(--raised)' : 'var(--accent)',
              border: '1px solid var(--border-strong)',
              borderRadius: 6,
              color: running ? 'var(--text-dim)' : 'var(--accent-ink)',
              cursor: running ? 'wait' : 'pointer',
              display: 'inline-flex',
              fontSize: 'var(--fs-body)',
              gap: 8,
              padding: '8px 16px',
            }}
          >
            <Play size={14} /> {running ? 'Running…' : 'Run backtest'}
          </button>
        </section>

        {/* ── the result ───────────────────────────────────────────────── */}
        <section>
          {running ? (
            <p style={{ color: 'var(--text-dim)' }}>Running {strategy} on {symbol}…</p>
          ) : null}

          {refusal ? (
            <div
              data-testid="backtest-refusal"
              style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderLeft: '3px solid var(--warn)', borderRadius: 10, padding: 14 }}
            >
              <h2 style={{ color: 'var(--warn)', fontSize: 'var(--fs-title)', margin: '0 0 6px' }}>
                Refused{refusal.code ? ` (${refusal.code})` : ''}
              </h2>
              <p style={{ color: 'var(--text)', fontSize: 'var(--fs-body)', margin: '0 0 8px' }}>{refusal.message}</p>
              {refusal.remedy.length > 0 ? (
                <ul style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: 0, paddingLeft: 18 }}>
                  {refusal.remedy.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              ) : null}
              <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', margin: '10px 0 0' }}>
                No metrics are shown because nothing ran. A refused run is not a flat result.
              </p>
            </div>
          ) : null}

          {shown ? (
            <div data-testid="backtest-result">
              <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-title)', margin: '0 0 8px' }}>
                {shown.strategy} · {shown.symbol} · {shown.start_date} → {shown.end_date}
              </h2>
              <div className="grid gap-s5" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))' }}>
                <Metric
                  label="Total return"
                  value={`${shown.total_return_pct >= 0 ? '+' : ''}${shown.total_return_pct.toFixed(2)}`}
                  unit="% over the range"
                  tone={shown.total_return_pct >= 0 ? 'var(--gain)' : 'var(--loss)'}
                />
                <Metric label="Max drawdown" value={shown.max_drawdown_pct.toFixed(2)} unit="% peak to trough" />
                <Metric label="Sharpe" value={shown.sharpe_ratio.toFixed(2)} unit="ratio" />
                <Metric label="Win rate" value={shown.win_rate_pct.toFixed(1)} unit={`% of ${shown.total_trades} trades`} />
                <Metric label="Trades" value={String(shown.total_trades)} unit="closed" />
                <Metric
                  label="Final equity"
                  value={formatNumber(shown.final_equity, { maximumFractionDigits: 2 })}
                  unit={`USD from ${shown.initial_capital.toLocaleString()} start`}
                  tone={positive ? 'var(--text)' : 'var(--loss)'}
                />
              </div>
              {shown.total_trades === 0 ? (
                <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: '10px 0 0' }}>
                  The strategy took no positions in this range. That is a measurement, not an
                  error &mdash; the equity is unchanged because nothing was traded.
                </p>
              ) : null}
            </div>
          ) : null}

          {!running && !refusal && result && result.status !== 'completed' ? (
            // A stored row whose status is not "completed" carries zeros in the metric fields
            // because the old failure path filled them with the request's own values. Render
            // the error; never the zeros.
            <div
              data-testid="backtest-failed"
              style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderLeft: '3px solid var(--loss)', borderRadius: 10, padding: 14 }}
            >
              <h2 style={{ color: 'var(--loss)', fontSize: 'var(--fs-title)', margin: '0 0 6px' }}>Run failed</h2>
              <p style={{ color: 'var(--text)', fontSize: 'var(--fs-body)', margin: 0 }}>
                {result.error ?? 'The backend recorded this run without an error message.'}
              </p>
              <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', margin: '10px 0 0' }}>
                Its metric fields are not shown: a run that did not complete has no return, no
                drawdown and no Sharpe.
              </p>
            </div>
          ) : null}

          {!running && !refusal && !result ? (
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
              Nothing has been run in this session. Choose a strategy and a range, and the metrics
              below the form come from the engine — not from the request.
            </p>
          ) : null}

          {/* ── the record ───────────────────────────────────────────── */}
          <section style={{ marginTop: 18 }}>
            <div style={{ alignItems: 'center', display: 'flex', gap: 8, marginBottom: 6 }}>
              <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-title)', margin: 0 }}>Runs on this deployment</h2>
              <button
                aria-label="Refresh the run list"
                onClick={() => void loadRuns()}
                style={{ background: 'transparent', border: 'none', color: 'var(--link)', cursor: 'pointer', fontSize: 'var(--fs-label)' }}
              >
                <RefreshCw size={12} /> refresh
              </button>
            </div>
            {runsNote ? <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>{runsNote}</p> : null}
            {runs.length > 0 ? (
              <table style={{ borderCollapse: 'collapse', fontSize: 'var(--fs-label)', width: '100%' }} data-testid="backtest-runs">
                <thead>
                  <tr style={{ color: 'var(--text-dim)', textAlign: 'left' }}>
                    <th style={{ padding: '4px 8px' }}>Created</th>
                    <th style={{ padding: '4px 8px' }}>Strategy</th>
                    <th style={{ padding: '4px 8px' }}>Symbol</th>
                    <th style={{ padding: '4px 8px' }}>Range</th>
                    <th style={{ padding: '4px 8px' }}>Status</th>
                    <th style={{ padding: '4px 8px', textAlign: 'right' }}>Return %</th>
                    <th style={{ padding: '4px 8px', textAlign: 'right' }}>Trades</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((r) => {
                    const completed = r.status === 'completed'
                    return (
                      <tr key={r.run_id} style={{ borderTop: '1px solid var(--border)' }}>
                        <td style={{ color: 'var(--text-dim)', padding: '4px 8px' }}>{formatDate(r.created_at)}</td>
                        <td style={{ color: 'var(--text)', padding: '4px 8px' }}>{r.strategy}</td>
                        <td style={{ color: 'var(--text)', padding: '4px 8px' }}>{r.symbol}</td>
                        <td style={{ color: 'var(--text-dim)', padding: '4px 8px' }}>{r.start_date} → {r.end_date}</td>
                        <td style={{ color: completed ? 'var(--gain)' : 'var(--warn)', padding: '4px 8px' }}>{r.status}</td>
                        {/* A failed run's zeros are not results — show why it failed instead. */}
                        <td style={{ color: completed ? 'var(--text)' : 'var(--text-dim)', padding: '4px 8px', textAlign: 'right' }}>
                          {completed ? r.total_return_pct.toFixed(2) : (r.error ? `— ${r.error.slice(0, 40)}` : '—')}
                        </td>
                        <td style={{ color: 'var(--text)', padding: '4px 8px', textAlign: 'right' }}>
                          {completed ? r.total_trades : '—'}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            ) : null}
          </section>
        </section>
      </div>

      {/* ── All available symbols — pooled multi-symbol run ───────────────
          Owner directive 2026-10-15: "Backtest must backtest ALL available
          symbols." Every symbol the platform trades, selectable individually
          or all at once; the engine fetches each symbol's OWN history and
          pools the out-of-sample trades. Symbols without fetchable bars are
          reported as failed — never substituted, never zero-filled. */}
      <section
        data-testid="backtest-multi-symbol"
        style={{ background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 10, padding: 14, marginTop: 18 }}
      >
        <div style={{ alignItems: 'center', display: 'flex', gap: 8, marginBottom: 6 }}>
          <Layers size={16} style={{ color: 'var(--link)' }} aria-hidden />
          <h2 style={{ color: 'var(--text)', fontSize: 'var(--fs-title)', margin: 0 }}>
            All available symbols
          </h2>
          {universe.length > 0 ? (
            <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
              {selected.length}/{universe.length} selected
            </span>
          ) : null}
        </div>
        <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: '0 0 10px' }}>
          One pooled out-of-sample backtest across the symbols you select — by default, all of
          them. Each symbol runs on its own history; the pooled Sharpe carries a standard error
          and a credibility gate, and an unmeasured statistic is reported as unmeasured.
          Requires the Professional plan; a free account is told so rather than shown zeros.
        </p>

        {universeNote ? (
          <p style={{ color: 'var(--warn)', fontSize: 'var(--fs-body)' }}>{universeNote}</p>
        ) : null}

        {universe.length > 0 ? (
          <>
            {Array.from(new Set(universe.map((s) => s.category))).map((category) => (
              <div key={category} style={{ marginBottom: 8 }}>
                <h3
                  id={`bt-ms-${category}`}
                  style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', fontWeight: 700, letterSpacing: '.06em', margin: '0 0 4px', textTransform: 'uppercase' }}
                >
                  {category}
                </h3>
                <div role="group" aria-labelledby={`bt-ms-${category}`} style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {universe
                    .filter((s) => s.category === category)
                    .map((s) => {
                      const on = selected.includes(s.symbol)
                      return (
                        <button
                          key={s.symbol}
                          type="button"
                          aria-pressed={on}
                          title={s.description}
                          onClick={() => toggleSymbol(s.symbol)}
                          style={{
                            background: on ? 'rgb(var(--link-rgb) / 0.14)' : 'var(--raised)',
                            border: `1px solid ${on ? 'var(--link)' : 'var(--border-strong)'}`,
                            borderRadius: 999,
                            color: on ? 'var(--link)' : 'var(--text-muted)',
                            cursor: 'pointer',
                            fontSize: 'var(--fs-label)',
                            fontWeight: 600,
                            padding: '4px 10px',
                          }}
                        >
                          {s.symbol}
                        </button>
                      )
                    })}
                </div>
              </div>
            ))}

            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10, alignItems: 'center', margin: '10px 0' }}>
              <button
                type="button"
                onClick={() => setSelected(universe.map((s) => s.symbol))}
                style={{ background: 'transparent', border: 'none', color: 'var(--link)', cursor: 'pointer', fontSize: 'var(--fs-label)' }}
              >
                Select all
              </button>
              <button
                type="button"
                onClick={() => setSelected([])}
                style={{ background: 'transparent', border: 'none', color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-label)' }}
              >
                Clear
              </button>
              <label style={{ ...labelStyle, marginBottom: 0 }} htmlFor="bt-ms-years">Years of history</label>
              <select
                id="bt-ms-years"
                aria-label="Years of history per symbol"
                value={msYears}
                onChange={(e) => setMsYears(Number(e.target.value))}
                style={{ ...inputStyle, width: 'auto' }}
              >
                {[3, 5, 10, 20, 30].map((y) => (
                  <option key={y} value={y}>{y}</option>
                ))}
              </select>
              <label style={{ alignItems: 'center', color: 'var(--text-dim)', display: 'inline-flex', fontSize: 'var(--fs-label)', gap: 6 }}>
                <input
                  type="checkbox"
                  checked={msSmoke}
                  aria-label="Smoke run (synthetic bars when a feed is unreachable — pipeline check, NOT a strategy evaluation)"
                  onChange={(e) => setMsSmoke(e.target.checked)}
                />
                Smoke run (synthetic bars when a feed is unreachable — pipeline check, NOT a strategy evaluation)
              </label>
              <button
                type="button"
                onClick={() => void runMulti()}
                disabled={msRunning || selected.length === 0}
                style={{
                  alignItems: 'center',
                  background: msRunning || selected.length === 0 ? 'var(--raised)' : 'var(--accent)',
                  border: '1px solid var(--border-strong)',
                  borderRadius: 6,
                  color: msRunning || selected.length === 0 ? 'var(--text-dim)' : 'var(--accent-ink)',
                  cursor: msRunning ? 'wait' : selected.length === 0 ? 'not-allowed' : 'pointer',
                  display: 'inline-flex',
                  fontSize: 'var(--fs-body)',
                  gap: 8,
                  padding: '8px 16px',
                }}
              >
                <Play size={14} aria-hidden /> {msRunning ? 'Running all symbols…' : `Run ${selected.length} symbol${selected.length === 1 ? '' : 's'}`}
              </button>
            </div>
          </>
        ) : null}

        {msRefusal ? (
          <div
            data-testid="backtest-multi-refusal"
            style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderLeft: '3px solid var(--warn)', borderRadius: 10, padding: 14 }}
          >
            <h3 style={{ color: 'var(--warn)', fontSize: 'var(--fs-title)', margin: '0 0 6px' }}>
              Refused{msRefusal.code ? ` (${msRefusal.code})` : ''}
            </h3>
            <p style={{ color: 'var(--text)', fontSize: 'var(--fs-body)', margin: '0 0 8px' }}>{msRefusal.message}</p>
            {msRefusal.remedy.length > 0 ? (
              <ul style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: 0, paddingLeft: 18 }}>
                {msRefusal.remedy.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            ) : null}
          </div>
        ) : null}

        {msResult ? (
          <div data-testid="backtest-multi-result">
            {msSmoke ? (
              <p style={{ color: 'var(--warn)', fontSize: 'var(--fs-body)', margin: '0 0 8px' }}>
                Smoke run: symbols without a reachable feed ran on synthetic bars. The pipeline
                is proven; the numbers are NOT a strategy evaluation.
              </p>
            ) : null}
            <div className="grid gap-s5" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))' }}>
              <Metric label="Symbols completed" value={`${msResult.n_symbols}`} unit={`of ${msResult.symbols_requested.length} requested`} />
              <Metric label="Pooled OOS trades" value={formatNumber(msResult.pooled_n_trades)} unit="across completed symbols" />
              <Metric
                label="Pooled Sharpe"
                value={msResult.n_symbols > 0 ? msResult.pooled_sharpe.toFixed(3) : '—'}
                unit={msResult.n_symbols > 0 ? 'out-of-sample' : 'nothing completed'}
                tone={msResult.pooled_sharpe >= 0 ? 'var(--gain)' : 'var(--loss)'}
              />
              <Metric
                label="Sharpe std. error"
                value={msResult.pooled_sharpe_se === null ? 'unmeasured' : msResult.pooled_sharpe_se.toFixed(3)}
                unit={msResult.pooled_sharpe_se === null ? 'no trades — never shown as 0' : msResult.sharpe_credible ? 'credible (SE ≤ 0.10 gate)' : 'too wide to trust'}
              />
              <div
                style={{
                  background: msResult.sharpe_gate_passed ? 'rgb(var(--gain-rgb) / 0.06)' : 'rgb(var(--loss-rgb) / 0.10)',
                  border: `1px solid ${msResult.sharpe_gate_passed ? 'var(--gain)' : 'var(--loss)'}`,
                  borderRadius: 8,
                  padding: '10px 12px',
                }}
              >
                <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>Sharpe gate</div>
                <div style={{ color: msResult.sharpe_gate_passed ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-title)', fontWeight: 700 }}>
                  {msResult.sharpe_gate_passed ? 'PASSED' : 'BLOCKED'}
                </div>
                <div style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)' }}>
                  N ≥ {msSmoke ? 'smoke target' : 'target'} · {msResult.message || 'no message from the engine'}
                </div>
              </div>
            </div>

            <div className="grid gap-s5" style={{ gridTemplateColumns: '1fr 1fr', marginTop: 12 }}>
              <div>
                <h3 style={{ color: 'var(--text)', fontSize: 'var(--fs-value)', margin: '0 0 6px' }}>
                  Completed ({msResult.symbols_ok.length})
                </h3>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {msResult.symbols_ok.map((s) => (
                    <span
                      key={s}
                      style={{ alignItems: 'center', background: 'rgb(var(--gain-rgb) / 0.06)', border: '1px solid var(--gain)', borderRadius: 999, color: 'var(--gain)', display: 'inline-flex', fontSize: 'var(--fs-label)', gap: 4, padding: '2px 8px' }}
                    >
                      <Check size={11} aria-hidden /> {s}
                    </span>
                  ))}
                  {msResult.symbols_ok.length === 0 ? (
                    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>None — no symbol had fetchable history for this run.</span>
                  ) : null}
                </div>
              </div>
              <div>
                <h3 style={{ color: 'var(--text)', fontSize: 'var(--fs-value)', margin: '0 0 6px' }}>
                  Failed — reported, never substituted ({msResult.symbols_failed.length})
                </h3>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                  {msResult.symbols_failed.map((s) => (
                    <span
                      key={s}
                      style={{ alignItems: 'center', background: 'rgb(var(--loss-rgb) / 0.10)', border: '1px solid var(--loss)', borderRadius: 999, color: 'var(--loss)', display: 'inline-flex', fontSize: 'var(--fs-label)', gap: 4, padding: '2px 8px' }}
                    >
                      <X size={11} aria-hidden /> {s}
                    </span>
                  ))}
                  {msResult.symbols_failed.length === 0 ? (
                    <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>None — every requested symbol produced trades.</span>
                  ) : null}
                </div>
              </div>
            </div>
            <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-label)', margin: '10px 0 0' }}>
              Run {msResult.run_at ? formatDate(msResult.run_at) : ''} · {msResult.years} years of
              history per symbol · OOS fraction {msResult.oos_frac} · full report saved server-side
              at {msResult.report_path}.
            </p>
          </div>
        ) : null}

        {!msRunning && !msRefusal && !msResult && universe.length > 0 ? (
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)', margin: '8px 0 0' }}>
            Nothing pooled has been run in this session. The selection above starts with every
            symbol the platform trades.
          </p>
        ) : null}
        {msRunning ? (
          <p style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)' }}>
            Running {selected.length} symbol{selected.length === 1 ? '' : 's'} × {msYears} years —
            each symbol fetches its own history; this takes as long as honesty takes.
          </p>
        ) : null}
      </section>
    </PageShell>
  )
}

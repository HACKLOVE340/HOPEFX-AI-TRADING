/**
 * Custom Indicator Builder
 * Define indicator formulas, preview on chart, save for use in strategies.
 *
 * Wires to:
 *   GET  /api/indicators          — list saved indicators
 *   POST /api/indicators          — save indicator
 *   POST /api/indicators/preview  — compute preview data
 *   DELETE /api/indicators/:id    — delete indicator
 */
import React, { useState, useCallback, useRef, useEffect } from 'react'
import { tokenColor } from '../lib/tokenColor';
import { Link } from 'react-router-dom';
import { CrossLinkBar } from '../components';
import { createChart, LineSeries, type UTCTimestamp } from 'lightweight-charts';
import { indicatorsApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { BarChart3, Bot, Hourglass, Ruler, Search, ShoppingCart, TrendingUp } from 'lucide-react';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
interface Indicator { id: string; name: string; formula: string; symbol: string; color: string; created_at: string; }
interface PreviewPoint { index: number; value: number; }

const EXAMPLES = [
  { label: 'EMA 20/50 Ratio', formula: 'EMA(close, 20) / EMA(close, 50)' },
  { label: 'RSI(14)',          formula: 'RSI(close, 14)' },
  { label: 'SMA(20)',          formula: 'SMA(close, 20)' },
  { label: 'EMA(9)',           formula: 'EMA(close, 9)' },
  { label: 'MACD Signal',      formula: 'EMA(close, 12) - EMA(close, 26)' },
  { label: 'Bollinger %B',     formula: '(close - SMA(close, 20)) / (2 * SMA(close, 20))' },
];

// ── Syntax highlighter ────────────────────────────────────────────────────────
// Tokenises formula text and applies colour coding without external deps.

const FUNC_KEYWORDS = ['EMA', 'SMA', 'RSI', 'MACD', 'ATR', 'STOCH', 'BB', 'WMA', 'DEMA', 'TEMA'];
const DATA_KEYWORDS = ['close', 'open', 'high', 'low', 'volume'];

function highlightFormula(formula: string): React.ReactNode[] {
  // Simple token-based highlighter
  const tokens: React.ReactNode[] = [];
  let i = 0;
  while (i < formula.length) {
    // Try to match a word
    const wordMatch = formula.slice(i).match(/^[A-Za-z_][A-Za-z0-9_]*/);
    if (wordMatch) {
      const word = wordMatch[0];
      if (FUNC_KEYWORDS.includes(word)) {
        tokens.push(<span key={i} style={{ color: 'var(--link)', fontWeight: 700 }}>{word}</span>);
      } else if (DATA_KEYWORDS.includes(word)) {
        tokens.push(<span key={i} style={{ color: 'var(--gain)' }}>{word}</span>);
      } else {
        tokens.push(<span key={i} style={{ color: 'var(--text)' }}>{word}</span>);
      }
      i += word.length;
      continue;
    }
    // Number
    const numMatch = formula.slice(i).match(/^\d+(\.\d+)?/);
    if (numMatch) {
      tokens.push(<span key={i} style={{ color: 'var(--warn)' }}>{numMatch[0]}</span>);
      i += numMatch[0].length;
      continue;
    }
    // Operator / punctuation
    const ch = formula[i] ?? '';
    const opColor = '+-*/()'.includes(ch) ? tokenColor('--ai-model') : tokenColor('--text-dim');
    tokens.push(<span key={i} style={{ color: opColor }}>{ch}</span>);
    i++;
  }
  return tokens;
}

// ── Syntax-highlighted formula display ───────────────────────────────────────

const FormulaHighlight: React.FC<{ formula: string }> = ({ formula }) => (
  <div style={{
    background: 'var(--sunken)', border: '1px solid var(--raised)', borderRadius: 6,
    padding: '8px 12px', fontFamily: 'monospace', fontSize: 'var(--fs-body)', lineHeight: 1.6,
    marginTop: 6, minHeight: 36, wordBreak: 'break-all',
  }}>
    {formula ? highlightFormula(formula) : <span style={{ color: 'var(--border-strong)' }}>Enter a formula above…</span>}
  </div>
);

const PreviewChart: React.FC<{ data: PreviewPoint[]; color: string }> = ({ data, color }) => {
  const ref    = useRef<HTMLDivElement>(null);
  const rafRef = useRef<number>(0);
  useEffect(() => {
    if (!ref.current || data.length === 0) return;
    const chart = createChart(ref.current, {
      layout: { background: { color: tokenColor('--sunken') }, textColor: tokenColor('--text-dim') },
      grid: { vertLines: { color: tokenColor('--raised') }, horzLines: { color: tokenColor('--raised') } },
      width: ref.current.clientWidth, height: 200,
      timeScale: { borderColor: tokenColor('--border-strong') },
      rightPriceScale: { borderColor: tokenColor('--border-strong') },
    });
    const series = chart.addSeries(LineSeries, { color, lineWidth: 2 });
    // Anchor timestamps to today, stepping back one day per point
    const nowSec = Math.floor(Date.now() / 1000);
    series.setData(data.map((d, i) => ({
      time: (nowSec - (data.length - 1 - i) * 86400) as UTCTimestamp,
      value: d.value,
    })));
    chart.timeScale().fitContent();
    chart.timeScale().scrollToRealTime();

    // rAF-throttled ResizeObserver
    const ro = new ResizeObserver(() => {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = requestAnimationFrame(() => {
        if (ref.current) chart.applyOptions({ width: ref.current.clientWidth });
      });
    });
    ro.observe(ref.current);

    return () => {
      cancelAnimationFrame(rafRef.current);
      ro.disconnect();
      chart.remove();
    };
  }, [data, color]);
  return <div ref={ref} style={{ width: '100%', height: 200 }} />;
};

const CustomIndicators: React.FC = () => {
  const [formula,    setFormula]    = useState('EMA(close, 20)');
  const [name,       setName]       = useState('');
  const [color,      setColor]      = useState(tokenColor('--link'));
  // Every traded symbol can be previewed, not the four that were listed.
  const tradeable = useTradeableSymbols();
  const [symbol,     setSymbol]     = useState('XAU/USD');
  const [preview,    setPreview]    = useState<PreviewPoint[]>([]);
  const [indicators, setIndicators] = useState<Indicator[]>([]);
  const [loading,    setLoading]    = useState(false);
  const [error,      setError]      = useState('');
  const [msg,        setMsg]        = useState('');
  const [deleteErr,  setDeleteErr]  = useState('');
  const [autoPreview, setAutoPreview] = useState(true);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const loadIndicators = useCallback(async () => {
    try {
      const res = await indicatorsApi.list();
      const d = res.data as { indicators?: Indicator[] } | Indicator[];
      setIndicators(Array.isArray(d) ? d : (d.indicators ?? []));
    } catch { setIndicators([]); }
  }, []);

  useEffect(() => { loadIndicators(); }, [loadIndicators]);

  const runPreview = useCallback(async (f?: string, s?: string) => {
    const fml = f ?? formula;
    const sym = s ?? symbol;
    if (!fml.trim()) return;
    setLoading(true); setError('');
    try {
      const res = await indicatorsApi.preview({ formula: fml, symbol: sym, periods: 100 });
      const d = res.data as { data?: PreviewPoint[] } | PreviewPoint[];
      setPreview(Array.isArray(d) ? d : (d.data ?? []));
    } catch (e: unknown) {
      setError(extractApiError(e, 'Formula error'));
      setPreview([]);
    }
    setLoading(false);
  }, [formula, symbol]);

  // Auto-preview: debounce 800ms after formula/symbol change
  useEffect(() => {
    if (!autoPreview) return;
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => { void runPreview(); }, 800);
    return () => { if (debounceRef.current) clearTimeout(debounceRef.current); };
  }, [formula, symbol, autoPreview, runPreview]);

  const save = async () => {
    if (!name.trim()) { setError('Enter a name first.'); return; }
    try {
      await indicatorsApi.create({ name, formula, symbol, color });
      setMsg(`Saved "${name}"`);
      setName('');
      await loadIndicators();
    } catch { setError('Failed to save.'); }
  };

  const del = async (id: string) => {
    setDeleteErr('');
    try {
      await indicatorsApi.delete(id);
      setIndicators(prev => prev.filter(i => i.id !== id));
    } catch (err) {
      setDeleteErr(extractApiError(err, 'Failed to delete indicator. Please try again.'));
    }
  };

  return (
    <PageShell width="wide"
        title="Custom Indicator Builder"
        icon={Ruler}
        subtitle="Define indicator formulas using EMA, SMA, RSI. Preview on chart. Save for use in strategies."
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'AI Strategy', href: '/ai-strategy' },
          { label: 'Custom Indicators' },
        ]}
        actions={
          <div style={{ display:'flex', gap:8, alignItems:'center' }}>
            <Link to="/ai-chart"
              style={{ background:'rgb(var(--link-rgb) / 0.12)', border:'1px solid rgb(var(--link-rgb) / 0.35)', borderRadius:7, color:'var(--link)', fontSize: 'var(--fs-body)', fontWeight:600, padding:'6px 12px', textDecoration:'none' }}>
              <TrendingUp size="1em" aria-hidden /> AI Charts
            </Link>
            <Link to="/ai-strategy"
              style={{ background:'rgba(167,139,250,0.12)', border:'1px solid rgba(167,139,250,0.35)', borderRadius:7, color:'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight:600, padding:'6px 12px', textDecoration:'none' }}>
              <Bot size="1em" aria-hidden /> AI Strategy
            </Link>
            <Link to="/walk-forward"
              style={{ background:'rgb(var(--link-rgb) / 0.12)', border:'1px solid rgb(var(--link-rgb) / 0.35)', borderRadius:7, color:'var(--link)', fontSize: 'var(--fs-body)', fontWeight:600, padding:'6px 12px', textDecoration:'none' }}>
              <BarChart3 size="1em" aria-hidden /> Walk-Forward
            </Link>
            <Link to="/pattern-detector"
              style={{ background:'color-mix(in srgb, var(--warn) 12%, var(--surface))', border:'1px solid rgb(var(--warn-rgb) / 0.35)', borderRadius:7, color:'var(--warn)', fontSize: 'var(--fs-body)', fontWeight:600, padding:'6px 12px', textDecoration:'none' }}>
              <Search size="1em" aria-hidden /> Patterns
            </Link>
          </div>
        }
    >

      <div style={s.grid}>
        {/* Builder */}
        <div style={s.card}>
          <div style={s.cardTitle}>Formula Editor</div>
          {/* Auto-preview toggle */}
          <div style={{ display:'flex', justifyContent:'space-between', alignItems:'center', marginBottom:8 }}>
            <div style={{ fontSize: 'var(--fs-label)', color:'var(--text-muted)' }}>
              Syntax: <span style={{ color:'var(--link)' }}>FUNC</span> · <span style={{ color:'var(--gain)' }}>data</span> · <span style={{ color:'var(--warn)' }}>number</span> · <span style={{ color:'var(--ai-model)' }}>operator</span>
            </div>
            <label style={{ display:'flex', alignItems:'center', gap:6, cursor:'pointer', fontSize: 'var(--fs-label)', color:'var(--text-muted)' }}>
              <input type="checkbox" aria-labelledby="customindicators-auto-preview-label"
                checked={autoPreview} onChange={e => setAutoPreview(e.target.checked)}
                style={{ accentColor:tokenColor('--link') }} />
              <span id="customindicators-auto-preview-label">Auto-preview</span>
            </label>
          </div>

          <div style={{ display:'flex', gap:6, flexWrap:'wrap', marginBottom:12 }}>
            {EXAMPLES.map(ex => (
              <button key={ex.label} style={s.exBtn} onClick={() => setFormula(ex.formula)}>{ex.label}</button>
            ))}
          </div>
          <label id="customindicators-formula-label" htmlFor="customindicators-formula" style={s.label}>Formula</label>
          <textarea id="customindicators-formula" aria-labelledby="customindicators-formula-label"
            style={s.textarea}
            value={formula}
            onChange={e => setFormula(e.target.value)}
            rows={3}
            placeholder="EMA(close, 20) / EMA(close, 50)"
            spellCheck={false}
          />
          {/* Syntax-highlighted preview of formula */}
          <FormulaHighlight formula={formula} />
          <div style={{ fontSize: 'var(--fs-label)', color:'var(--text-muted)', marginTop:6 }}>
            Functions: <span style={{ color:'var(--link)' }}>EMA SMA RSI MACD ATR BB</span> · Data: <span style={{ color:'var(--gain)' }}>close open high low volume</span>
          </div>
          {error && <div style={s.error}>{error}</div>}
          {msg   && <div style={s.success}>{msg}</div>}
          <div style={{ display:'flex', gap:8, marginTop:12 }}>
            <select style={s.select} value={symbol} onChange={e => setSymbol(e.target.value)}>
              {tradeable.pairs.map(sym => <option key={sym} value={sym}>{sym}</option>)}
            </select>
            <input type="color" value={color} onChange={e => setColor(e.target.value)}
              aria-label="Preview line colour"
              style={{ width:40, height:36, border:'none', background:'none', cursor:'pointer' }} />
          </div>
          <button style={{ ...s.btn, marginTop:12 }} onClick={() => void runPreview()} disabled={loading}>
            {loading ? 'Computing…' : '▶ Preview'}
          </button>
          <div style={s.divider} />
          <label id="customindicators-save-as-label" htmlFor="customindicators-save-as" style={s.label}>Save as</label>
          <input id="customindicators-save-as" aria-labelledby="customindicators-save-as-label" style={s.input} value={name} onChange={e => setName(e.target.value)} placeholder="My EMA Ratio" />
          {/* F-122: the override repainted the ground but s.btn's ink (--accent-ink)
              stayed, and --border-strong is a BORDER token with no ink partner:
              white on #bfbab0 measured 1.93:1. A secondary button is a raised
              ground with the body ink — both halves move together. */}
          <button style={{ ...s.btn, background:'var(--raised)', border:'1px solid var(--border-strong)', color:'var(--text)', marginTop:8 }} onClick={save}>Save Indicator</button>
        </div>

        {/* Preview chart */}
        <div style={s.card}>
          <div style={s.cardTitle}>Preview — {symbol}</div>
          {loading && (
            <div style={{ textAlign:'center', padding:'20px 0', color:'var(--text-muted)', fontSize: 'var(--fs-body)'}}><Hourglass size="1em" aria-hidden /> Computing…</div>
          )}
          {!loading && preview.length > 0
            ? <PreviewChart data={preview} color={color} />
            : !loading && <div style={s.placeholder}>{autoPreview ? 'Type a formula above — preview updates automatically.' : 'Click ▶ Preview to plot the indicator on live ' + symbol + ' data.'}</div>
          }
          {preview.length > 0 && (
            <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)', marginTop:8 }}>
              {preview.length} data points · min {(() => { const v = preview.map(d=>d.value).filter(Number.isFinite); return v.length ? Math.min(...v).toFixed(4) : '—'; })()} · max {(() => { const v = preview.map(d=>d.value).filter(Number.isFinite); return v.length ? Math.max(...v).toFixed(4) : '—'; })()}
            </div>
          )}
        </div>
      </div>

      {/* Saved indicators */}
      {indicators.length > 0 && (
        <div style={s.card}>
          <div style={s.cardTitle}>Saved Indicators</div>
          {deleteErr && <div style={s.error}>{deleteErr}</div>}
          {indicators.map(ind => (
            <div key={ind.id} style={s.indRow}>
              <div style={{ width:12, height:12, borderRadius:'50%', background:ind.color, flexShrink:0 }} />
              <div style={{ flex:1 }}>
                <div style={{ fontWeight:600, fontSize: 'var(--fs-body)'}}>{ind.name}</div>
                <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)', fontFamily:'monospace' }}>{ind.formula}</div>
              </div>
              <span style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)' }}>{ind.symbol}</span>
              <button style={s.delBtn} onClick={() => del(ind.id)}>Delete</button>
            </div>
          ))}
        </div>
      )}

      <CrossLinkBar title="Related" style={{ marginTop: 8 }} links={[
        { label: 'AI Strategy',     href: '/ai-strategy',      icon: Bot, color: tokenColor('--ai-model') },
        { label: 'AI Charts',       href: '/ai-chart',         icon: TrendingUp, color: 'var(--info)' },
        { label: 'Pattern Detector',href: '/pattern-detector', icon: Search, color: tokenColor('--warn') },
        { label: 'Walk-Forward',    href: '/walk-forward',     icon: BarChart3, color: tokenColor('--link') },
        { label: 'Marketplace',     href: '/marketplace',      icon: ShoppingCart, color: tokenColor('--warn') },
      ]} />
    </PageShell>
  );
};

const s: Record<string, React.CSSProperties> = {
  // `page`, `header`, `title` and `subtitle` were deleted on 2026-09-18 —
  // unread since this page moved to PageShell, which draws its own header.
  grid: { display:'grid', gridTemplateColumns:'repeat(auto-fit,minmax(320px,1fr))', gap:20, marginBottom:20 },
  card: { background:'var(--raised)', borderRadius:12, padding:24, border:'1px solid var(--border-strong)', marginBottom:20 },
  cardTitle: { fontSize:13, fontWeight:600, color:'var(--text-dim)', textTransform:'uppercase', letterSpacing:'0.05em', marginBottom:16 },
  label: { fontSize:12, color:'var(--text-dim)', display:'block', marginBottom:6, marginTop:12 },
  textarea: { width:'100%', background:'var(--sunken)', border:'1px solid var(--border-strong)', borderRadius:8, color:'var(--text-strong)', padding:'10px 12px', fontSize:13, outline:'none', resize:'vertical', boxSizing:'border-box', fontFamily:'monospace' },
  input: { width:'100%', background:'var(--sunken)', border:'1px solid var(--border-strong)', borderRadius:8, color:'var(--text-strong)', padding:'9px 12px', fontSize:14, outline:'none', boxSizing:'border-box' },
  select: { flex:1, background:'var(--sunken)', border:'1px solid var(--border-strong)', borderRadius:8, color:'var(--text-strong)', padding:'9px 12px', fontSize:14, outline:'none' },
  btn: { width:'100%', background:'var(--link)', border:'none', borderRadius:8, color:'var(--accent-ink)', padding:'10px', fontSize:14, cursor:'pointer', fontWeight:600 },
  exBtn: { background:'var(--sunken)', border:'1px solid var(--border-strong)', borderRadius:6, color:'var(--text-dim)', padding:'4px 10px', fontSize:11, cursor:'pointer' },
  divider: { height:1, background:'var(--border-strong)', margin:'16px 0' },
  error: { background:'rgb(var(--loss-rgb) / 0.10)', border:'1px solid var(--loss)', borderRadius:6, padding:'6px 10px', fontSize:12, color:'var(--loss)', marginTop:8 },
  success: { background:'color-mix(in srgb, var(--gain) 10%, var(--surface))', border:'1px solid var(--gain)', borderRadius:6, padding:'6px 10px', fontSize:12, color:'var(--gain)', marginTop:8 },
  placeholder: { color:'var(--text-muted)', fontSize:13, textAlign:'center', padding:32 },
  indRow: { display:'flex', alignItems:'center', gap:12, padding:'10px 0', borderBottom:'1px solid #0f172a' },
  delBtn: { background:'transparent', border:'1px solid var(--border-strong)', borderRadius:5, color:'var(--loss)', padding:'3px 8px', fontSize:11, cursor:'pointer' },
};

export default CustomIndicators;

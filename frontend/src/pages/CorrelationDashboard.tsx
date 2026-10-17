/**
 * Multi-Symbol Correlation Dashboard (Task 45)
 * + CFTC COT Gold Sentiment (Task 46)
 */
import { PageShell } from '../components/system/PageShell';
import React, { useEffect, useState, useCallback, useRef, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { AlertTriangle, BarChart3, Bot, Link2, Zap } from 'lucide-react';
import { CorrelationWorkspace } from '../components/advanced/CorrelationWorkspace';
import type { CorrelationInput, CotView } from '../hub/spatial/correlationScene';
interface CorrelationData {
  symbols: string[];
  matrix: Record<string, Record<string, number>>;
  insights: string[];
  window: number;
  updated_at: string;
  /** Server-side explanation when the matrix comes back empty, e.g. "requires
   *  OHLCV history for at least 2 symbols. Found data for: ['XAU_USD']".
   *  The response has always carried these; the interface did not model them,
   *  so they could not be rendered and the user saw a blank card. F189. */
  note?: string;
  symbols_missing_data?: string[];
}

interface COTData {
  report_date: string;
  net_speculator_long: number;
  long_positions: number;
  short_positions: number;
  sentiment: string;
  sentiment_strength: string;
  note: string;
  weekly_change?: number;
  source: string;
  /** The endpoint marks a failed weekly fetch: it still sends zeros, and they are placeholders. */
  stale?: boolean;
  unavailable?: boolean;
}

const corrColor = (v: number): string => {
  if (v >= 0.7)  return 'var(--gain)';
  if (v >= 0.3)  return '#86efac';
  if (v >= -0.3) return 'var(--text-muted)';
  if (v >= -0.7) return 'var(--loss)';
  return 'var(--loss)';
};

const CorrelationDashboard: React.FC = () => {
  const navigate = useNavigate();
  const [corr, setCorr]   = useState<CorrelationData | null>(null);
  const [cot,  setCot]    = useState<COTData | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  // COT is secondary data shown in its own card. It must not blank the page:
  // `loadErr` replaces the whole view, so a COT outage would hide a perfectly
  // good correlation matrix. Reported inline instead. F189.
  const [cotErr, setCotErr] = useState<string | null>(null);
  const [window, setWindow]   = useState(30);

  const mountedRef = useRef(true);
  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  const load = useCallback(async () => {
    setLoading(true);
    setLoadErr(null);
    const [corrRes, cotRes] = await Promise.allSettled([
      api.get('/advanced/correlation', { params: { window } }),
      api.get('/advanced/cot-sentiment'),
    ]);
    if (!mountedRef.current) return;
    const corrOk = corrRes.status === 'fulfilled';
    const cotOk  = cotRes.status  === 'fulfilled';
    setCorr(corrOk ? corrRes.value.data : null);
    setCot(cotOk  ? cotRes.value.data  : null);
    // Surface a partial failure. This used to require BOTH calls to fail
    // before showing anything, so a failing correlation request was silent
    // whenever the (independent) COT request succeeded — the user got a blank
    // panel with no error and no explanation. F189.
    // Previously this required BOTH calls to fail before showing anything, so a
    // failing correlation request was silent whenever the independent COT
    // request succeeded — a blank panel with no error and no explanation. F189.
    setLoadErr(corrOk ? null : extractApiError((corrRes as PromiseRejectedResult).reason, 'Failed to load correlation data'));
    setCotErr(cotOk ? null : extractApiError((cotRes as PromiseRejectedResult).reason, 'COT sentiment unavailable'));
    setLoading(false);
  }, [window]);

  useEffect(() => { load(); }, [load]);

  // The board reads the same two responses this page already fetched. It is a view of them, not a
  // second reader: one request per endpoint, one answer, two places that must agree.
  const boardInput = useMemo<CorrelationInput>(() => {
    const cotView: CotView | null = cot
      ? {
          available: cot.unavailable !== true && cot.stale !== true && Boolean(cot.report_date),
          unavailable: cot.unavailable === true,
          stale: cot.stale === true,
          reportDate: cot.report_date || null,
          sentiment: cot.sentiment ?? null,
          strength: cot.sentiment_strength ?? null,
          netLong: cot.net_speculator_long ?? null,
          longs: cot.long_positions ?? null,
          shorts: cot.short_positions ?? null,
          weeklyChange: cot.weekly_change ?? null,
          source: cot.source ?? null,
          note: cot.note ?? null,
        }
      : null;
    return {
      state: loading ? 'loading' : loadErr ? 'error' : 'ready',
      error: loadErr,
      window,
      symbols: corr?.symbols ?? [],
      matrix: corr?.matrix ?? {},
      missing: corr?.symbols_missing_data ?? [],
      insights: corr?.insights ?? [],
      note: corr?.note ?? null,
      updatedAt: corr?.updated_at ?? null,
      raw: corr ?? null,
      cot: cotView,
      cotError: cotErr,
      cotRaw: cot ?? null,
      onWindow: (next) => setWindow(next),
      onReload: () => { void load(); },
    };
  }, [loading, loadErr, window, corr, cot, cotErr, load]);

  // A report the endpoint marks unavailable still arrives with zeros. Rendering those zeros under
  // "Net Long" states a flat market the exchange never reported. F-253.
  const cotAvailable = Boolean(cot && cot.unavailable !== true && cot.stale !== true && cot.report_date);

  return (
    <PageShell
      width="wide" title="Correlation & Sentiment"
      subtitle="Rolling correlations between gold, FX, equities, and macro indicators."
      actions={<><div style={{ display:'flex', alignItems:'center', gap:8, flexWrap:'wrap' }}>
          <span style={{ fontSize: 'var(--fs-body)', color:'var(--text-dim)' }}>Window:</span>
          {[14,30,60,90].map(w => (
            <button key={w} style={{ ...s.wBtn, ...(window===w ? s.wBtnActive : {}) }} onClick={() => setWindow(w)}>{w}d</button>
          ))}
          <div style={{ width:1, height:24, background:'var(--surface-hover)', margin:'0 4px' }} />
          <button
            onClick={() => navigate('/ai-strategy')}
            style={{ background:'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', border:'1px solid rgb(var(--ai-model-rgb) / 0.12)', borderRadius:6, color:'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight:700, padding:'5px 12px', cursor:'pointer' }}
          >
            <Bot size="1em" aria-hidden /> Generate Strategy
          </button>
        </div></>}
    >

      <CorrelationWorkspace input={boardInput} />

      {loading ? <div style={s.dim}>Loading…</div> : loadErr ? (
        <div style={{ ...s.dim, display: 'flex', flexDirection: 'column', gap: 12 }}>
          <span style={{ color: 'var(--loss)' }}><AlertTriangle size="1em" aria-hidden /> {loadErr}</span>
          <button onClick={load} style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 6, color: 'var(--text-dim)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: '6px 16px' }}>Retry</button>
        </div>
      ) : (!corr && !cot) ? (
        <div style={{ ...s.dim, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
          <div style={{ fontSize: 36 }}><Link2 size="1em" aria-hidden /></div>
          <div style={{ fontSize: 'var(--fs-value)', fontWeight: 600, color: 'var(--text-dim)' }}>Correlation data unavailable</div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Ensure the data layer is running, then retry.</div>
          <button onClick={load}
            style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--info) 15%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.4)', borderRadius: 8, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', marginTop: 4 }}>
            ↻ Retry
          </button>
          <button onClick={() => navigate('/ai-chart')}
            style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--info) 12%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.35)', borderRadius: 8, color: 'var(--accent)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
            <BarChart3 size="1em" aria-hidden /> AI Chart
          </button>
        </div>
      ) : (
        <div style={s.grid}>
          {/* Correlation matrix */}
          {corr && (
            <div style={{ ...s.card, gridColumn:'span 2' }}>
              <div style={s.cardTitle}>Rolling {corr.window}-Day Correlation Matrix</div>
              {/* The server explains an empty matrix in `note` ("requires OHLCV
                  history for at least 2 symbols. Found data for: [...]") and
                  names the symbols it lacked. That was being discarded: only
                  `cot.note` was rendered, so a user waited ~20s for a blank
                  card while the remedy sat unread in the response. See F189. */}
              {(corr.symbols ?? []).length === 0 ? (
                <div style={{ padding:'18px 4px', display:'flex', flexDirection:'column', gap:8 }}>
                  <div style={{ fontSize: 'var(--fs-body)', fontWeight:600, color:'var(--text-dim)' }}>
                    Not enough price history to correlate
                  </div>
                  {corr.note && (
                    <div style={{ fontSize:12.5, color:'var(--text-muted)', lineHeight:1.55 }}>{corr.note}</div>
                  )}
                  {(corr.symbols_missing_data ?? []).length > 0 && (
                    <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)' }}>
                      Missing history for:{' '}
                      <span style={{ color:'var(--text-dim)', fontFamily:'ui-monospace, monospace' }}>
                        {(corr.symbols_missing_data ?? []).join(', ')}
                      </span>
                    </div>
                  )}
                  <button
                    onClick={() => navigate('/settings')}
                    style={{ alignSelf:'flex-start', marginTop:4, padding:'6px 14px',
                             background:'color-mix(in srgb, var(--info) 15%, var(--surface))', border:'1px solid rgb(var(--info-rgb) / 0.4)',
                             borderRadius:8, color:'var(--link)', fontSize:12.5, fontWeight:700, cursor:'pointer' }}
                  >
                    Connect a broker
                  </button>
                </div>
              ) : (
              <div style={{ overflowX:'auto' }}>
                <table style={{ borderCollapse:'collapse', fontSize: 'var(--fs-body)'}}>
                  <thead>
                    <tr>
                      <th style={s.mth} scope="col"><span className="sr-only">Symbol</span></th>
                      {(corr.symbols ?? []).map(sym => <th key={sym} style={s.mth}>{sym}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {(corr.symbols ?? []).map(row => (
                      <tr key={row}>
                        <td style={{ ...s.mtd, fontWeight:600, color:'var(--text-dim)', whiteSpace:'nowrap' }}>{row}</td>
                        {(corr.symbols ?? []).map(col => {
                          const raw = corr.matrix?.[row]?.[col];
                          const v = Number.isFinite(raw) ? (raw as number) : 0;
                          return (
                            <td key={col} style={{ ...s.mtd, background: row===col ? 'var(--surface-hover)' : `${corrColor(v)}22`, color: corrColor(v), fontWeight: row===col ? 700 : 400 }}>
                              {v.toFixed(2)}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              )}
              <div style={{ marginTop:16 }}>
                <div style={{ display:'flex', alignItems:'center', justifyContent:'space-between', marginBottom:8 }}>
                  <div style={s.cardTitle}>Key Insights</div>
                  <button
                    onClick={() => navigate('/ai-strategy')}
                    style={{ background:'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', border:'1px solid rgb(var(--ai-model-rgb) / 0.12)', borderRadius:6, color:'var(--ai-model)', fontSize: 'var(--fs-label)', fontWeight:700, padding:'4px 10px', cursor:'pointer' }}
                  >
                    <Bot size="1em" aria-hidden /> Build Strategy from Insights
                  </button>
                </div>
                {(corr.insights ?? []).map((ins, i) => (
                  <div key={i} style={{ fontSize: 'var(--fs-body)', color:'var(--text-dim)', padding:'4px 0', borderBottom:'1px solid var(--hairline)' }}>
                    • {ins}
                  </div>
                ))}
              </div>
              <div style={{ display:'flex', gap:16, marginTop:12, flexWrap:'wrap' }}>
                {[['≥ 0.7','Strong positive','var(--gain)'],['0.3–0.7','Moderate positive','#86efac'],
                  ['-0.3–0.3','Weak / none','var(--text-muted)'],['-0.7–-0.3','Moderate negative','var(--loss)'],['≤ -0.7','Strong negative','var(--loss)']].map(([range,label,color]) => (
                  <div key={range} style={{ display:'flex', alignItems:'center', gap:6, fontSize: 'var(--fs-label)'}}>
                    <div style={{ width:12, height:12, borderRadius:2, background: color as string }} />
                    <span style={{ color:'var(--text-muted)' }}>{range} {label}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* COT Sentiment */}
          {cotErr && !cot && (
            <div style={{ ...s.card }}>
              <div style={s.cardTitle}>COT Sentiment</div>
              <div style={{ fontSize:12.5, color:'var(--text-dim)', padding:'12px 0' }}>{cotErr}</div>
              <button
                onClick={load}
                style={{ padding:'6px 14px', background:'color-mix(in srgb, var(--info) 15%, var(--surface))',
                         border:'1px solid rgb(var(--info-rgb) / 0.4)', borderRadius:8,
                         color:'var(--link)', fontSize:12.5, fontWeight:700, cursor:'pointer' }}
              >
                Retry
              </button>
            </div>
          )}
          {cot && !cotAvailable && (
            <div style={s.card} data-testid="cot-unavailable">
              <div style={s.cardTitle}>CFTC COT — Gold Speculator Sentiment</div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8, color: 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 700 }}>
                <AlertTriangle size="1em" aria-hidden /> Report unavailable
              </div>
              <div style={{ marginTop: 8, fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.55 }}>
                {cot.note || 'The weekly report could not be fetched.'}
              </div>
              <div style={{ marginTop: 10, fontSize: 'var(--fs-label)', color: 'var(--text-muted)', lineHeight: 1.55 }}>
                The payload still carries <span style={{ fontFamily: 'ui-monospace, monospace' }}>net_speculator_long: {cot.net_speculator_long ?? 0}</span>{' '}
                and equal long/short counts. They are <strong style={{ color: 'var(--warn)' }}>placeholders</strong>, not positions —
                the card does not print them as a measurement, and there is no direction to trade from here.
              </div>
              <div style={{ marginTop: 10, fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' }}>
                source {cot.source || 'not stated'} · report date {cot.report_date || 'none'} · stale {String(cot.stale === true)}
              </div>
            </div>
          )}
          {cot && cotAvailable && (
            <div style={s.card}>
              <div style={s.cardTitle}>CFTC COT — Gold Speculator Sentiment</div>
              <div style={{ textAlign:'center', padding:'16px 0' }}>
                <div style={{ fontSize:'var(--fs-display)', fontWeight:800, color: cot.sentiment==='BULLISH' ? 'var(--gain)' : 'var(--loss)' }}>
                  {cot.sentiment}
                </div>
                <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-muted)', marginTop:4 }}>{cot.sentiment_strength}</div>
              </div>
              <div style={s.cotRow}>
                <span style={s.cotLabel}>Net Long</span>
                <span style={{ fontSize: 'var(--fs-title)', fontWeight:700, color: (cot.net_speculator_long ?? 0) > 0 ? 'var(--gain)' : 'var(--loss)' }}>
                  {(cot.net_speculator_long ?? 0) > 0 ? '+' : ''}{(cot.net_speculator_long ?? 0).toLocaleString()}
                </span>
              </div>
              <div style={s.cotRow}>
                <span style={s.cotLabel}>Long Positions</span>
                <span style={{ color:'var(--gain)' }}>{(cot.long_positions ?? 0).toLocaleString()}</span>
              </div>
              <div style={s.cotRow}>
                <span style={s.cotLabel}>Short Positions</span>
                <span style={{ color:'var(--loss)' }}>{(cot.short_positions ?? 0).toLocaleString()}</span>
              </div>
              {Number.isFinite(cot.weekly_change) && (
                <div style={s.cotRow}>
                  <span style={s.cotLabel}>Weekly Change</span>
                  <span style={{ color: cot.weekly_change! > 0 ? 'var(--gain)' : 'var(--loss)' }}>
                    {cot.weekly_change! > 0 ? '+' : ''}{cot.weekly_change!.toLocaleString()}
                  </span>
                </div>
              )}
              <div style={s.cotRow}>
                <span style={s.cotLabel}>Report Date</span>
                <span style={{ color:'var(--text-dim)' }}>{cot.report_date}</span>
              </div>
              <div style={{ fontSize: 'var(--fs-body)', color:'var(--text-faint)', marginTop:12, lineHeight:1.5 }}>{cot.note}</div>
              <div style={{ fontSize: 'var(--fs-label)', color:'var(--text-faint)', marginTop:8 }}>Source: {cot.source}</div>
              <button
                onClick={() => navigate('/trade', {
                  state: { signal: { symbol: 'XAU/USD', direction: cot.sentiment === 'BULLISH' ? 'BUY' : 'SELL' } }
                })}
                style={{
                  marginTop:16, width:'100%', padding:'9px 0', borderRadius:8, fontWeight:700, fontSize: 'var(--fs-body)', cursor:'pointer',
                  background: 'var(--raised)',
                  border: `1px solid ${cot.sentiment === 'BULLISH' ? 'var(--gain)' : 'var(--loss)'}`,
                  color: cot.sentiment === 'BULLISH' ? 'var(--gain)' : 'var(--loss)',
                }}
              >
                <Zap size="1em" aria-hidden /> Trade XAU/USD — {cot.sentiment}
              </button>
            </div>
          )}
        </div>
      )}
    </PageShell>
  );
};

const s: Record<string, React.CSSProperties> = {
  page: { minHeight:'100vh', background:'var(--surface)', color:'var(--text-strong)', fontFamily:"'Inter',system-ui,sans-serif", padding:24 },
  header: { display:'flex', justifyContent:'space-between', alignItems:'flex-start', marginBottom:24, flexWrap:'wrap', gap:12 },
  title: { fontSize: 'var(--fs-hero)', fontWeight:700, margin:0 },
  subtitle: { fontSize: 'var(--fs-body)', color:'var(--text-dim)', marginTop:4 },
  grid: { display:'grid', gridTemplateColumns:'repeat(auto-fit,minmax(320px,1fr))', gap:20 },
  card: { background:'var(--raised)', borderRadius:12, padding:24, border:'1px solid var(--border-strong)' },
  cardTitle: { fontSize: 'var(--fs-body)', fontWeight:600, color:'var(--text-dim)', textTransform:'uppercase', letterSpacing:'0.05em', marginBottom:16 },
  mth: { padding:'8px 12px', color:'var(--text-muted)', fontWeight:600, textAlign:'center', whiteSpace:'nowrap', borderBottom:'1px solid var(--border-strong)' },
  mtd: { padding:'8px 12px', textAlign:'center', borderBottom:'1px solid var(--hairline)' },
  cotRow: { display:'flex', justifyContent:'space-between', alignItems:'center', padding:'8px 0', borderBottom:'1px solid var(--hairline)', fontSize: 'var(--fs-body)'},
  cotLabel: { color:'var(--text-muted)', fontSize: 'var(--fs-body)'},
  wBtn: { background:'var(--raised)', border:'1px solid var(--border-strong)', borderRadius:6, color:'var(--text-muted)', padding:'5px 10px', fontSize: 'var(--fs-body)', cursor:'pointer' },
  wBtnActive: { background:'var(--link)', border:'1px solid var(--info)', color:'var(--accent-ink)' },
  dim: { color:'var(--text-faint)', textAlign:'center', padding:48 },
};

export default CorrelationDashboard;

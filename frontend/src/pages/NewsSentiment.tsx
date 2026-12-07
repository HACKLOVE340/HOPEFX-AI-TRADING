/**
 * News & Sentiment — market news feed with AI sentiment scoring.
 *
 * Wires to the roadmap news router:
 *   GET /api/sentiment/latest
 *   GET /api/news/feed
 */
import { Newspaper, Radiation } from 'lucide-react';
import { PageShell } from '../components/system/PageShell';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { newsApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';

interface Sentiment {
  symbol?: string; overall_score?: number; news_count?: number;
  bullish_pct?: number; bearish_pct?: number; neutral_pct?: number; nuclear_alert?: boolean;
}
interface Article {
  id?: string; title?: string; source?: string; published_at?: string; url?: string;
  sentiment?: string; impact?: string; nuclear_score?: number; summary?: string;
  /** Owner decision 2026-11-30: shown only, weight 0, never a trading input. */
  market_mood?: { label: string | null; status: string; weight: number; scope: string };
}

const SENT_COLOR: Record<string, string> = {
  bullish: 'var(--gain)', positive: 'var(--gain)', bearish: 'var(--loss)', negative: 'var(--loss)', neutral: 'var(--text-dim)',
};
const IMPACT_COLOR: Record<string, string> = { high: 'var(--loss)', medium: 'var(--warn)', low: 'var(--text-muted)' };

const NewsSentiment: React.FC = () => {
  const [sentiment, setSentiment] = useState<Sentiment | null>(null);
  const [articles, setArticles] = useState<Article[]>([]);
  const [expanded, setExpanded] = useState<string | number | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState('');
  const mountedRef = useRef(true);

  const load = useCallback(async () => {
    setErr('');
    const [s, f] = await Promise.allSettled([newsApi.sentimentLatest(), newsApi.feed({ limit: 50 })]);
    if (!mountedRef.current) return;
    if (s.status === 'fulfilled') setSentiment(s.value.data ?? null);
    if (f.status === 'fulfilled') setArticles(f.value.data?.articles ?? []);
    if (s.status === 'rejected' && f.status === 'rejected') {
      setErr(extractApiError(f.reason, 'Failed to load news & sentiment.'));
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    load();
    const id = window.setInterval(load, 60000);
    return () => { mountedRef.current = false; window.clearInterval(id); };
  }, [load]);

  const tiles = [
    { label: 'Sentiment', value: Number.isFinite(sentiment?.overall_score) ? (sentiment!.overall_score as number).toFixed(1) : '—' },
    { label: 'Bullish', value: Number.isFinite(sentiment?.bullish_pct) ? `${sentiment!.bullish_pct}%` : '—' },
    { label: 'Bearish', value: Number.isFinite(sentiment?.bearish_pct) ? `${sentiment!.bearish_pct}%` : '—' },
    { label: 'Articles', value: sentiment?.news_count != null ? String(sentiment.news_count) : '—' },
  ];

  return (
    <PageShell
      title="News & Sentiment"
      subtitle="Headlines the model reads, and how it scores them."
      icon={Newspaper}
      width="standard"
      actions={<button onClick={load} style={{ padding: '6px 14px', background: 'color-mix(in srgb, var(--link) 15%, var(--surface))', border: '1px solid rgb(var(--link-rgb) / 0.35)', borderRadius: 7, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>↻ Refresh</button>}
    >

      {sentiment?.nuclear_alert && (
        <div style={{ padding: '10px 14px', background: 'color-mix(in srgb, var(--loss) 9%, var(--bg))', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 'var(--space-16)', fontWeight: 600 }}>
          <Radiation size={14} aria-hidden style={{ verticalAlign: '-2px' }} /> Nuclear sentiment alert active for {sentiment.symbol ?? 'the market'}.
        </div>
      )}

      {loading && <div style={{ color: 'var(--text-muted)', padding: 'var(--space-20)' }}>Loading news…</div>}
      {!loading && err && (
        <div style={{ padding: '12px 16px', background: 'color-mix(in srgb, var(--loss) 9%, var(--bg))', border: '1px solid var(--loss)', borderRadius: 8, color: 'var(--loss)', marginBottom: 'var(--space-16)' }}>{err}</div>
      )}

      {!loading && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            {tiles.map((t) => (
              <div key={t.label} style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '14px 16px' }}>
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-6)' }}>{t.label}</div>
                <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700 }}>{t.value}</div>
              </div>
            ))}
          </div>

          {articles.length === 0 ? (
            <div style={{ color: 'var(--text-muted)', padding: 'var(--space-20)', textAlign: 'center', background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10 }}>No recent news.</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
              {articles.map((a, i) => {
                const key = a.id ?? i;
                const open = expanded === key;
                return (
                  <div key={key}
                    style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, padding: '12px 16px', color: 'inherit' }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', gap: 'var(--space-10)', flexWrap: 'wrap' }}>
                      <button
                        onClick={() => setExpanded(open ? null : key)}
                        aria-expanded={open}
                        style={{ flex: 1, minWidth: 200, fontWeight: 600, textAlign: 'left', background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', fontSize: 'var(--fs-body)' }}>
                        <span aria-hidden="true" style={{ marginRight: 'var(--space-6)' }}>{open ? '▾' : '▸'}</span>
                        <span>{a.title || '(untitled)'}</span>
                      </button>
                      {a.sentiment && <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'uppercase', color: SENT_COLOR[a.sentiment.toLowerCase()] ?? 'var(--text-dim)' }}>{a.sentiment}</span>}
                      {a.market_mood?.label && (
                        <span title={a.market_mood.scope} style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
                          Market mood: {a.market_mood.label} <span style={{ fontStyle: 'italic' }}>({a.market_mood.scope})</span>
                        </span>
                      )}
                      {a.impact && <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, textTransform: 'uppercase', color: IMPACT_COLOR[a.impact.toLowerCase()] ?? 'var(--text-muted)' }}>{a.impact}</span>}
                    </div>
                    {a.summary && <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginTop: 'var(--space-4)' }}>{a.summary}</div>}
                    {open && (
                      <div style={{ marginTop: 'var(--space-8)', paddingTop: 'var(--space-8)', borderTop: '1px solid var(--hairline)', display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 'var(--space-8)', fontSize: 'var(--fs-label)' }}>
                        <div><span style={{ color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Source</span><br />{a.source ?? '—'}</div>
                        <div><span style={{ color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Published</span><br />{a.published_at ? new Date(a.published_at).toLocaleString() : '—'}</div>
                        <div><span style={{ color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Sentiment</span><br />{a.sentiment ?? '—'}</div>
                        <div><span style={{ color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Impact</span><br />{a.impact ?? '—'}</div>
                        <div><span style={{ color: 'var(--text-faint)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Nuclear score</span><br />{a.nuclear_score ?? '—'}</div>
                      </div>
                    )}
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-4)', display: 'flex', gap: 'var(--space-12)', alignItems: 'center' }}>
                      <span>{a.source ?? ''}{a.published_at ? ` · ${a.published_at}` : ''}</span>
                      {a.url && (
                        <a href={a.url} target="_blank" rel="noreferrer" style={{ color: 'var(--link)', textDecoration: 'none', fontWeight: 600 }}>
                          Read at source ↗
                        </a>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </>
      )}
    </PageShell>
  );
};

export default NewsSentiment;

/**
 * components/panels/NewsTicker.tsx
 * Scrolling live news ticker sourced from WebSocket newsItems in Zustand store.
 * Shows the latest headlines with sentiment color-coding.
 */

import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useStore } from '../../store';
import { newsTickerState } from '../../lib/feedClaims';

interface NewsItem {
  id?: string;
  headline?: string;
  title?: string;
  sentiment?: number | string;
  source?: string;
  url?: string;
  published_at?: string;
  timestamp?: string;
}

const sentimentColor = (s: number | string | undefined): string => {
  if (s === undefined || s === null) return 'var(--text-muted)';
  const val = typeof s === 'string' ? parseFloat(s) : s;
  if (val > 0.2)  return 'var(--bull)';
  if (val < -0.2) return 'var(--bear)';
  return 'var(--warn)';
};

const sentimentLabel = (s: number | string | undefined): string => {
  if (s === undefined || s === null) return '';
  const val = typeof s === 'string' ? parseFloat(s) : s;
  if (val > 0.2)  return '▲';
  if (val < -0.2) return '▼';
  return '◆';
};

const TONE: Record<'ok' | 'warn' | 'danger' | 'muted', string> = {
  ok: 'var(--bull)',
  warn: 'var(--warn)',
  danger: 'var(--loss)',
  muted: 'var(--text-faint)',
};

export function NewsTicker() {
  const newsItems = useStore((s) => s.newsItems ?? []) as NewsItem[];
  const [paused, setPaused]   = useState(false);
  const [expanded, setExpanded] = useState(false);
  const trackRef = useRef<HTMLDivElement>(null);
  // Primitive selector: an object-returning selector is a new object per read.
  const wsStatus = useStore((s) => s.wsStatus);
  const [now, setNow] = useState(() => Date.now());
  // The label ages itself; the ticker is not re-rendered by a clock elsewhere.
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 15_000);
    return () => window.clearInterval(t);
  }, []);
  const newestAt = useMemo(() => {
    for (const item of newsItems) {
      const raw = item.published_at;
      if (!raw) continue;
      const ms = Date.parse(raw);
      if (Number.isFinite(ms)) return ms;
    }
    return null;
  }, [newsItems]);
  // The label used to be a literal "● LIVE" whatever the socket said (lib/feedClaims.ts).
  const claim = newsTickerState({ wsStatus, newestAt, now });

  if (newsItems.length === 0) return null;

  const displayed = newsItems.slice(0, 20);

  return (
    <div style={{
      background: 'var(--sunken)',
      borderBottom: '1px solid var(--raised)',
      display: 'flex',
      alignItems: 'center',
      height: expanded ? 'auto' : 28,
      flexShrink: 0,
      overflow: 'hidden',
      position: 'relative',
    }}>
      {/* Label */}
      <div style={{
        padding: '0 10px',
        borderRight: '1px solid var(--raised)',
        height: '100%',
        display: 'flex',
        alignItems: 'center',
        gap: 'var(--space-5)',
        flexShrink: 0,
        background: 'var(--surface)',
      }}>
        <span
          role="status"
          title={claim.title}
          style={{ fontSize: 'var(--fs-micro)', color: TONE[claim.tone], fontWeight: 900, letterSpacing: 2 }}
        >
          {claim.label}
        </span>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', fontWeight: 700, letterSpacing: 1.5 }}>NEWS</span>
      </div>

      {!expanded ? (
        /* Scrolling ticker */
        <div
          style={{ flex: 1, overflow: 'hidden', cursor: 'pointer' }}
          onMouseEnter={() => setPaused(true)}
          onMouseLeave={() => setPaused(false)}
          onClick={() => setExpanded(true)}
          title="Click to expand news feed"
        >
          <div
            ref={trackRef}
            style={{
              display: 'flex',
              gap: 0,
              animation: paused ? 'none' : `tickerScroll ${displayed.length * 8}s linear infinite`,
              whiteSpace: 'nowrap',
            }}
          >
            {[...displayed, ...displayed].map((item, i) => {
              const text = item.headline || item.title || '';
              const color = sentimentColor(item.sentiment);
              return (
                <span key={i} style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-6)', padding: '0 24px' }}>
                  <span style={{ fontSize: 'var(--fs-micro)', color, fontWeight: 700 }}>{sentimentLabel(item.sentiment)}</span>
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>{text}</span>
                  {item.source && (
                    <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>— {item.source}</span>
                  )}
                  <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--raised)', marginLeft: 'var(--space-8)' }}>◇</span>
                </span>
              );
            })}
          </div>
        </div>
      ) : (
        /* Expanded news list */
        <div style={{ flex: 1, maxHeight: 240, overflowY: 'auto', padding: '4px 0' }}>
          {displayed.map((item, i) => {
            const text = item.headline || item.title || '';
            const color = sentimentColor(item.sentiment);
            const ts = item.published_at || item.timestamp;
            return (
              <div key={i} style={{
                display: 'flex', alignItems: 'flex-start', gap: 'var(--space-8)',
                padding: '5px 12px', borderBottom: '1px solid var(--surface)',
              }}>
                <span style={{ fontSize: 'var(--fs-label)', color, flexShrink: 0, marginTop: 'var(--space-1)' }}>{sentimentLabel(item.sentiment)}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  {item.url ? (
                    <a href={item.url} target="_blank" rel="noopener noreferrer"
                      style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', textDecoration: 'none', lineHeight: 1.4 }}>
                      {text}
                    </a>
                  ) : (
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.4 }}>{text}</span>
                  )}
                  <div style={{ display: 'flex', gap: 'var(--space-8)', marginTop: 'var(--space-2)' }}>
                    {item.source && <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{item.source}</span>}
                    {ts && <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{new Date(ts).toLocaleTimeString()}</span>}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Collapse/expand button */}
      <button
        onClick={() => setExpanded((v) => !v)}
        style={{
          padding: '0 10px', height: '100%',
          background: 'transparent', border: 'none',
          borderLeft: '1px solid var(--raised)',
          color: 'var(--text-faint)', cursor: 'pointer', fontSize: 'var(--fs-body)',
          flexShrink: 0,
        }}
        title={expanded ? 'Collapse news' : 'Expand news'}
      >
        {expanded ? '▲' : '▼'}
      </button>

      <style>{`
        @keyframes tickerScroll {
          0%   { transform: translateX(0); }
          100% { transform: translateX(-50%); }
        }
      `}</style>
    </div>
  );
}

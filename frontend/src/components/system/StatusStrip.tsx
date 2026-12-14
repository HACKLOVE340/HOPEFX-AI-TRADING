/**
 * StatusStrip — the global status strip and environment banner
 * (INSTITUTIONAL_PAGE_STANDARD §C, batch 0).
 *
 * One line under the top bar, on every signed-in page: paper or live mode,
 * engine state, kill switch, market-data feed age, model age and the live
 * connection. Each item names its source route on hover. An item that cannot
 * be measured says "Unavailable" with the reason; nothing is green by default.
 *
 * Live mode also gets a loud banner. The mode comes from the server
 * (GET /api/health/live), never from a build flag.
 *
 * Polling cost (audit T-02): three reads a minute, all paused while the tab is
 * hidden (React Query's refetchInterval stops in the background). The mode
 * read shares the sidebar badge's cached query.
 */
import React, { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';

import { botApi, mlApi } from '../../hooks/useApi';
import { useTradingMode } from '../../hooks/useTradingMode';
import { useStore, selectFeedLive, selectWsStatus, selectIsAuth } from '../../store';
import {
  modeItem, engineItem, killSwitchItem, feedItem, modelItem, connectionItem,
  errorReason, type StripItem, type StripTone,
} from '../../lib/statusStrip';

const POLL_MS = 60_000;

const TONE_COLOUR: Record<StripTone, string> = {
  ok: 'var(--ok)',
  warn: 'var(--warn)',
  alert: 'var(--loss)',
  unknown: 'var(--text-muted)',
};

async function readHealth(): Promise<{ components?: Record<string, unknown> }> {
  const res = await fetch('/health');
  if (!res.ok) throw Object.assign(new Error(`HTTP ${res.status}`), { status: res.status });
  return res.json();
}

export function useStatusStripItems(): StripItem[] {
  const mode = useTradingMode();
  const lastDataAt = useStore((s) => s.lastDataAt);
  const feedLive = useStore(selectFeedLive);
  const wsStatus = useStore(selectWsStatus);

  const health = useQuery({
    queryKey: ['status-strip', 'health'],
    queryFn: readHealth,
    refetchInterval: POLL_MS,
    staleTime: POLL_MS,
    retry: false,
  });
  const kill = useQuery({
    queryKey: ['status-strip', 'kill-switch'],
    queryFn: async () => (await botApi.killSwitchStatus()).data,
    refetchInterval: POLL_MS,
    staleTime: POLL_MS,
    retry: false,
  });
  const model = useQuery({
    queryKey: ['status-strip', 'ml-health'],
    queryFn: async () => (await mlApi.health()).data,
    refetchInterval: POLL_MS,
    staleTime: POLL_MS,
    retry: false,
  });

  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 5_000);
    return () => clearInterval(t);
  }, []);

  return [
    modeItem(mode, null),
    engineItem(health.data?.components?.engine, errorReason(health.error)),
    killSwitchItem(kill.data, errorReason(kill.error)),
    feedItem(lastDataAt, feedLive, now),
    modelItem(model.data, errorReason(model.error), now),
    connectionItem(wsStatus),
  ];
}

export const LiveBanner: React.FC = () => (
  <div
    role="alert"
    data-testid="live-mode-banner"
    style={{
      padding: '4px var(--space-16)', textAlign: 'center', fontWeight: 700,
      fontSize: 'var(--fs-label)', letterSpacing: 0.6, textTransform: 'uppercase',
      background: 'var(--loss)', color: 'var(--on-danger)',
    }}
  >
    Live trading — orders on this deployment use real money
  </div>
);

export const StatusStrip: React.FC = () => {
  const isAuth = useStore(selectIsAuth);
  const items = useStatusStripItems();
  if (!isAuth) return null;
  const live = items[0]?.value === 'LIVE';

  return (
    <>
      {live && <LiveBanner />}
      <div
        role="region"
        aria-label="Platform status"
        data-testid="status-strip"
        style={{
          display: 'flex', flexWrap: 'wrap', alignItems: 'center',
          gap: 'var(--space-4) var(--space-16)', padding: '4px var(--space-16)',
          borderBottom: '1px solid var(--border)', background: 'var(--surface)',
          fontSize: 'var(--fs-tiny)',
        }}
      >
        {items.map((it) => (
          <span
            key={it.key}
            data-testid={`status-strip-${it.key}`}
            data-tone={it.tone}
            title={`Source: ${it.source}`}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)', minWidth: 0 }}
          >
            <span aria-hidden style={{
              width: 7, height: 7, borderRadius: '50%', flexShrink: 0,
              background: TONE_COLOUR[it.tone],
            }} />
            <span style={{ color: 'var(--text-muted)' }}>{it.label}:</span>
            <span style={{ color: it.tone === 'unknown' ? 'var(--text-muted)' : 'var(--text-strong)', fontWeight: 600 }}>
              {it.value}
            </span>
          </span>
        ))}
      </div>
    </>
  );
};

export default StatusStrip;

/**
 * GeopoliticalPanel.tsx
 *
 * Displays live geopolitical risk intelligence from /api/news/geopolitical/*.
 * Polls every 5 minutes (matching the backend cache TTL).
 *
 * Shows:
 * - Global risk score gauge
 * - Gold outlook direction badge
 * - Active conflicts / sanctions / hotspots counts
 * - Top 5 key events with severity badges
 * - Trading recommendations
 */

import React, { memo } from 'react';
import { useQuery } from '@tanstack/react-query';
import {
  fetchGeopoliticalAssessment,
  fetchGeopoliticalSignal,
  queryKeys,
  type GeopoliticalAssessment,
  type GeopoliticalSignal,
} from '../services/chart-api';

// ─── Severity colour map ──────────────────────────────────────────────────────

const SEVERITY_COLORS: Record<string, string> = {
  critical: 'var(--loss)',
  high:     '#ff6600',
  medium:   '#ffcc00',
  low:      '#00cc66',
  info:     '#3399ff',
};

const OUTLOOK_COLORS: Record<string, string> = {
  strongly_bullish: 'var(--gain)',
  bullish:          '#00cc66',
  neutral:          'var(--text-dim)',
  bearish:          '#ff6600',
  strongly_bearish: 'var(--loss)',
};

// ─── Sub-components ───────────────────────────────────────────────────────────

const RiskGauge = memo(({ score }: { score: number }) => {
  const color =
    score >= 70 ? '#ff0033' :
    score >= 50 ? '#ff6600' :
    score >= 30 ? '#ffcc00' : '#00cc66';

  return (
    <div style={s.gaugeWrap}>
      <div style={s.gaugeHeader}>
        <span style={s.gaugeLabel}>GLOBAL RISK</span>
        <span style={{ ...s.gaugeScore, color }}>{Number.isFinite(score) ? score.toFixed(0) : '—'}/100</span>
      </div>
      <div style={s.gaugeTrack}>
        <div
          style={{
            ...s.gaugeFill,
            width: `${score}%`,
            background: `linear-gradient(90deg, #00ff88 0%, ${color} 100%)`,
            boxShadow: score >= 70 ? `0 0 8px ${color}` : 'none',
          }}
        />
        {[30, 50, 70].map((pct) => (
          <div key={pct} style={{ ...s.gaugeMarker, left: `${pct}%` }} />
        ))}
      </div>
    </div>
  );
});

const OutlookBadge = memo(({ outlook }: { outlook: string }) => {
  const color = OUTLOOK_COLORS[outlook] ?? 'var(--text-faint)';
  const label = outlook.replace(/_/g, ' ').toUpperCase();
  return (
    <div style={{ ...s.outlookBadge, borderColor: color, color }}>
      {label}
    </div>
  );
});

const SignalBadge = memo(({ signal }: { signal: GeopoliticalSignal }) => {
  const dirColor =
    signal.direction === 'BUY'  ? 'var(--gain)' :
    signal.direction === 'SELL' ? '#ff0033' : '#94a3b8';
  // Ink follows the fill, not the theme: #ff0033 and #94a3b8 are bright in
  // both palettes (black on them is 5.30:1 and 8.19:1); the token gain fill
  // takes the theme's own gain ink, which flips with the fill in light.
  const dirInk = signal.direction === 'BUY' ? 'var(--on-gain)' : '#000';
  return (
    <div style={s.signalRow}>
      <span style={{ ...s.dirBadge, background: dirColor, color: dirInk }}>
        {signal.direction}
      </span>
      <span style={s.signalMeta}>
        str {(signal.strength * 100).toFixed(0)}% · conf {(signal.confidence * 100).toFixed(0)}%
      </span>
    </div>
  );
});

const CountRow = memo(({ label, value, color }: { label: string; value: number; color: string }) => (
  <div style={s.countRow}>
    <span style={s.countLabel}>{label}</span>
    <span style={{ ...s.countValue, color }}>{value}</span>
  </div>
));

const EventItem = memo(({ event }: { event: GeopoliticalAssessment['key_events'][0] }) => {
  const color = SEVERITY_COLORS[event.severity] ?? 'var(--text-faint)';
  return (
    <div style={s.eventItem}>
      <div style={{ ...s.severityDot, background: color }} />
      <div style={s.eventContent}>
        <span style={s.eventTitle}>{event.title}</span>
        <span style={s.eventMeta}>
          {event.region} · {event.source} · risk {Number.isFinite(event.risk_score) ? event.risk_score.toFixed(0) : '—'}
        </span>
      </div>
    </div>
  );
});

// ─── Main panel ───────────────────────────────────────────────────────────────

interface Props {
  className?: string;
}

type GeoAssessment = Awaited<ReturnType<typeof fetchGeopoliticalAssessment>>;

const withListDefaults = (a: NonNullable<GeoAssessment>): NonNullable<GeoAssessment> => ({
  ...a,
  key_events: Array.isArray(a.key_events) ? a.key_events : [],
  high_risk_regions: Array.isArray(a.high_risk_regions) ? a.high_risk_regions : [],
  trading_recommendations: Array.isArray(a.trading_recommendations) ? a.trading_recommendations : [],
});

const GeopoliticalPanel = memo(({ className }: Props) => {
  const { data: assessment, isLoading: loadingAssessment, error: errAssessment } =
    useQuery({
      queryKey: queryKeys.geoAssessment(),
      // A partial payload is still a payload: default the list fields once here,
      // so every read below is safe without a guard per field.
      queryFn: async () => {
        const a = await fetchGeopoliticalAssessment();
        return a ? withListDefaults(a) : a;
      },
      refetchInterval: 5 * 60 * 1000, // 5 min — matches backend cache TTL
      staleTime: 4 * 60 * 1000,
      retry: 2,
    });

  const { data: signal, isLoading: loadingSignal } =
    useQuery({
      queryKey: queryKeys.geoSignal(),
      queryFn: fetchGeopoliticalSignal,
      refetchInterval: 5 * 60 * 1000,
      staleTime: 4 * 60 * 1000,
      retry: 2,
    });

  if (loadingAssessment && !assessment) {
    return (
      <div style={s.panel} className={className}>
        <div style={s.loading}>Loading geopolitical intelligence…</div>
      </div>
    );
  }

  if (errAssessment && !assessment) {
    return (
      <div style={s.panel} className={className}>
        <div style={s.error}>Geopolitical data unavailable</div>
      </div>
    );
  }

  if (!assessment) return null;

  const score = assessment.global_risk_score;
  const dataUnavailable =
    (assessment as { data_available?: boolean }).data_available === false ||
    typeof score !== 'number' ||
    !Number.isFinite(score);

  if (dataUnavailable) {
    return (
      <div style={s.panel} className={className}>
        <div style={s.header}>
          <span style={s.title}>GEOPOLITICAL RISK</span>
        </div>
        <div style={s.error} role="status">
          Geopolitical data unavailable — live feed has not reported a measured risk score.
        </div>
      </div>
    );
  }

  const topEvents = (assessment.key_events ?? []).slice(0, 5);

  return (
    <div style={s.panel} className={className}>
      {/* Header */}
      <div style={s.header}>
        <span style={s.title}>GEOPOLITICAL RISK</span>
        <span style={s.timestamp}>
          {new Date(assessment.timestamp).toLocaleTimeString()}
        </span>
      </div>

      {/* Risk gauge */}
      <RiskGauge score={score} />

      {/* Gold outlook + signal */}
      <div style={s.outlookRow}>
        <OutlookBadge outlook={assessment.gold_outlook} />
        {signal && !loadingSignal && <SignalBadge signal={signal} />}
      </div>

      {/* Counts */}
      <div style={s.countsGrid}>
        <CountRow label="Conflicts"  value={assessment.active_conflicts} color="var(--loss)" />
        <CountRow label="Sanctions"  value={assessment.sanctions_count}  color="var(--warn)" />
        <CountRow label="Hotspots"   value={assessment.hotspots}         color="var(--warn)" />
      </div>

      {/* High-risk regions */}
      {assessment.high_risk_regions.length > 0 && (
        <div style={s.regionsRow}>
          {(assessment.high_risk_regions ?? []).slice(0, 4).map((r) => (
            <span key={r} style={s.regionPill}>{r}</span>
          ))}
        </div>
      )}

      {/* Key events */}
      {topEvents.length > 0 && (
        <div style={s.eventsSection}>
          <span style={s.sectionLabel}>KEY EVENTS</span>
          {topEvents.map((evt, i) => (
            <EventItem key={i} event={evt} />
          ))}
        </div>
      )}

      {/* Recommendations */}
      {assessment.trading_recommendations.length > 0 && (
        <div style={s.recsSection}>
          <span style={s.sectionLabel}>RECOMMENDATIONS</span>
          {(assessment.trading_recommendations ?? []).slice(0, 3).map((rec, i) => (
            <div key={i} style={s.recItem}>› {rec}</div>
          ))}
        </div>
      )}
    </div>
  );
});

export default GeopoliticalPanel;

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  panel: {
    display: 'flex', flexDirection: 'column', gap: 'var(--space-10)',
    padding: '12px 14px',
    background: 'rgba(6,13,24,0.97)',
    border: '1px solid var(--raised)',
    borderRadius: 8,
    color: 'var(--text)',
    fontFamily: 'monospace',
    fontSize: 'var(--fs-body)',
    minWidth: 240,
  },
  header: {
    display: 'flex', justifyContent: 'space-between', alignItems: 'center',
  },
  title: {
    fontSize: 'var(--fs-label)', fontWeight: 800, letterSpacing: 2, color: 'var(--text-muted)',
  },
  timestamp: {
    fontSize: 'var(--fs-micro)', color: 'var(--text-faint)',
  },
  loading: { color: 'var(--text-faint)', textAlign: 'center', padding: 'var(--space-16)' },
  error:   { color: 'var(--warn)', textAlign: 'center', padding: 'var(--space-16)' },

  // Gauge
  gaugeWrap: { display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' },
  gaugeHeader: { display: 'flex', justifyContent: 'space-between' },
  gaugeLabel: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', letterSpacing: 1.5, fontWeight: 700 },
  gaugeScore: { fontSize: 'var(--fs-body)', fontWeight: 700 },
  gaugeTrack: {
    position: 'relative', height: 6, background: 'var(--raised)', borderRadius: 3,
  },
  gaugeFill: {
    position: 'absolute', left: 0, top: 0, height: '100%',
    borderRadius: 3, transition: 'width 0.6s ease',
  },
  gaugeMarker: {
    position: 'absolute', top: -2, width: 1, height: 10,
    background: 'var(--surface-hover)', transform: 'translateX(-50%)',
  },

  // Outlook + signal
  outlookRow: { display: 'flex', alignItems: 'center', gap: 'var(--space-8)', flexWrap: 'wrap' },
  outlookBadge: {
    padding: '3px 10px', border: '1px solid', borderRadius: 4,
    fontSize: 'var(--fs-label)', fontWeight: 800, letterSpacing: 1,
  },
  signalRow: { display: 'flex', alignItems: 'center', gap: 'var(--space-6)' },
  dirBadge: {
    padding: '2px 8px', borderRadius: 4, fontSize: 'var(--fs-label)', fontWeight: 800,
  },
  signalMeta: { fontSize: 'var(--fs-micro)', color: 'var(--text-muted)' },

  // Counts
  countsGrid: { display: 'flex', gap: 'var(--space-12)' },
  countRow: { display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 'var(--space-2)' },
  countLabel: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', letterSpacing: 1.5, fontWeight: 700 },
  countValue: { fontSize: 'var(--fs-title)', fontWeight: 900 },

  // Regions
  regionsRow: { display: 'flex', flexWrap: 'wrap', gap: 'var(--space-4)' },
  regionPill: {
    padding: '2px 8px', borderRadius: 10,
    background: 'var(--surface-hover)', border: '1px solid #1e3a5f',
    fontSize: 'var(--fs-micro)', color: 'var(--text-dim)',
  },

  // Events
  eventsSection: { display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' },
  sectionLabel: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', letterSpacing: 2, fontWeight: 700 },
  eventItem: { display: 'flex', alignItems: 'flex-start', gap: 'var(--space-8)' },
  severityDot: { width: 8, height: 8, borderRadius: '50%', flexShrink: 0, marginTop: 'var(--space-3)' },
  eventContent: { display: 'flex', flexDirection: 'column', gap: 'var(--space-1)' },
  eventTitle: { fontSize: 'var(--fs-label)', color: 'var(--text-dim)', lineHeight: 1.3 },
  eventMeta: { fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' },

  // Recommendations
  recsSection: { display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' },
  recItem: { fontSize: 'var(--fs-micro)', color: 'var(--text-dim)', lineHeight: 1.4 },
};

/**
 * pages/GeopoliticalRiskPage.tsx
 *
 * Geopolitical risk intelligence dashboard.
 *
 * Layout:
 *   - Left column : GeopoliticalPanel (risk score, signal, events, recommendations)
 *   - Right column: World Monitor map section — crisis hotspots, all regions,
 *                   live layer selector, embedded iframe deep-links
 */

import { PageShell } from '../components/system/PageShell';
import React, { memo, useEffect, useState, useMemo } from 'react';
import { Link } from 'react-router-dom';
import { RelatedPages } from '../components';
import { Ban, BarChart3, Calendar, CalendarDays, Circle, CloudLightning, Flag, Flame, Fuel, Globe, Globe2, Hand, Landmark, LineChart, Link2, MapIcon, Medal, Microscope, Mountain, Newspaper, Plug, Radiation, Radio, Server, Shield, Ship, Swords, Waves, Zap } from 'lucide-react';
import { CrossLinkBar } from '../components';
import { useQuery } from '@tanstack/react-query';
import { GeopoliticalPanel } from '../features/chart-bot';
import {
  fetchGeopoliticalAssessment,
  fetchWorldMonitorViews,
  queryKeys,
  type GeopoliticalAssessment,
  type WorldMonitorViews,
} from '../features/chart-bot/services/chart-api';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import type { LucideIcon } from 'lucide-react';

// ─── Constants ────────────────────────────────────────────────────────────────

const CRISIS_ICONS: Record<string, LucideIcon> = {
  ukraine_russia:   Swords,
  israel_gaza:      Flame,
  red_sea_houthi:   Ship,
  taiwan_strait:    Globe,
  sudan_africa:     Globe,
  korea_peninsula:  Radiation,
};

const REGION_ICONS: Record<string, LucideIcon> = {
  global:                    Globe,
  americas:                  Globe,
  europe:                    Landmark,
  middle_east_north_africa:  Fuel,
  asia_pacific:              Globe,
  africa:                    Globe,
  oceania:                   Waves,
};

// Components, not characters. A glyph here could not take the layer's colour,
// rendered differently on every OS, and was announced literally by a screen
// reader beside a label that already said the same word.
const LAYER_ICONS: Record<string, LucideIcon> = {
  conflicts:    Swords,
  hotspots:     Flame,
  sanctions:    Ban,
  weather:      CloudLightning,
  outages:      Zap,
  natural:      Mountain,
  military:     Shield,
  protests:     Hand,
  nuclear:      Radiation,
  pipelines:    Fuel,
  cables:       Plug,
  datacenters:  Server,
};

const LAYER_COLORS: Record<string, string> = {
  conflicts:    'var(--loss)',
  hotspots:     '#ff4444',
  sanctions:    '#ff6600',
  weather:      'var(--link)',
  outages:      'var(--warn)',
  natural:      'var(--loss)',
  military:     'var(--accent)',
  protests:     'var(--warn)',
  nuclear:      '#22d3ee',
  pipelines:    '#84cc16',
  cables:       'var(--link)',
  datacenters:  'var(--link)',
};

type TabGroup = 'crisis' | 'regions' | 'gold';

// ─── Layer selector ───────────────────────────────────────────────────────────

interface LayerSelectorProps {
  allLayers: string[];
  active: Set<string>;
  onChange: (layer: string) => void;
}

const LayerSelector = memo(({ allLayers, active, onChange }: LayerSelectorProps) => (
  <div style={s.layerGrid}>
    {allLayers.map((layer) => {
      const on = active.has(layer);
      const color = LAYER_COLORS[layer] ?? 'var(--text-muted)';
      return (
        <button
          key={layer}
          style={{
            ...s.layerBtn,
            borderColor: on ? color : 'var(--accent-soft)',
            background: on ? `${color}18` : 'rgba(255,255,255,0.02)',
            color: on ? color : 'var(--text-faint)',
          }}
          onClick={() => onChange(layer)}
          aria-pressed={on}
          title={`Toggle ${layer} layer`}
        >
          <span>{(() => { const Icon = LAYER_ICONS[layer] ?? Circle; return <Icon size="1em" aria-hidden />; })()}</span>
          {layer}
        </button>
      );
    })}
  </div>
));

// ─── World Monitor section ────────────────────────────────────────────────────

interface WorldMonitorSectionProps {
  data: WorldMonitorViews;
}

/**
 * Visually hidden, for facts only a screen reader needs to hear — the platform had no such utility, and
 * "opens in a new tab" is the kind of thing sighted readers infer from the ↗ and everyone else has to be told.
 */
const hidden: React.CSSProperties = {
  position: 'absolute', width: 1, height: 1, padding: 0, margin: -1,
  overflow: 'hidden', clip: 'rect(0 0 0 0)', whiteSpace: 'nowrap', border: 0,
};

const WorldMonitorSection = memo(({ data }: WorldMonitorSectionProps) => {
  const [tabGroup, setTabGroup] = useState<TabGroup>('crisis');
  const [activeCrisis, setActiveCrisis] = useState<string>(
    Object.keys(data.crisis_views ?? {})[0] ?? 'ukraine_russia',
  );
  const [activeRegion, setActiveRegion] = useState<string>('global');
  const [activeGold, setActiveGold] = useState<string>(
    Object.keys(data.gold_relevant_views ?? {})[0] ?? 'global_overview',
  );
  const [activeLayers, setActiveLayers] = useState<Set<string>>(
    () => new Set(data.available_layers ?? []),
  );

  /**
   * Whether the embedded map is actually on screen.
   *
   * This card used to print `● LIVE` beside WORLD MONITOR no matter what. Nothing in the payload supports
   * that claim: it carries URLs the backend builds, no fetch time, no freshness, no confirmation that
   * worldmonitor.app is reachable — and the page already had a state for "backend could not reach it". So
   * the label now derives from the frame's own load event, and when the embed never loads the reader is told
   * that instead of being shown a live-looking map that is not there.
   */
  const [mapStatus, setMapStatus] = useState<'loading' | 'loaded' | 'stalled'>('loading');

  const toggleLayer = (layer: string) => {
    setActiveLayers((prev) => {
      const next = new Set(prev);
      if (next.has(layer)) { next.delete(layer); } else { next.add(layer); }
      return next;
    });
  };

  // Build iframe URL by injecting active layers into the selected base URL
  const baseUrl = useMemo(() => {
    if (tabGroup === 'crisis') return data.crisis_views[activeCrisis] ?? data.full_global_url;
    if (tabGroup === 'regions') return data.all_region_views[activeRegion] ?? data.full_global_url;
    return data.gold_relevant_views[activeGold] ?? data.full_global_url;
  }, [tabGroup, activeCrisis, activeRegion, activeGold, data]);

  const iframeUrl = useMemo(() => {
    if (!baseUrl || activeLayers.size === 0) return baseUrl;
    const layerStr = [...activeLayers].join(',');
    return baseUrl.replace(/layers=[^&]*/i, `layers=${layerStr}`);
  }, [baseUrl, activeLayers]);

  useEffect(() => {
    setMapStatus('loading');
    // A third-party frame that is blocked or unreachable may never fire `load`, so the timer is what turns
    // silence into a state the reader can see. Eight seconds is long enough for a slow embed, short enough
    // that a blocked one is not left looking live.
    const timer = setTimeout(() => setMapStatus((state) => (state === 'loading' ? 'stalled' : state)), 8000);
    return () => clearTimeout(timer);
  }, [iframeUrl]);

  const crisisKeys = Object.keys(data.crisis_views ?? {});
  const regionKeys = Object.keys(data.all_region_views ?? {});
  const goldKeys = Object.keys(data.gold_relevant_views ?? {});

  const GOLD_LABELS: Record<string, string> = {
    middle_east:     'Middle East',
    eastern_europe:  'Eastern Europe',
    asia_pacific:    'Asia Pacific',
    global_overview: 'Global Overview',
  };

  return (
    <div data-surface="ai" style={s.wmCard}>
      {/* ── Header ── */}
      <div style={s.wmHeader}>
        <div style={s.wmTitleRow}>
          <span style={s.wmTitle}>WORLD MONITOR{' '}
            <span
              role="status"
              style={{
                ...s.liveDot,
                // Only the frame's own load event moves this, and `loaded` claims no more than it can see.
                color: mapStatus === 'loaded' ? 'var(--text-dim)'
                  : mapStatus === 'stalled' ? 'var(--warn)'
                  : 'var(--text-faint)',
                animation: mapStatus === 'loading' ? 'hk-pulse 2s infinite' : 'none',
              }}
              title="Rendered by worldmonitor.app. This page cannot see whether that site's data is current."
            >
              {mapStatus === 'loaded' ? 'EMBEDDED · MAP LOADED'
                : mapStatus === 'stalled' ? 'EMBED NOT LOADING — open it directly'
                : 'LOADING MAP…'}
            </span>
          </span>
          <a href={data.base_url} target="_blank" rel="noopener noreferrer" style={s.wmExtLink}>
            ↗ worldmonitor.app<span style={hidden}> (opens in a new tab)</span>
          </a>
        </div>
        <p style={s.wmSubtitle}>
          Real-time geopolitical intelligence · conflicts · sanctions · military · nuclear · infrastructure
        </p>
      </div>

      {/* ── Group selector ── */}
      <div style={s.groupRow}>
        {(['crisis', 'regions', 'gold'] as TabGroup[]).map((g) => (
          <button
            key={g}
            style={{ ...s.groupBtn, ...(tabGroup === g ? s.groupBtnActive : {}) }}
            aria-pressed={tabGroup === g}
            onClick={() => setTabGroup(g)}
          >
            {g === 'crisis' ? <><Flame size="1em" aria-hidden /> Crisis Zones</> : g === 'regions' ? <><Globe size="1em" aria-hidden /> All Regions</> : <><Medal size="1em" aria-hidden /> Gold Intel</>}
          </button>
        ))}
      </div>

      {/* ── Tabs for active group ── */}
      <div style={s.tabRow}>
        {tabGroup === 'crisis' && crisisKeys.map((key) => (
          <button
            key={key}
            style={{ ...s.tab, ...(activeCrisis === key ? s.tabActive : {}) }}
            onClick={() => setActiveCrisis(key)}
          >
            {(() => { const I = CRISIS_ICONS[key] ?? Flag; return <I size="1em" aria-hidden />; })()} {data.crisis_labels[key] ?? key.replace(/_/g, ' ')}
          </button>
        ))}
        {tabGroup === 'regions' && regionKeys.map((key) => (
          <button
            key={key}
            style={{ ...s.tab, ...(activeRegion === key ? s.tabActive : {}) }}
            onClick={() => setActiveRegion(key)}
          >
            {(() => { const I = REGION_ICONS[key] ?? MapIcon; return <I size="1em" aria-hidden />; })()} {data.region_labels[key] ?? key.replace(/_/g, ' ')}
          </button>
        ))}
        {tabGroup === 'gold' && goldKeys.map((key) => (
          <button
            key={key}
            style={{ ...s.tab, ...(activeGold === key ? s.tabActive : {}) }}
            onClick={() => setActiveGold(key)}
          >
            {(() => { const I = REGION_ICONS[key] ?? MapIcon; return <I size="1em" aria-hidden />; })()} {GOLD_LABELS[key] ?? key.replace(/_/g, ' ')}
          </button>
        ))}
      </div>

      {/* ── Embedded iframe ── */}
      <div style={s.iframeWrap}>
        <iframe
          key={iframeUrl}
          src={iframeUrl}
          onLoad={() => setMapStatus('loaded')}
          style={s.iframe}
          title="World Monitor — Geopolitical Intelligence (embedded from worldmonitor.app)"
          sandbox="allow-scripts allow-same-origin allow-popups allow-forms"
          loading="lazy"
          referrerPolicy="no-referrer"
        />
      </div>

      {/* ── Layer selector ── */}
      <div style={s.layerSection}>
        <div style={s.layerHeader}>
          <span style={s.sectionLabel}>ACTIVE LAYERS</span>
          <div style={s.layerActions}>
            <button style={s.layerActionBtn} onClick={() => setActiveLayers(new Set(data.available_layers ?? []))}>
              ALL
            </button>
            <button style={s.layerActionBtn} onClick={() => setActiveLayers(new Set(['conflicts', 'hotspots', 'military', 'sanctions']))}>
              TACTICAL
            </button>
            <button style={s.layerActionBtn} onClick={() => setActiveLayers(new Set(['nuclear', 'military', 'conflicts']))}>
              NUCLEAR
            </button>
            <button style={s.layerActionBtn} onClick={() => setActiveLayers(new Set())}>
              CLEAR
            </button>
          </div>
        </div>
        {data.available_layers && (
          <LayerSelector allLayers={data.available_layers} active={activeLayers} onChange={toggleLayer} />
        )}
      </div>

      {/* ── Open in new tab ── */}
      <div style={s.openRow}>
        <span style={s.sectionLabel}>OPEN IN NEW TAB →</span>
        <a href={iframeUrl} target="_blank" rel="noopener noreferrer" style={s.openBtn}>
          Current View ↗<span style={hidden}> (opens in a new tab)</span>
        </a>
        <a href={data.full_global_url} target="_blank" rel="noopener noreferrer" style={s.openBtn}>
          Full Global ↗<span style={hidden}> (opens in a new tab)</span>
        </a>
        <a href={data.base_url} target="_blank" rel="noopener noreferrer" style={s.openBtn}>
          WorldMonitor ↗<span style={hidden}> (opens in a new tab)</span>
        </a>
      </div>
    </div>
  );
});

// ─── Loading / error fallback ─────────────────────────────────────────────────

const WorldMonitorFallback = memo(({ error }: { error?: boolean }) => (
  <div data-surface="ai" style={{ ...s.wmCard, ...s.fallback }}>
    <span style={s.wmTitle}>WORLD MONITOR</span>
    {error ? (
      <p style={s.fallbackText}>
        Map unavailable — backend could not reach worldmonitor.app.
        <br />
        <a href="https://worldmonitor.app" target="_blank" rel="noopener noreferrer" style={s.wmExtLink}>
          Open worldmonitor.app directly ↗
        </a>
      </p>
    ) : (
      <p style={s.fallbackText}>Loading WorldMonitor intelligence…</p>
    )}
  </div>
));

// ─── Page ─────────────────────────────────────────────────────────────────────

const GeopoliticalRiskPage: React.FC = () => {
  const { data: wmData, isLoading: wmLoading, isError: wmError } = useQuery({
    queryKey: queryKeys.geoWorldMonitor(),
    queryFn: fetchWorldMonitorViews,
    staleTime: 60 * 60 * 1000,
    retry: 1,
  });
  // The panel beside this board already reads the assessment under this key; asking here is a
  // cache hit, not a second request, so the board and the panel cannot disagree.
  const assessment = useQuery<GeopoliticalAssessment>({
    queryKey: queryKeys.geoAssessment(),
    queryFn: fetchGeopoliticalAssessment,
    staleTime: 5 * 60 * 1000,
    retry: 1,
  });

  const board = useMemo<AutoBoardConfig>(() => ({
    id: 'geo',
    title: 'Geopolitical board',
    subtitle: 'world monitor · assessment',
    sources: [
      {
        id: 'world-monitor',
        label: 'World monitor',
        endpoint: '/api/news/geopolitical/world-monitor',
        state: wmLoading ? 'loading' : wmError ? 'error' : 'ready',
        error: wmError ? 'the world-monitor endpoint did not answer' : null,
        payload: wmData,
      },
      {
        id: 'assessment',
        label: 'Assessment',
        endpoint: '/api/news/geopolitical/assessment',
        state: assessment.isLoading ? 'loading' : assessment.isError ? 'error' : 'ready',
        error: assessment.isError ? 'the assessment endpoint did not answer' : null,
        payload: assessment.data,
        note: assessment.data ? `gold outlook ${assessment.data.gold_outlook} · ${assessment.data.active_conflicts} conflicts` : null,
      },
    ],
    reload: () => { void assessment.refetch(); },
  }), [wmData, wmLoading, wmError, assessment]);

  return (
    <PageShell reads={false} width="wide"
        title="Geopolitical Risk Intelligence"
        icon={Globe2}
        subtitle="Live conflict, sanctions, nuclear, infrastructure and instability data — XAU/USD safe-haven impact"
        breadcrumbs={[
          { label: 'Dashboard',    href: '/dashboard' },
          { label: 'Analytics',    href: '/performance' },
          { label: 'Geopolitical Risk' },
        ]}
        actions={
          <div style={{ display: 'flex', gap: 8 }}>
            <Link to="/research"
              style={{ background: 'color-mix(in srgb, var(--ai-model) 10%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.1)', borderRadius: 8, color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '7px 14px', textDecoration: 'none' }}>
              <Microscope size="1em" aria-hidden /> Research
            </Link>
            <Link to="/correlation"
              style={{ background: 'rgb(var(--link-rgb) / 0.1)', border: '1px solid rgb(var(--link-rgb) / 0.3)', borderRadius: 8, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '7px 14px', textDecoration: 'none' }}>
              <BarChart3 size="1em" aria-hidden /> Correlation
            </Link>
            <Link to="/nuclear"
              style={{ background: 'color-mix(in srgb, var(--loss) 6%, var(--surface))', border: '1px solid rgb(var(--loss-rgb) / 0.1)', borderRadius: 8, color: 'var(--loss)', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '7px 14px', textDecoration: 'none' }}>
              <Radiation size="1em" aria-hidden /> Nuclear AI
            </Link>
            <Link
              to="/trade"
              state={{ signal: { symbol: 'XAU/USD', direction: 'BUY' } }}
              style={{ background: 'color-mix(in srgb, var(--gain) 10%, var(--surface))', border: '1px solid rgb(var(--gain-rgb) / 0.3)', borderRadius: 8, color: 'var(--gain)', fontSize: 'var(--fs-body)', fontWeight: 600, padding: '7px 14px', textDecoration: 'none' }}
              title="Gold tends to rally during geopolitical risk — buy XAU/USD"
            >
              <Zap size="1em" aria-hidden /> Trade XAU/USD
            </Link>
          </div>
        }
    >

      <PayloadWorkspace config={board} testId="geopolitical-workspace" height={300} />

      <div style={s.grid}>
        <div style={s.leftCol}>
          <GeopoliticalPanel />
        </div>
        <div style={s.rightCol}>
          {wmLoading && !wmData ? (
            <WorldMonitorFallback />
          ) : wmError || !wmData ? (
            <WorldMonitorFallback error />
          ) : (
            <WorldMonitorSection data={wmData} />
          )}
        </div>
      </div>

      <CrossLinkBar title="Related" style={{ marginTop: 8 }} links={[
        { label: 'Research',          href: '/research',    icon: Microscope, color: 'var(--ai-model)' },
        { label: 'Correlation',       href: '/correlation', icon: Link2, color: 'var(--focus)' },
        { label: 'Economic Calendar', href: '/calendar',    icon: Calendar, color: 'var(--warn)' },
        { label: 'Nuclear AI',        href: '/nuclear',     icon: Radiation, color: 'var(--loss)' },
        { label: 'Signal Feed',       href: '/signals',     icon: Radio, color: 'var(--gain)' },
        { label: 'Trade XAU/USD',     href: '/trade',       icon: Zap, color: 'var(--warn)' },
      ]} />
      <RelatedPages
        links={[
          { to: '/nuclear', label: 'Nuclear AI', hint: 'The hedge this feeds', icon: Radiation },
          { to: '/news', label: 'News & sentiment', hint: 'Source headlines', icon: Newspaper },
          { to: '/calendar', label: 'Economic calendar', hint: 'Scheduled risk events', icon: CalendarDays },
          { to: '/correlation', label: 'Correlation', hint: 'How assets move together', icon: LineChart },
        ]}
      />

    </PageShell>
  );
};

export default GeopoliticalRiskPage;

// ─── Styles ───────────────────────────────────────────────────────────────────

const s: Record<string, React.CSSProperties> = {
  page: {
    padding: '24px 28px',
    maxWidth: 1500,
    margin: '0 auto',
    fontFamily: 'monospace',
    color: 'var(--text)',
  },
  pageHeader: { marginBottom: 24, display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', flexWrap: 'wrap', gap: 12 },
  pageTitle: {
    margin: 0,
    fontSize: 'var(--fs-head)',
    fontWeight: 800,
    color: 'var(--text)',
    letterSpacing: 0.5,
  },
  pageSubtitle: { margin: '6px 0 0', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' },

  grid: {
    display: 'grid',
    gridTemplateColumns: 'minmax(260px, 320px) 1fr',
    gap: 20,
    alignItems: 'start',
  },
  leftCol: { position: 'sticky' as const, top: 20 },
  rightCol: { minWidth: 0 },

  wmCard: {
    display: 'flex',
    flexDirection: 'column',
    gap: 12,
    padding: '14px 16px',
    // A fixed dark surface: --solid is declared for exactly this (dark in every
    // theme, with --on-solid for its ink), and the card is [data-surface="ai"]
    // so its role inks come from that scope rather than from the light theme.
    background: 'var(--solid)',
    border: '1px solid var(--raised)',
    borderRadius: 8,
  },
  fallback: {
    alignItems: 'center',
    justifyContent: 'center',
    minHeight: 200,
    textAlign: 'center' as const,
  },
  fallbackText: { margin: 0, fontSize: 'var(--fs-body)', color: 'var(--text-faint)', lineHeight: 1.6 },

  wmHeader: { display: 'flex', flexDirection: 'column', gap: 4 },
  wmTitleRow: { display: 'flex', justifyContent: 'space-between', alignItems: 'center' },
  wmTitle: { fontSize: 'var(--fs-label)', fontWeight: 800, letterSpacing: 2, color: 'var(--text-muted)' },
  // No animation here: the pulse belongs to `loading` only. A base style that always pulses is the same
  // defect as a label that always says LIVE — motion claiming an event that has not happened.
  liveDot: { color: 'var(--gain)', fontSize: 'var(--fs-micro)', letterSpacing: 1 },
  wmSubtitle: { margin: 0, fontSize: 'var(--fs-label)', color: 'var(--text-faint)' },
  wmExtLink: { fontSize: 'var(--fs-label)', color: 'var(--link)', textDecoration: 'none' },

  groupRow: { display: 'flex', gap: 6 },
  groupBtn: {
    padding: '5px 14px',
    background: 'rgba(255,255,255,0.03)',
    border: '1px solid var(--accent-edge)',
    borderRadius: 6,
    color: 'var(--text-muted)',
    fontSize: 'var(--fs-label)',
    fontFamily: 'monospace',
    cursor: 'pointer',
  },
  groupBtnActive: {
    background: 'color-mix(in srgb, var(--info) 15%, var(--surface))',
    border: '1px solid var(--info)',
    color: 'var(--focus)',
  },

  tabRow: { display: 'flex', flexWrap: 'wrap' as const, gap: 5 },
  tab: {
    display: 'flex',
    alignItems: 'center',
    gap: 5,
    padding: '4px 10px',
    background: 'rgba(255,255,255,0.02)',
    border: '1px solid var(--accent-edge)',
    borderRadius: 5,
    color: 'var(--text-muted)',
    fontSize: 'var(--fs-micro)',
    fontFamily: 'monospace',
    cursor: 'pointer',
    whiteSpace: 'nowrap' as const,
  },
  tabActive: {
    background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))',
    border: '1px solid var(--loss)',
    color: 'var(--loss)',
  },

  iframeWrap: {
    position: 'relative' as const,
    width: '100%',
    paddingBottom: '60%',
    background: 'var(--surface)',
    borderRadius: 6,
    overflow: 'hidden',
    border: '1px solid var(--raised)',
  },
  iframe: {
    position: 'absolute' as const,
    top: 0,
    left: 0,
    width: '100%',
    height: '100%',
    border: 'none',
    borderRadius: 6,
  },

  layerSection: { display: 'flex', flexDirection: 'column', gap: 8 },
  layerHeader: {
    display: 'flex',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  sectionLabel: {
    fontSize: 'var(--fs-micro)',
    color: 'var(--text-faint)',
    letterSpacing: 2,
    fontWeight: 700,
  },
  layerActions: { display: 'flex', gap: 4 },
  layerActionBtn: {
    padding: '2px 8px',
    background: 'rgba(255,255,255,0.03)',
    border: '1px solid var(--accent-edge)',
    borderRadius: 4,
    color: 'var(--text-faint)',
    fontSize: 'var(--fs-micro)',
    fontFamily: 'monospace',
    cursor: 'pointer',
    letterSpacing: 1,
  },
  layerGrid: {
    display: 'flex',
    flexWrap: 'wrap' as const,
    gap: 5,
  },
  layerBtn: {
    display: 'flex',
    alignItems: 'center',
    gap: 4,
    padding: '3px 9px',
    border: '1px solid',
    borderRadius: 4,
    fontSize: 'var(--fs-micro)',
    fontFamily: 'monospace',
    cursor: 'pointer',
    transition: 'all 0.15s ease',
    letterSpacing: 0.3,
  },

  openRow: {
    display: 'flex',
    alignItems: 'center',
    flexWrap: 'wrap' as const,
    gap: 6,
  },
  openBtn: {
    padding: '3px 10px',
    background: 'rgba(255,255,255,0.03)',
    border: '1px solid var(--accent-edge)',
    borderRadius: 4,
    color: 'var(--link)',
    fontSize: 'var(--fs-micro)',
    fontFamily: 'monospace',
    textDecoration: 'none',
    cursor: 'pointer',
  },
};

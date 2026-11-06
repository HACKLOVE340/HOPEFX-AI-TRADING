/**
 * pages/TradingDashboard.tsx
 * Elite trading terminal dashboard.
 *
 * Layout (desktop):
 * ┌─────────────────────────────────────────────────────────────────┐
 * │  LivePriceTicker (full width)                                   │
 * │  AccountBar (full width)                                        │
 * ├──────────────────────────┬──────────────────┬───────────────────┤
 * │  EquityCurveChart (5)    │  LiveSignalFeed  │  RiskDashboard    │
 * │  (row-span-2)            │  (3, row-span-2) │  (2)              │
 * ├──────────────────────────┤                  ├───────────────────┤
 * │  OrderBookDepth (5)      │                  │  SentimentGauge   │
 * │                          │                  │  + Microstructure │
 * ├──────────────────────────┴──────────────────┴───────────────────┤
 * │  MacroCalendar (5)  │  OrchestratorHealth (4)  │  MLModel (3)   │
 * └─────────────────────────────────────────────────────────────────┘
 *
 * Data wiring:
 *   - WebSocket is managed globally in App.tsx — do NOT call useWebSocket here.
 *   - useBootstrapData() → TanStack Query → Zustand (all orchestrator data)
 */

import React, { Suspense } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useStore } from '../store';
import { CrossLinkBar } from '../components/CrossLinkBar';

const TD_CROSS_LINKS = [
  { label: 'Trade',           href: '/trade',           icon: Zap, color: 'var(--link)' },
  { label: 'Portfolio',       href: '/portfolio',       icon: BarChart3, color: 'var(--accent)' },
  { label: 'Performance',     href: '/performance',     icon: TrendingUp, color: 'var(--link)' },
  { label: 'AI Strategy',     href: '/ai-strategy',     icon: Bot, color: 'var(--warn)' },
  { label: 'Journal',         href: '/journal',         icon: NotebookPen, color: 'var(--gain)' },
  { label: 'Risk Calculator', href: '/risk-calculator', icon: Shield,  color: 'var(--accent)' },
  { label: 'Watchlist',       href: '/watchlist',       icon: Eye,  color: 'var(--info)' },
  { label: 'Signals',         href: '/signals',         icon: Radio, color: 'var(--ai-model)' },
];
// useBootstrapData and useWebSocket are intentionally NOT imported here —
// both are managed globally in AppShell (App.tsx) to prevent duplicate
// polling and duplicate WebSocket connections on page navigation.
import { PanelErrorBoundary } from '../components/ui/PanelErrorBoundary';
import { PanelSkeleton, ChartSkeleton } from '../components/ui/Skeleton';

// ── Eagerly loaded (above-the-fold, tiny) ─────────────────────────────────────
import { LivePriceTicker }  from '../components/panels/LivePriceTicker';
import { AccountBar }       from '../components/terminal/AccountBar';
import { BarChart3, Bot, Brain, Eye, Globe, NotebookPen, Radio, RadioTower, Repeat, Shield, TrendingUp, Zap } from 'lucide-react';
// ── Quick-action bar ──────────────────────────────────────────────────────────
const QuickActionBar: React.FC = () => {
  const navigate = useNavigate();
  const positions = useStore((s) => s.positions ?? []);
  const unrealisedPnl = positions.reduce((sum: number, p) => sum + (p.unrealized_pnl ?? 0), 0);
  const pnlColor = unrealisedPnl >= 0 ? 'var(--gain)' : 'var(--loss)';

  const actions = [
    { label: 'Trade', icon: Zap,           path: '/trade',           color: 'var(--link)' },
    { label: 'Portfolio', icon: BarChart3,       path: '/portfolio',       color: 'var(--accent)' },
    { label: 'Analytics', icon: TrendingUp,       path: '/performance',     color: 'var(--link)' },
    { label: 'AI Strategy', icon: Brain,     path: '/ai-strategy',     color: 'var(--warn)' },
    { label: 'Geopolitical', icon: Globe,    path: '/geopolitical',    color: 'var(--warn)' },
    { label: 'Journal', icon: NotebookPen,         path: '/journal',         color: 'var(--gain)' },
    { label: 'Risk Calc', icon: Shield,       path: '/risk-calculator', color: 'var(--accent)' },
    { label: 'Signals', icon: RadioTower,         path: '/signals',         color: 'var(--ai-model)' },
    { label: 'Copy Trading', icon: Repeat,    path: '/copy-trading',    color: 'var(--gain)' },
    { label: 'Watchlist', icon: Eye,       path: '/watchlist',       color: 'var(--info)' },
  ];

  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
      padding: '4px 8px',
      background: 'var(--surface)',   // F-111: was rgba(6,13,24,.8) — a
      // hardcoded dark strip over a light page, 1.48–2.04:1 for the ink on it
      borderBottom: '1px solid var(--raised)',
      overflowX: 'auto', flexShrink: 0,
    }}>
      {/* Breadcrumb */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-4)', flexShrink: 0, marginRight: 'var(--space-4)' }}>
        <Link
          to="/dashboard"
          style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', textDecoration: 'none', fontWeight: 600, letterSpacing: 0.5 }}
          onMouseEnter={(e) => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-muted)'; }}
          onMouseLeave={(e) => { (e.currentTarget as HTMLAnchorElement).style.color = 'var(--text-faint)'; }}
        >
          HOME
        </Link>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>›</span>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', fontWeight: 600, letterSpacing: 0.5 }}>TERMINAL</span>
      </div>

      <div style={{ width: 1, height: 20, background: 'var(--raised)', flexShrink: 0 }} />

      {/* Today P&L */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
        padding: '3px 10px',
        background: `${pnlColor}12`,
        border: `1px solid ${pnlColor}30`,
        borderRadius: 6, flexShrink: 0,
      }}>
        <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-muted)', fontWeight: 700, letterSpacing: 1 }}>OPEN P&L</span>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 800, color: pnlColor, fontFamily: 'monospace' }}>
          {unrealisedPnl >= 0 ? '+' : ''}{Number(unrealisedPnl).toFixed(2)}
        </span>
        {positions.length > 0 && (
          <span style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>{positions.length} pos</span>
        )}
      </div>

      <div style={{ width: 1, height: 20, background: 'var(--raised)', flexShrink: 0 }} />

      {/* Quick nav buttons */}
      {actions.map(({ label, path, color, icon: Icon }) => (
        <button
          key={path}
          onClick={() => navigate(path)}
          style={{
            background: 'transparent',
            border: `1px solid ${color}30`,
            borderRadius: 6,
            color: 'var(--text-dim)',
            fontSize: 'var(--fs-label)',
            fontFamily: 'inherit',
            cursor: 'pointer',
            padding: '4px 10px',
            whiteSpace: 'nowrap',
            flexShrink: 0,
            transition: 'all 0.15s ease',
          }}
          onMouseEnter={(e) => {
            (e.currentTarget as HTMLButtonElement).style.background = `${color}15`;
            (e.currentTarget as HTMLButtonElement).style.color = color;
            (e.currentTarget as HTMLButtonElement).style.borderColor = `${color}80`;
          }}
          onMouseLeave={(e) => {
            (e.currentTarget as HTMLButtonElement).style.background = 'transparent';
            (e.currentTarget as HTMLButtonElement).style.color = 'var(--text-faint)';
            (e.currentTarget as HTMLButtonElement).style.borderColor = `${color}30`;
          }}
        >
          <Icon size="1em" aria-hidden /> {label}
        </button>
      ))}
    </div>
  );
};

// ── Lazily loaded (heavy Recharts panels — split into separate chunks) ─────────
// Import guarded variants from the barrel so every panel has its own
// PanelErrorBoundary + Suspense wrapper — a crash in one panel never
// takes down the rest of the dashboard.
const EquityCurveChart            = React.lazy(() => import('../components/charts/EquityCurveChart').then(m => ({ default: m.EquityCurveChart })));
const RiskDashboardGuarded        = React.lazy(() => import('../components/panels').then(m => ({ default: m.RiskDashboardGuarded })));
const SentimentGaugeGuarded       = React.lazy(() => import('../components/panels').then(m => ({ default: m.SentimentGaugeGuarded })));
const MicrostructurePanelGuarded  = React.lazy(() => import('../components/panels').then(m => ({ default: m.MicrostructurePanelGuarded })));
const MacroCalendarGuarded        = React.lazy(() => import('../components/panels').then(m => ({ default: m.MacroCalendarGuarded })));
const OrderBookDepthGuarded       = React.lazy(() => import('../components/panels').then(m => ({ default: m.OrderBookDepthGuarded })));
const LiveSignalFeedGuarded       = React.lazy(() => import('../components/panels').then(m => ({ default: m.LiveSignalFeedGuarded })));
const OrchestratorHealthGridGuarded = React.lazy(() => import('../components/panels').then(m => ({ default: m.OrchestratorHealthGridGuarded })));
const MLModelPanelGuarded         = React.lazy(() => import('../components/panels').then(m => ({ default: m.MLModelPanelGuarded })));

// ── Dashboard inner ───────────────────────────────────────────────────────────

function DashboardInner() {
  // wsStatus is consumed by LivePriceTicker (StatusDot) via the store directly.
  // No local read needed here — AppShell manages the WebSocket lifecycle.

  return (
    <div
      className="flex flex-col bg-[var(--bg)] overflow-y-auto"
      style={{ fontFamily: "'Inter', system-ui, sans-serif", flex: 1, minHeight: 0 }}
    >
      {/* ── Top: price ticker + account bar + quick actions ─────────────── */}
      <PanelErrorBoundary title="Price Ticker">
        <LivePriceTicker />
      </PanelErrorBoundary>
      <PanelErrorBoundary title="Account Bar">
        <AccountBar />
      </PanelErrorBoundary>
      <QuickActionBar />

      {/* ── Main grid — desktop: 12-col fixed; mobile: scrollable stack ── */}

      {/* Desktop (lg+): 12-col grid. Rows are bounded (300–380px) so one tall
          panel (e.g. Risk's feed-source list) scrolls internally instead of
          ballooning the whole row. Each cell is `grid` so its Panel stretches
          to fill the cell — no empty gaps. The page scrolls if it overflows. */}
      {/* `min-w-0` alongside `min-h-0`: a grid item defaults to
          `min-width: auto`, so it refuses to shrink below its content's
          intrinsic width and OVERFLOWS the track instead. At col-span-2
          (~230px on a 1440px viewport) that clipped the Risk panel's own
          two-column grid mid-number — equity rendered as "$100,000.(" — which
          is unreadable on the one figure a trader most needs to trust.
          The vertical equivalent was already handled above; this is the same
          fix on the other axis. See audit F166. */}
      <div className="hidden lg:grid grid-cols-12 auto-rows-[minmax(300px,380px)] gap-2 p-2">
        <div className="grid col-span-5 row-span-2 min-h-0 min-w-0">
          <Suspense fallback={<ChartSkeleton />}><EquityCurveChart /></Suspense>
        </div>
        <div className="grid col-span-3 row-span-2 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={6} />}><LiveSignalFeedGuarded /></Suspense>
        </div>
        <div className="grid col-span-2 row-span-1 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={4} />}><RiskDashboardGuarded /></Suspense>
        </div>
        <div className="grid col-span-2 row-span-1 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={8} />}><OrderBookDepthGuarded /></Suspense>
        </div>
        <div className="grid col-span-2 row-span-1 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={3} />}><SentimentGaugeGuarded /></Suspense>
        </div>
        <div className="grid col-span-2 row-span-1 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={5} />}><MicrostructurePanelGuarded /></Suspense>
        </div>
      </div>

      {/* Mobile/tablet (< lg): vertically scrollable single-column stack */}
      <div className="lg:hidden flex-1 overflow-y-auto overflow-x-hidden p-2 flex flex-col gap-2">
        <div className="min-h-[260px]">
          <Suspense fallback={<ChartSkeleton />}><EquityCurveChart /></Suspense>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <Suspense fallback={<PanelSkeleton rows={3} />}><RiskDashboardGuarded /></Suspense>
          <Suspense fallback={<PanelSkeleton rows={3} />}><SentimentGaugeGuarded /></Suspense>
        </div>
        <Suspense fallback={<PanelSkeleton rows={6} />}><LiveSignalFeedGuarded /></Suspense>
        <div className="grid grid-cols-2 gap-2">
          <Suspense fallback={<PanelSkeleton rows={4} />}><OrderBookDepthGuarded /></Suspense>
          <Suspense fallback={<PanelSkeleton rows={4} />}><MicrostructurePanelGuarded /></Suspense>
        </div>
      </div>

      {/* ── Bottom row: macro calendar · orchestrator health · ML model ─── */}
      {/* Desktop */}
      <div className="hidden lg:grid h-[260px] grid-cols-12 gap-2 px-2 pb-2">
        <div className="grid col-span-5 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={3} />}><MacroCalendarGuarded /></Suspense>
        </div>
        <div className="grid col-span-4 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={4} />}><OrchestratorHealthGridGuarded /></Suspense>
        </div>
        <div className="grid col-span-3 min-h-0 min-w-0">
          <Suspense fallback={<PanelSkeleton rows={4} />}><MLModelPanelGuarded /></Suspense>
        </div>
      </div>
      {/* Mobile: stack bottom panels */}
      <div className="lg:hidden flex flex-col gap-2 px-2 pb-2">
        <Suspense fallback={<PanelSkeleton rows={3} />}><MacroCalendarGuarded /></Suspense>
        <div className="grid grid-cols-2 gap-2">
          <Suspense fallback={<PanelSkeleton rows={3} />}><OrchestratorHealthGridGuarded /></Suspense>
          <Suspense fallback={<PanelSkeleton rows={3} />}><MLModelPanelGuarded /></Suspense>
        </div>
      </div>

      {/* Cross-links footer strip */}
      <CrossLinkBar
        links={TD_CROSS_LINKS}
        title="Quick Nav"
        style={{ padding: '8px 8px 10px', margin: 0, borderTop: '1px solid var(--raised)', background: 'var(--surface)', flexShrink: 0 }}
      />
    </div>
  );
}

// ── Exported page ─────────────────────────────────────────────────────────────
// QueryClientProvider is provided by App.tsx root — no wrapper needed here.

export default function TradingDashboard() {
  return <DashboardInner />;
}

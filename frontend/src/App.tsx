/**
 * App.tsx
 * Root router and app shell.
 *
 * Access model:
 *  - Public pages (/, /login, /register, /onboarding) — no auth required
 *  - Authenticated pages — require login (AuthGuard)
 *  - Subscription-gated pages — require minimum plan (SubscriptionGate)
 *  - Admin-only pages — require admin/superadmin role (AdminGuard)
 *
 * Admins have free access to every feature regardless of plan.
 * Traders see features based on their active subscription tier.
 */

import React, { useState, useEffect, useCallback, Component, Suspense } from 'react';
import {
  BrowserRouter,
  Routes,
  Route,
} from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

import AuthGuard from './components/AuthGuard';
import AppBackground from './components/AppBackground';
import AdminGuard from './components/AdminGuard';
import SuperAdminGuard from './components/SuperAdminGuard';
import SubscriptionGate from './components/SubscriptionGate';
import TrialBanner from './components/TrialBanner';
import Sidebar from './components/sidebar/Sidebar';
import AISupportWidget from './components/ai/AISupportWidget';
import { PresenceAnywhereMount } from './hub/PresenceAnywhereMount';
import { ThemeToggle } from './components/ThemeToggle';
import { ToastProvider } from './components/Toast';
import { ConfirmDialogProvider } from './components/ConfirmDialog';
import { KillSwitchHotkey } from './components/KillSwitchHotkey';
import { CommandPalette } from './components/CommandPalette';
import RouteMetadata from './components/RouteMetadata';
import CanonicalRedirect from './components/CanonicalRedirect';
import { useStore, selectIsAuth, useHasHydrated } from './store';
import { useWebSocket } from './hooks/useWebSocket';
import { usePlan } from './hooks/usePlan';
import { useBootstrapData } from './hooks/useOrchestratorData';
import { getCsrfToken } from './hooks/useApi';
import { isChunkLoadError, tryChunkReload } from './lib/chunkReload';

// ── Public / auth pages ───────────────────────────────────────────────────────
import { PageSurface } from './components/system/PageSurface';
import { AlertTriangle } from 'lucide-react';

const LandingPage             = React.lazy(() => import('./pages/LandingPage'));
const Login                   = React.lazy(() => import('./pages/Login'));
const Register                = React.lazy(() => import('./pages/Register'));
const ForgotPassword          = React.lazy(() => import('./pages/ForgotPassword'));  // pragma: allowlist secret — page import, not a credential
const ResetPassword           = React.lazy(() => import('./pages/ResetPassword'));  // pragma: allowlist secret — page import, not a credential
const PrivacyPolicy           = React.lazy(() => import('./pages/PrivacyPolicy'));
const Onboarding              = React.lazy(() => import('./pages/Onboarding'));
const NotFound                = React.lazy(() => import('./pages/NotFound'));
const TermsAndRiskDisclosure  = React.lazy(() => import('./pages/TermsAndRiskDisclosure'));
const DocsPage                = React.lazy(() => import('./pages/DocsPage'));

// ── Core ──────────────────────────────────────────────────────────────────────
const Dashboard        = React.lazy(() => import('./pages/Dashboard'));
const TradingTerminal  = React.lazy(() => import('./pages/Trading'));
const Trade            = React.lazy(() => import('./pages/Trade'));
const Portfolio        = React.lazy(() => import('./pages/Portfolio'));
const PositionDetail   = React.lazy(() => import('./pages/PositionDetail'));
const OrderDetail      = React.lazy(() => import('./pages/OrderDetail'));
const TradeDetail      = React.lazy(() => import('./pages/TradeDetail'));
const AlertDetail      = React.lazy(() => import('./pages/AlertDetail'));
// The superadmin alerting pilot (WP-12), approved 2026-10-13. Both are record
// pages: durable, linkable, and guarded to the surfaces that may read them.
const AlertIncident       = React.lazy(() => import('./pages/AlertIncident'));
const AlertRuleIncidents  = React.lazy(() => import('./pages/AlertRuleIncidents'));
const Hub              = React.lazy(() => import('./pages/Hub'));
const WatchlistPage    = React.lazy(() => import('./pages/Watchlist'));
const EconomicCalendar = React.lazy(() => import('./pages/EconomicCalendar'));
const PriceAlerts      = React.lazy(() => import('./pages/PriceAlerts'));
const StatusPage       = React.lazy(() => import('./pages/StatusPage'));

// ── Trading ───────────────────────────────────────────────────────────────────
const ChartDashboard   = React.lazy(() =>
  import('./features/chart-bot').then(m => ({ default: m.ChartDashboard })));
const AIChartDashboard = React.lazy(() => import('./pages/AIChartDashboard'));
const NuclearDashboard      = React.lazy(() => import('./pages/NuclearDashboardPage'));
const GeopoliticalRiskPage  = React.lazy(() => import('./pages/GeopoliticalRiskPage'));
const TradeJournal     = React.lazy(() => import('./pages/TradeJournal'));
const PropFirmTracker  = React.lazy(() => import('./pages/PropFirmTracker'));
const CopyTrading      = React.lazy(() => import('./pages/CopyTrading'));
const RiskCalculator   = React.lazy(() => import('./pages/RiskCalculator'));

// ── Analytics ─────────────────────────────────────────────────────────────────
const Performance          = React.lazy(() => import('./pages/Performance'));
const PnLDashboard         = React.lazy(() => import('./pages/PnLDashboard'));
const AIStrategyGenerator  = React.lazy(() => import('./pages/AIStrategyGenerator'));
const CorrelationDashboard = React.lazy(() => import('./pages/CorrelationDashboard'));
const CustomIndicators     = React.lazy(() => import('./pages/CustomIndicators'));
const Backtest             = React.lazy(() => import('./pages/Backtest'));
const WalkForward          = React.lazy(() => import('./pages/WalkForward'));
const ABTesting            = React.lazy(() => import('./pages/ABTesting'));
const TCADashboard         = React.lazy(() => import('./pages/TCADashboard'));
const PatternDetector      = React.lazy(() => import('./pages/PatternDetector'));
const BotOperations         = React.lazy(() => import('./pages/BotOperations'));
const AIIntelligence       = React.lazy(() => import('./pages/AIIntelligence'));
// One console, one route per workspace: the lazy module renders whichever
// workspace its route names. Declared as literal routes below so the live page
// sweep enumerates every one of them.
const IntelligenceWorkspace = React.lazy(() => import('./pages/intelligence/workspaceRoutes'));
const AICore               = React.lazy(() => import('./pages/AICore'));
const SupportConsole       = React.lazy(() => import('./pages/SupportConsole'));
const Support              = React.lazy(() => import('./pages/Support'));

// ── Community ─────────────────────────────────────────────────────────────────
const Leaderboard  = React.lazy(() => import('./pages/Leaderboard'));
const SocialFeed   = React.lazy(() => import('./pages/SocialFeed'));
const Marketplace  = React.lazy(() => import('./pages/Marketplace'));
const Affiliate    = React.lazy(() => import('./pages/Affiliate'));

// ── Enterprise features ───────────────────────────────────────────────────────
const ResearchPage = React.lazy(() => import('./pages/ResearchPage'));
const TeamsPage    = React.lazy(() => import('./pages/TeamsPage'));
const ReplayPage   = React.lazy(() => import('./pages/ReplayPage'));

// ── Account ───────────────────────────────────────────────────────────────────
const Profile             = React.lazy(() => import('./pages/Profile'));
const Wallet              = React.lazy(() => import('./pages/Wallet'));
const SubAccounts         = React.lazy(() => import('./pages/SubAccounts'));
const EliteDashboard      = React.lazy(() => import('./pages/EliteDashboard'));
const CryptoCheckout      = React.lazy(() => import('./pages/CryptoCheckout'));
const PricingPage         = React.lazy(() => import('./pages/PricingPage'));
const Settings            = React.lazy(() => import('./pages/Settings'));
const TwoFactorSetup      = React.lazy(() => import('./pages/TwoFactorSetup'));
const NotificationsPage   = React.lazy(() => import('./pages/NotificationsPage'));
const KYCPage             = React.lazy(() => import('./pages/KYCPage'));
const ChatPage            = React.lazy(() => import('./pages/ChatPage'));
const AIAssistant         = React.lazy(() => import('./pages/AIAssistant'));
const MobilePage          = React.lazy(() => import('./pages/MobilePage'));
const Academy             = React.lazy(() => import('./pages/Academy'));

// ── Admin-only (legacy /admin route redirects to /audit — the admin landing) ──
const AdminPanel        = React.lazy(() => import('./pages/AdminPanel'));
const AuditLog          = React.lazy(() => import('./pages/AuditLog'));
const AuditProgress     = React.lazy(() => import('./pages/AuditProgress'));
const Geospatial        = React.lazy(() => import('./pages/Geospatial'));
const AIOperations      = React.lazy(() => import('./pages/AIOperations'));
const StepUpAuthorization = React.lazy(() => import('./pages/StepUpAuthorization'));
const SecurityDashboard = React.lazy(() => import('./pages/SecurityDashboard'));
const AutoHealDashboard = React.lazy(() => import('./pages/AutoHealDashboard'));
const Observability = React.lazy(() => import('./pages/Observability'));
const Transparency = React.lazy(() => import('./pages/Transparency'));
const NewsSentiment = React.lazy(() => import('./pages/NewsSentiment'));
const Orders = React.lazy(() => import('./pages/Orders'));
const MLDashboard = React.lazy(() => import('./pages/MLDashboard'));
const StrategyBuilder = React.lazy(() => import('./pages/StrategyBuilder'));
const WhitelabelAdmin   = React.lazy(() => import('./pages/WhitelabelAdmin'));

// ── Superadmin-only ───────────────────────────────────────────────────────────
const SuperAdminDashboard  = React.lazy(() => import('./pages/SuperAdminDashboard'));
const SystemReliability    = React.lazy(() => import('./pages/SystemReliability'));

// ── React Query ───────────────────────────────────────────────────────────────
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime:            30_000,
      // Don't retry on 401/403/404/503 — these are definitive responses.
      // Only retry on network errors (no response) or 5xx server errors
      // that aren't 503 (server starting up).
      retry: (failureCount, error) => {
        const status = (error as { response?: { status?: number } })?.response?.status;
        if (status === 401 || status === 403 || status === 404) return false;
        if (status === 503) return failureCount < 3; // server starting — retry up to 3×
        return failureCount < 2;
      },
      retryDelay:           (attempt) => Math.min(1_000 * 2 ** attempt, 10_000),
      refetchOnWindowFocus: false,
    },
  },
});

// ── Loading fallback ──────────────────────────────────────────────────────────
const PageFallback: React.FC = () => (
  <div style={{
    display: 'flex', alignItems: 'center', justifyContent: 'center',
    height: '100vh', background: 'var(--bg, var(--surface))',
  }}>
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12 }}>
      <div style={{
        width: 32, height: 32, border: '3px solid var(--border-strong)',
        borderTopColor: 'var(--link)', borderRadius: '50%',
        animation: 'spin 0.8s linear infinite',
      }} />
      <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>Loading…</span>
    </div>
  </div>
);

// ── Global unhandled error handlers ──────────────────────────────────────────
// Installed once at module load — catches errors that escape React's tree.
if (typeof window !== 'undefined') {
  window.addEventListener('unhandledrejection', (event) => {
    // Suppress noisy network errors (offline, CORS, 401 auto-logout)
    const reason = event.reason;
    const isNetworkError =
      reason instanceof TypeError ||
      (reason as { response?: unknown })?.response !== undefined;
    if (!isNetworkError) {
      console.error('[App] Unhandled promise rejection:', reason);
    }
  });

  window.addEventListener('error', (event) => {
    // Ignore ResizeObserver loop errors (benign browser quirk)
    if (event.message?.includes('ResizeObserver loop')) return;
    console.error('[App] Uncaught error:', event.error ?? event.message);
  });
}

// ── Error boundary ────────────────────────────────────────────────────────────
const _IS_DEV = import.meta.env.DEV;

interface EBState { hasError: boolean; message: string; stack?: string; isChunk?: boolean }
class ErrorBoundary extends Component<{ children: React.ReactNode }, EBState> {
  state: EBState = { hasError: false, message: '', stack: undefined, isChunk: false };

  static getDerivedStateFromError(err: Error): EBState {
    const isChunk = isChunkLoadError(err);
    return {
      hasError: true,
      isChunk,
      message: isChunk
        ? 'The app was updated to a new version. Reloading to get the latest — if this persists, click Retry.'
        : err.message,
      stack: err.stack,
    };
  }

  componentDidCatch(err: Error, info: React.ErrorInfo) {
    if (isChunkLoadError(err)) {
      // Stale-build dynamic-import failure: try a one-time hard reload to fetch
      // the new chunks. If we just reloaded, fall through to the error screen.
      console.warn('[ErrorBoundary] Chunk load error — attempting reload:', err.message);
      if (tryChunkReload()) return;
    }
    console.error('[ErrorBoundary] Uncaught render error:', err, info.componentStack);
    // Forward to Sentry / monitoring if available
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const Sentry = (window as any).Sentry;
    if (Sentry?.captureException) {
      Sentry.captureException(err, { extra: { componentStack: info.componentStack } });
    }
  }

  handleReset = () => {
    this.setState({ hasError: false, message: '', stack: undefined });
    window.location.reload();
  };

  render() {
    if (!this.state.hasError) return this.props.children;

    return (
      <div style={{
        minHeight: '100vh', display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
        background: 'var(--bg)', color: 'var(--text)', padding: 40, textAlign: 'center',
        fontFamily: "'Inter', system-ui, sans-serif",
      }}>
        {/* Logo */}
        <div style={{ fontSize: 'var(--fs-hero)', fontWeight: 800, letterSpacing: '-0.5px', marginBottom: 8 }}>
          HOPE<span style={{ color: 'var(--link)' }}>FX</span>
        </div>

        <div style={{
          width: 48, height: 48, borderRadius: '50%',
          background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))', border: '1px solid rgb(var(--loss-rgb) / 0.27)',
          display: 'flex', alignItems: 'center', justifyContent: 'center',
          marginBottom: 16,
        }}>
          <AlertTriangle size={22} aria-hidden />
        </div>

        <h2 style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 8 }}>
          {this.state.isChunk ? 'Updating to the latest version' : 'Something went wrong'}
        </h2>
        <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', marginBottom: 24, maxWidth: 420, lineHeight: 1.6 }}>
          {this.state.message || 'An unexpected error occurred. The page will reload when you click Retry.'}
        </p>

        {/* Stack trace — dev only */}
        {_IS_DEV && this.state.stack && (
          <pre style={{
            background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 8,
            color: 'var(--text-dim)', fontSize: 'var(--fs-label)', lineHeight: 1.5, maxWidth: 640,
            maxHeight: 200, overflow: 'auto', padding: '12px 16px',
            textAlign: 'left', marginBottom: 24, whiteSpace: 'pre-wrap',
          }}>
            {this.state.stack}
          </pre>
        )}

        <button
          onClick={this.handleReset}
          style={{
            background: 'var(--link)', border: 'none', borderRadius: 8,
            color: 'var(--accent-ink)', cursor: 'pointer', fontSize: 'var(--fs-body)', fontWeight: 600,
            padding: '10px 24px', transition: 'background 0.2s',
          }}
          onMouseOver={(e) => { (e.target as HTMLButtonElement).style.background = 'var(--accent)'; }}
          onMouseOut={(e) => { (e.target as HTMLButtonElement).style.background = 'var(--link)'; }}
        >
          Retry
        </button>
      </div>
    );
  }
}

// ── No-live-feed banner ───────────────────────────────────────────────────────
const NoLiveFeedBanner: React.FC = () => {
  const status       = useStore((s) => s.wsStatus);
  const noLiveFeed   = useStore((s) => s.noLiveFeed);
  // Client-observed staleness: the socket can stay OPEN while the server sends
  // nothing, in which case `status` remains 'connected' and `noLiveFeed` stays
  // false because the server never volunteered it. See S9-01 / S10-05.
  const feedStale    = useStore((s) => s.feedStale);
  const lastDataAt   = useStore((s) => s.lastDataAt);
  const noLiveFeedMsg = useStore((s) => s.noLiveFeedMsg);
  const isAuth       = useStore(selectIsAuth);
  const [dismissed, setDismissed]   = React.useState(false);
  const [attempted, setAttempted]   = React.useState(false);

  React.useEffect(() => {
    if (status === 'connecting' || status === 'connected') setAttempted(true);
  }, [status]);

  React.useEffect(() => {
    // Re-show banner on reconnect if server still reports no live feed.
    if (status === 'connected' && !noLiveFeed) setDismissed(false);
  }, [status, noLiveFeed]);

  // Show when: authenticated, attempted, and either WS is down OR server sent no_live_feed
  const showWsDown    = isAuth && attempted && status !== 'connected' && !dismissed;
  const showNoFeed    = isAuth && status === 'connected' && noLiveFeed && !dismissed;
  // Stale feed is NOT dismissible: unlike the others it means the prices on
  // screen are of unknown age, which is exactly the state a trader must not be
  // able to hide.
  const showStale     = isAuth && status === 'connected' && feedStale;
  if (!showWsDown && !showNoFeed && !showStale) return null;

  // Determine severity: connecting = amber, no_live_feed = amber, error/disconnected = amber
  // All states use amber — this is informational, not a critical error.
  const isConnecting = status === 'connecting';

  const staleSeconds = lastDataAt ? Math.round((Date.now() - lastDataAt) / 1000) : null;

  const label =
    showStale
      ? `Feed stalled — no update for ${staleSeconds ?? '?'}s. Prices shown are NOT live.`
      : showNoFeed
      ? (noLiveFeedMsg ?? 'No live broker feed — connect a broker in Settings to receive real-time prices.')
      : isConnecting
        ? 'Connecting to live feed…'
        : 'No live broker feed — prices updating via REST (30 s). Connect a broker in Settings.';

  // Always amber — this is an informational notice, not an error state.
  const bg     = 'color-mix(in srgb, var(--warn) 12%, var(--surface))';
  const border = 'color-mix(in srgb, var(--warn) 45%, transparent)';
  const color  = 'var(--warn)';

  return (
    <div
      role="status"
      aria-live="polite"
      style={{
        background: bg, borderBottom: `1px solid ${border}`,
        color, fontSize: 'var(--fs-body)', fontWeight: 600,
        display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8,
        padding: '6px 16px', flexShrink: 0,
      }}
    >
      <span style={{ width: 6, height: 6, borderRadius: '50%', background: color, flexShrink: 0 }} />
      {label}
      <button
        onClick={() => setDismissed(true)}
        aria-label="Dismiss"
        style={{
          marginLeft: 'auto', background: 'transparent', border: 'none',
          color, cursor: 'pointer', fontSize: 'var(--fs-body)', lineHeight: 1, padding: '0 4px',
        }}
      >
        ×
      </button>
    </div>
  );
};

// ── Helpers ───────────────────────────────────────────────────────────────────
// Every route passes through PageSurface, which stamps data-density and
// data-surface from the path. That is why a redesign of 72 pages did not need
// 72 edits: density and palette are scoped token overrides declared once in
// index.css, and this is the single place that chooses between them.
const wrap = (el: React.ReactNode) => (
  <ErrorBoundary>
    <PageSurface>{el}</PageSurface>
  </ErrorBoundary>
);

const gated = (featureKey: string, el: React.ReactNode) => (
  <AuthGuard>
    <SubscriptionGate featureKey={featureKey}>
      {el}
    </SubscriptionGate>
  </AuthGuard>
);

const adminOnly = (el: React.ReactNode) => (
  <AuthGuard>
    <AdminGuard>
      {el}
    </AdminGuard>
  </AuthGuard>
);

const superAdminOnly = (el: React.ReactNode) => (
  <AuthGuard>
    <SuperAdminGuard>
      {el}
    </SuperAdminGuard>
  </AuthGuard>
);

// ── useMediaQuery hook ────────────────────────────────────────────────────────
function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() =>
    typeof window !== 'undefined' ? window.matchMedia(query).matches : false
  );
  useEffect(() => {
    const mql = window.matchMedia(query);
    const handler = (e: MediaQueryListEvent) => setMatches(e.matches);
    mql.addEventListener('change', handler);
    setMatches(mql.matches);
    return () => mql.removeEventListener('change', handler);
  }, [query]);
  return matches;
}

// ── Mobile top bar ────────────────────────────────────────────────────────────
interface MobileTopBarProps {
  onMenuOpen: () => void;
}
const MobileTopBar: React.FC<MobileTopBarProps> = ({ onMenuOpen }) => (
  <div className="mobile-topbar">
    <button
      onClick={onMenuOpen}
      aria-label="Open navigation menu"
      style={{
        background: 'transparent', border: 'none', color: 'var(--text-dim)',
        cursor: 'pointer', padding: '8px', borderRadius: 6,
        display: 'flex', alignItems: 'center', justifyContent: 'center',
        minWidth: 44, minHeight: 44,
      }}
    >
      {/* Hamburger icon */}
      <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
        <rect x="2" y="4"  width="16" height="2" rx="1" fill="currentColor" />
        <rect x="2" y="9"  width="16" height="2" rx="1" fill="currentColor" />
        <rect x="2" y="14" width="16" height="2" rx="1" fill="currentColor" />
      </svg>
    </button>
    <span style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: 'var(--text-strong)', letterSpacing: -0.5 }}>
      HOPE<span style={{ color: 'var(--link)' }}>FX</span>
    </span>
    {/* Right side spacer to keep title centred */}
    <div style={{ width: 44 }} />
  </div>
);

// ── App shell ─────────────────────────────────────────────────────────────────
const AppShell: React.FC = () => {
  const isMobile = useMediaQuery('(max-width: 767px)');
  // On desktop: sidebar can be collapsed (icon-only). On mobile: sidebar is a drawer.
  const [collapsed,    setCollapsed]    = useState(false);
  const [drawerOpen,   setDrawerOpen]   = useState(false);
  const isAuth   = useStore(selectIsAuth);
  const hydrated = useHasHydrated();

  // Lock body scroll when mobile drawer is open
  useEffect(() => {
    if (isMobile && drawerOpen) {
      document.body.style.overflow = 'hidden';
    } else {
      document.body.style.overflow = '';
    }
    return () => { document.body.style.overflow = ''; };
  }, [isMobile, drawerOpen]);

  // Close drawer on route change (navigation)
  const closeDrawer = useCallback(() => setDrawerOpen(false), []);

  // Mark body so index.html CSS can lock the viewport height
  useEffect(() => {
    document.body.classList.add('app-shell-active');
    return () => document.body.classList.remove('app-shell-active');
  }, []);

  // Prefetch CSRF token on mount so it's ready before any POST/PUT/DELETE fires.
  React.useEffect(() => {
    getCsrfToken().catch(() => {/* non-fatal — middleware will retry */});
  }, []);

  useWebSocket(isAuth && hydrated);
  usePlan();
  // Bootstrap all global data (orchestrator health, positions, signals, ML health,
  // calendar, feeds, etc.) for every authenticated session — not just TradingDashboard.
  useBootstrapData();

  // Hold the entire shell until localStorage rehydration is complete.
  if (!hydrated) return <PageFallback />;

  return (
    <>
      {/* App-wide animated backdrop (subtle variant), behind the shell */}
      <AppBackground variant="app" />
      <div
        className="app-shell"
        style={{ fontFamily: 'Inter, system-ui, -apple-system, sans-serif' }}
      >
      {/* Banners push content down instead of overlapping */}
      <TrialBanner />
      <NoLiveFeedBanner />

      {/* Mobile top bar — only visible on small screens */}
      {isMobile && <MobileTopBar onMenuOpen={() => setDrawerOpen(true)} />}

      <div className="app-shell-body">
        {/* ── Desktop sidebar (always in flow) ── */}
        {!isMobile && (
          <Sidebar collapsed={collapsed} onToggle={() => setCollapsed(c => !c)} />
        )}

        {/* ── Mobile drawer overlay ── */}
        {isMobile && drawerOpen && (
          <>
            {/* Backdrop */}
            <div
              className="sidebar-backdrop"
              onClick={closeDrawer}
              aria-hidden="true"
            />
            {/* Drawer — full sidebar in expanded mode, slides in from left */}
            <div
              className="sidebar-slide-in"
              style={{
                position: 'fixed', top: 0, left: 0, bottom: 0,
                width: 'min(280px, 85vw)',
                zIndex: 35,
                overflowY: 'auto',
                overflowX: 'hidden',
              }}
            >
              <Sidebar
                collapsed={false}
                onToggle={closeDrawer}
                onNavigate={closeDrawer}
              />
            </div>
          </>
        )}

      <main className="app-shell-main" style={{ background: 'transparent' }}>
        {/* PageScroller: scrollable wrapper for all non-terminal pages.
            Terminal pages (TradingDashboard, ChartDashboard) manage their own
            overflow internally and use flex:1 to fill this container. */}
        <div className="app-shell-scroller">
        <Suspense fallback={<PageFallback />}>
          <Routes>
            {/* Core */}
            {/* F209: the two dashboards were named backwards. `Dashboard`
                (positions, P&L, risk, signals, 7 charts, 1 table) is the
                trader's view and now owns the canonical /dashboard URL that
                the sidebar, bookmarks and external links point at.
                `TradingDashboard` is the engine-operator grid — microstructure,
                order book, orchestrator health, ML internals — and moves to
                /observability, which is named for exactly that and was
                rendering 395 characters. /home redirects so nothing breaks. */}
            <Route path="/dashboard"    element={wrap(gated('dashboard',    <Dashboard />))} />
            <Route path="/home"         element={<CanonicalRedirect to="/dashboard" />} />
            <Route path="/trade"        element={wrap(gated('trade',        <Trade />))} />
            <Route path="/portfolio"    element={wrap(gated('portfolio',    <Portfolio />))} />
            <Route path="/orders"       element={wrap(gated('trade',        <Orders />))} />
            {/* The blotter's rows had no destination: an order could be cancelled
                and amended through /orders/{order_id} but not read. Gated as trade,
                exactly like the list it comes from. */}
            <Route path="/orders/:id"  element={wrap(gated('trade',        <OrderDetail />))} />
            {/* The first drill-down in the app. 87 routes and, until this one,
                exactly one took a parameter — which is why a large product read
                as a shallow one. Gated as portfolio: a position detail is
                portfolio content. */}
            <Route path="/positions/:id" element={wrap(gated('portfolio',    <PositionDetail />))} />

            {/* Hubs. One component, five routes: the page behind a sidebar
                entry, listing what used to be fifty more sidebar entries.
                Content comes from navConfig, so a page cannot exist in the
                app while being invisible in it. */}
            <Route path="/ai"          element={wrap(<AuthGuard><Hub /></AuthGuard>)} />
            <Route path="/analytics"   element={wrap(<AuthGuard><Hub /></AuthGuard>)} />
            <Route path="/community"   element={wrap(<AuthGuard><Hub /></AuthGuard>)} />
            <Route path="/account"     element={wrap(<AuthGuard><Hub /></AuthGuard>)} />
            <Route path="/operations"  element={wrap(adminOnly(<Hub />))} />
            <Route path="/watchlist"    element={wrap(gated('watchlist',    <WatchlistPage />))} />
            <Route path="/calendar"     element={wrap(gated('calendar',     <EconomicCalendar />))} />
            <Route path="/alerts"       element={wrap(gated('alerts',       <PriceAlerts />))} />
            {/* Reads /api/alerts/{id} — the ownership-checked family the list uses,
                not the unscoped /api/signals/alerts store (see F-48). */}
            <Route path="/alerts/:id"   element={wrap(gated('alerts',       <AlertDetail />))} />
            {/* Superadmin alerting: one fired incident, and every incident from a
                rule. Guarded like the surface they belong to, not like /alerts
                (which is a trader's price alerts — a different record entirely). */}
            <Route path="/alerting/fired/:eventId"            element={wrap(superAdminOnly(<AlertIncident />))} />
            <Route path="/alerting/rules/:ruleId/incidents"   element={wrap(superAdminOnly(<AlertRuleIncidents />))} />
            {/* /system-status is the canonical route; /status kept as backward-compat alias */}
            <Route path="/system-status" element={wrap(<StatusPage />)} />
            <Route path="/status"        element={<CanonicalRedirect to="/system-status" />} />

            {/* Trading */}
            {/* /ai-chart = AI Chart Bot (canonical); /ai-charts kept as alias */}
            <Route path="/ai-chart"           element={wrap(gated('ai-chart',     <ChartDashboard />))} />
            <Route path="/ai-charts"          element={<CanonicalRedirect to="/ai-chart" />} />
            {/* /ai-chart-dashboard = AI Chart Dashboard (full AI analysis view) */}
            <Route path="/ai-chart-dashboard" element={wrap(gated('ai-chart',     <AIChartDashboard />))} />
            {/* /terminal = classic trading terminal */}
            <Route path="/terminal"           element={wrap(gated('terminal',     <TradingTerminal />))} />
            {/* `/trading` names the trading surface, so it serves it here rather than
                redirecting: a redirect rewrites the URL the reader arrived at and drops the
                back-button entry. Same element as `/trade` — the paper-trading terminal — so
                there is one implementation and no second ticket. F-39 stands: a trading
                request is answered with the trading surface, never with a chart. */}
            <Route path="/trading"            element={wrap(gated('trade',        <Trade />))} />            <Route path="/bot"          element={wrap(gated('trade',        <BotOperations />))} />
            <Route path="/nuclear"      element={wrap(gated('nuclear',      <NuclearDashboard />))} />
            <Route path="/geopolitical" element={wrap(gated('geopolitical', <GeopoliticalRiskPage />))} />

            {/* Tools */}
            <Route path="/journal"           element={wrap(gated('journal',         <TradeJournal />))} />
            {/* A journal row can carry a symbol, a side and a P&L — and not the two
                prices the P&L came from, nor the note written about it. Gated as
                journal: it is the journal's own record. */}
            <Route path="/journal/:id"       element={wrap(gated('journal',         <TradeDetail />))} />
            <Route path="/prop-firm"         element={wrap(gated('prop-firm',       <PropFirmTracker />))} />
            <Route path="/copy-trading"      element={wrap(gated('copy-trading',    <CopyTrading />))} />
            {/* /risk-calculator = canonical; /risk-calc kept as alias */}
            <Route path="/risk-calculator"   element={wrap(gated('risk-calculator', <RiskCalculator />))} />
            <Route path="/risk-calc"         element={<CanonicalRedirect to="/risk-calculator" />} />

            {/* Analytics — the AI Command Center is ONE console with one route
                per workspace (owner directive C: stop cramming megapages).
                Every workspace route renders inside the console chrome, so the
                instrument, filters, saved views and source strip persist as you
                move between them, and every one of them is a real deep link. */}
            <Route path="/intelligence" element={wrap(gated('ai-strategy',  <AIIntelligence />))}>
              {/* The console root renders the Overview workspace — the route
                  the operator lands on is the first workspace, not an empty frame. */}
              <Route index element={<IntelligenceWorkspace workspace="Overview" />} />
              <Route path="/intelligence/ask"            element={<IntelligenceWorkspace workspace="Ask AI" />} />
              <Route path="/intelligence/signals"        element={<IntelligenceWorkspace workspace="Signals" />} />
              <Route path="/intelligence/model-health"   element={<IntelligenceWorkspace workspace="Model Health" />} />
              <Route path="/intelligence/agents"         element={<IntelligenceWorkspace workspace="Agents & Teams" />} />
              <Route path="/intelligence/strategy-lab"   element={<IntelligenceWorkspace workspace="Strategy Lab" />} />
              <Route path="/intelligence/markets"        element={<IntelligenceWorkspace workspace="Futures & Markets" />} />
              <Route path="/intelligence/replay"         element={<IntelligenceWorkspace workspace="Replay & Backtest" />} />
              <Route path="/intelligence/visualizations" element={<IntelligenceWorkspace workspace="Visualizations" />} />
              <Route path="/intelligence/hologram"       element={<IntelligenceWorkspace workspace="AI Hologram" />} />
              <Route path="/intelligence/vision"         element={<IntelligenceWorkspace workspace="Vision Scanner" />} />
              <Route path="/intelligence/risk"           element={<IntelligenceWorkspace workspace="Risk & Governance" />} />
              <Route path="/intelligence/approvals"      element={<IntelligenceWorkspace workspace="Approvals" />} />
              <Route path="/intelligence/operations"     element={<IntelligenceWorkspace workspace="Operations" />} />
              <Route path="/intelligence/capabilities"   element={<IntelligenceWorkspace workspace="Capabilities" />} />
              <Route path="/intelligence/tools"          element={<IntelligenceWorkspace workspace="Tools" />} />
              <Route path="/intelligence/jobs"           element={<IntelligenceWorkspace workspace="Jobs" />} />
              <Route path="/intelligence/memory"         element={<IntelligenceWorkspace workspace="Memory" />} />
              <Route path="/intelligence/usage"          element={<IntelligenceWorkspace workspace="Usage" />} />
              <Route path="/intelligence/actions"        element={<IntelligenceWorkspace workspace="Action lifecycle" />} />
              <Route path="/intelligence/evals"          element={<IntelligenceWorkspace workspace="Evals & trust" />} />
            </Route>
            <Route path="/performance"  element={wrap(gated('performance',  <Performance />))} />
            <Route path="/pnl"          element={wrap(gated('performance',  <PnLDashboard />))} />
            <Route path="/ai-strategy"  element={wrap(gated('ai-strategy',  <AIStrategyGenerator />))} />
            <Route path="/correlation"  element={wrap(gated('correlation',  <CorrelationDashboard />))} />
            <Route path="/indicators"        element={wrap(gated('indicators',        <CustomIndicators />))} />
            <Route path="/pattern-detector"  element={wrap(gated('pattern-detector',  <PatternDetector />))} />
            <Route path="/walk-forward"      element={wrap(gated('walk-forward',      <WalkForward />))} />
            <Route path="/ab-testing"   element={wrap(gated('ab-testing',   <ABTesting />))} />
            <Route path="/tca"          element={wrap(gated('tca',          <TCADashboard />))} />

            {/* Community */}
            {/* Leaderboard and Marketplace are public-preview pages — no login required.
                Authenticated users get full interactive features; anonymous visitors see
                the read-only view.  Removing AuthGuard here prevents the redirect to
                /login for unauthenticated visitors and makes the pages discoverable. */}
            <Route path="/leaderboard"  element={wrap(<Leaderboard />)} />
            {/* /signals = canonical Signal Feed; /feed and /social kept as aliases */}
            <Route path="/signals"      element={wrap(gated('signals',      <SocialFeed />))} />
            <Route path="/feed"         element={<CanonicalRedirect to="/signals" />} />
            <Route path="/social"       element={<CanonicalRedirect to="/signals" />} />
            <Route path="/social-feed"  element={<CanonicalRedirect to="/signals" />} />
            <Route path="/marketplace"  element={wrap(<Marketplace />)} />
            <Route path="/affiliate"    element={wrap(gated('affiliate',    <Affiliate />))} />

            {/* Enterprise features */}
            <Route path="/research"     element={wrap(gated('research',     <ResearchPage />))} />
            <Route path="/teams"        element={wrap(gated('teams',        <TeamsPage />))} />
            <Route path="/replay"       element={wrap(gated('replay',       <ReplayPage />))} />

            {/* Account */}
            <Route path="/profile"         element={wrap(gated('profile',      <Profile />))} />
            <Route path="/profile/:id"     element={wrap(<Profile />)} />
            <Route path="/wallet"          element={wrap(gated('wallet',       <Wallet />))} />
            <Route path="/sub-accounts"    element={wrap(gated('sub-accounts', <SubAccounts />))} />
            <Route path="/elite"           element={wrap(gated('elite',        <EliteDashboard />))} />
            <Route path="/checkout"        element={wrap(<AuthGuard><CryptoCheckout /></AuthGuard>)} />
            {/* /upgrade = canonical in-app Upgrade Plan. Public /pricing lives in
                the public route group below so logged-out visitors get the clean
                pricing page (no app shell) the landing footer links to. */}
            <Route path="/upgrade"         element={wrap(<PricingPage />)} />
            {/* /docs inside AppShell so sidebar stays visible for logged-in users */}
            <Route path="/docs"            element={wrap(<DocsPage />)} />
            <Route path="/settings"        element={wrap(gated('settings',     <Settings />))} />
            <Route path="/2fa-setup"       element={wrap(<AuthGuard><TwoFactorSetup /></AuthGuard>)} />
            <Route path="/notifications"   element={wrap(<AuthGuard><NotificationsPage /></AuthGuard>)} />
            <Route path="/support"         element={wrap(<AuthGuard><Support /></AuthGuard>)} />
            <Route path="/kyc"             element={wrap(<AuthGuard><KYCPage /></AuthGuard>)} />
            <Route path="/chat"            element={wrap(<AuthGuard><ChatPage /></AuthGuard>)} />
            <Route path="/ai-assistant"    element={wrap(<AuthGuard><AIAssistant /></AuthGuard>)} />
            <Route path="/mobile"          element={wrap(<AuthGuard><MobilePage /></AuthGuard>)} />
            {/* `/mobile` is also the mount point of the mobile API v2 sub-app (its websocket paths live
                under it), so a browser GET there is answered by the API. The page is served here, at a
                real route, until that mount can move without breaking live clients (F198). */}
            <Route path="/mobile-app"      element={wrap(<AuthGuard><MobilePage /></AuthGuard>)} />
            <Route path="/academy"         element={wrap(<AuthGuard><Academy /></AuthGuard>)} />

            {/* Admin */}
            <Route path="/admin"        element={wrap(adminOnly(<AdminPanel />))} />
            <Route path="/audit"        element={wrap(adminOnly(<AuditLog />))} />
            {/* The audit's own progress: every finding, review surface, captured
                frame and injected-defect harness, read from the artifacts. */}
            <Route path="/audit-progress" element={wrap(adminOnly(<AuditProgress />))} />
            {/* The map and location surface: what this deployment's assets report,
                what imagery it can ask for, and what it refuses to claim. Admin-tier
                like the rest of the reviewer's material; the acting controls inside
                it need a superadmin with a verified second factor, which the backend
                enforces and the page surfaces as the refusal it is. */}
            <Route path="/geospatial"    element={wrap(adminOnly(<Geospatial />))} />
            {/* The supervised-agent operations surface (api/safe_agent_platform.py).
                Fifteen of that module's write routes had no caller on any screen — a
                task could be planned, approved, executed and rolled back only by curl.
                Admin-tier to read; the execute, rollback and model-routing controls
                inside it need a superadmin with a verified second factor, which the
                backend enforces and the page states before the click. */}
            <Route path="/ai-operations" element={wrap(adminOnly(<AIOperations />))} />
            {/* Step-up authorization: Admins receive a bounded read-only landing
                surface; challenge, proof and intervention APIs remain
                superadmin+2FA protected. */}
            <Route path="/step-up"       element={wrap(adminOnly(<StepUpAuthorization />))} />
            <Route path="/audit-log"    element={<CanonicalRedirect to="/audit" />} />
            {/* A backtest is an operation, not a redirect. `/backtest` used to send the
                reader to `/ai-strategy`, which generates a strategy and displays the backtest
                the generator happened to run — it cannot run one. Four pages link here
                ("Test the generated strategy", "Single-strategy run", "Test a research
                idea"), and they landed back on the page they came from. This one runs it. */}
            <Route path="/backtest"     element={wrap(gated('backtest', <Backtest />))} />
            <Route path="/security"     element={wrap(adminOnly(<SecurityDashboard />))} />
            <Route path="/auto-heal"    element={wrap(adminOnly(<AutoHealDashboard />))} />
            {/* One page, not two components side by side. `Observability`
                renders the engine grid inside its own shell now — as a fragment
                here, the shell closed and its "Where to next" footer landed in
                the middle of the page, with the whole microstructure grid
                below it. */}
            <Route path="/observability" element={wrap(adminOnly(<Observability />))} />
            <Route path="/ml-ops"        element={wrap(adminOnly(<MLDashboard />))} />
            <Route path="/ai-core"       element={wrap(adminOnly(<AICore />))} />
            <Route path="/support-console" element={wrap(adminOnly(<SupportConsole />))} />
            <Route path="/strategy-builder" element={wrap(gated('strategy-builder', <StrategyBuilder />))} />
            <Route path="/transparency"  element={wrap(<Transparency />)} />
            <Route path="/news"          element={wrap(<NewsSentiment />)} />
            {/* Whitelabel is a tenant/platform control plane, not an Admin
                workspace. Keep the route guard aligned with navConfig and the
                backend's Superadmin policy. */}
            <Route path="/whitelabel"   element={wrap(superAdminOnly(<WhitelabelAdmin />))} />

            {/* Superadmin-only — /master-control canonical; /superadmin kept as alias */}
            <Route path="/master-control"      element={wrap(superAdminOnly(<SuperAdminDashboard />))} />
            <Route path="/superadmin"          element={wrap(superAdminOnly(<SuperAdminDashboard />))} />
            {/* /reliability canonical; /system-reliability kept as alias */}
            <Route path="/reliability"         element={wrap(superAdminOnly(<SystemReliability />))} />
            <Route path="/system-reliability"  element={<CanonicalRedirect to="/reliability" />} />

            {/* Fallback — runs the SAME session-restore path as every other route.
                Reading isAuth here directly made a full page load of an unknown
                path redirect a SIGNED-IN user to the login form: isAuthenticated
                is deliberately false until the restore round-trip finishes, and
                this route never waited for it (F-124 — measured as
                `auth-lost / still-signed-out` on /this-page-does-not-exist by the
                rendered-contrast walk, the only row in the walk that failed).
                AuthGuard also preserves the attempted path in `state.from`. */}
            <Route path="*" element={<AuthGuard><NotFound /></AuthGuard>} />
          </Routes>
        </Suspense>
        </div>
      </main>
      </div>
    </div>
    {isAuth && <AISupportWidget />}
    {/* The AI presence, on every authenticated screen. Owner request,
        2026-09-07. It renders nothing on /ai-core, which is already a
        presence, and nothing at all when it cannot see the page: an assistant
        overlay must never be the reason a trading page fails to render, and
        must never claim to be watching something it cannot see. */}
    {isAuth && <PresenceAnywhereMount />}
    </>
  );
};


// ── Root ──────────────────────────────────────────────────────────────────────
const App: React.FC = () => (
  <QueryClientProvider client={queryClient}>
    <ToastProvider>
      <ConfirmDialogProvider>
        {/* S10-04: Shift+K halts trading from anywhere. Every other kill-switch
            trigger lives in Settings or the superadmin panel, so a trader
            watching a position run against them had to navigate away from the
            trading screen to stop trading. Renders nothing; it only binds. */}
        <KillSwitchHotkey />
        <BrowserRouter>
          <RouteMetadata />
          <ErrorBoundary>
            <Suspense fallback={<PageFallback />}>
              <Routes>
                <Route path="/"                element={<LandingPage />} />
                <Route path="/landing"         element={<LandingPage />} />
                <Route path="/login"           element={<Login />} />
                <Route path="/register"        element={<Register />} />
                <Route path="/forgot-password" element={<ForgotPassword />} />
                <Route path="/reset-password"  element={<ResetPassword />} />
                <Route path="/onboarding"      element={<Onboarding />} />
                {/* Public pages — no auth required */}
                {/* /pricing = public marketing pricing page for unauthenticated visitors */}
                {/* /upgrade = authenticated plan upgrade page (inside AppShell) */}
                <Route path="/pricing"         element={<PricingPage />} />
                {/* /docs is NOT registered here. It was, and this outer group
                    matches first, so it shadowed the AppShell registration
                    below and logged-in users never got the sidebar the comment
                    there promises. AppShell's own /docs route sits above its 404
                    fallback, so anonymous visitors still reach the page. */}
                <Route path="/terms"           element={<TermsAndRiskDisclosure />} />
                <Route path="/risk-disclosure" element={<TermsAndRiskDisclosure />} />
                <Route path="/privacy"         element={<PrivacyPolicy />} />
                <Route path="/*"               element={<AppShell />} />
              </Routes>
              {/* Global command palette — available on all authenticated pages */}
              <CommandPalette />
            </Suspense>
          </ErrorBoundary>
        </BrowserRouter>
      </ConfirmDialogProvider>
    </ToastProvider>
  </QueryClientProvider>
);

// suppress unused import warning — ThemeToggle is used inside Sidebar
void ThemeToggle;

export default App;

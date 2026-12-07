/**
 * Component tests — AuthGuard, Login, App routing
 * ~80 tests
 */

import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { MemoryRouter, Routes, Route } from 'react-router-dom';
import React from 'react';
import { useStore } from '../store';
import AuthGuard from '../components/AuthGuard';
import * as useApiModule from '../hooks/useApi';

// Must be at module top level — vi.mock calls are hoisted by Vitest before
// any test code runs, so placing them inside describe() causes a warning.
vi.mock('../hooks/useApi', () => ({
  authApi: {
    login:            vi.fn(),
    logout:           vi.fn().mockResolvedValue({ data: {} }),
    // AuthGuard calls authApi.me().then(...) on mount to sync the role from
    // the server. The mock must return a resolved Promise — not undefined —
    // otherwise .then() throws "Cannot read properties of undefined".
    // The resolved value is updated in beforeEach to echo the current store
    // user so role-sync never overwrites the role the test intentionally set.
    me:               vi.fn().mockResolvedValue({ data: { id: '1', email: 'a@b.com', username: 'trader1', role: 'trader' } }),
    register:         vi.fn(),
    activateFreeTier: vi.fn().mockResolvedValue({ data: { tier: 'free' } }),
  },
  tradingApi: {
    positions:         vi.fn().mockResolvedValue({ data: { positions: [] } }),
    signals:           vi.fn().mockResolvedValue({ data: { signals: [] } }),
    account:           vi.fn().mockResolvedValue({ data: null }),
    ohlcv:             vi.fn().mockResolvedValue({ data: [] }),
    placeOrder:        vi.fn().mockResolvedValue({ data: {} }),
    closePosition:     vi.fn().mockResolvedValue({ data: {} }),
    closeAllPositions: vi.fn().mockResolvedValue({ data: {} }),
    trades:            vi.fn().mockResolvedValue({ data: { trades: [] } }),
    regime:            vi.fn().mockResolvedValue({ data: { regime: 'BULLISH', confidence: 0.82, volatility: 'LOW', trend: 'UP' } }),
    brainState:        vi.fn().mockResolvedValue({ data: { status: 'active', mode: 'live', active_strategies: ['momentum'] } }),
    emergencyStop:     vi.fn().mockResolvedValue({ data: {} }),
    aiAnalysis:        vi.fn().mockResolvedValue({ data: { direction: 'long', confidence: 0.78, reasoning: 'Bullish momentum' } }),
    riskMetrics:       vi.fn().mockResolvedValue({ data: {} }),
  },
  mlApi: {
    accuracy: vi.fn().mockResolvedValue({ data: { models: [] } }),
    predict:  vi.fn().mockResolvedValue({ data: {} }),
    models:   vi.fn().mockResolvedValue({ data: [] }),
    features: vi.fn().mockResolvedValue({ data: { features: [] } }),
  },
  mlExtendedApi: {
    health:      vi.fn().mockResolvedValue({ data: { status: 'ok', model_loaded: true } }),
    retrain:     vi.fn().mockResolvedValue({ data: {} }),
    filterStats: vi.fn().mockResolvedValue({ data: {} }),
    rlStatus:    vi.fn().mockResolvedValue({ data: {} }),
    rlTrain:     vi.fn().mockResolvedValue({ data: {} }),
    walkForward: vi.fn().mockResolvedValue({ data: {} }),
    explain:     vi.fn().mockResolvedValue({ data: {} }),
  },
  backtestApi: {
    run: vi.fn(), results: vi.fn(), list: vi.fn(),
  },
  performanceApi: {
    summary:     vi.fn().mockResolvedValue({ data: {} }),
    equity:      vi.fn().mockResolvedValue({ data: { curve: [] } }),
    equityCurve: vi.fn().mockResolvedValue({ data: [] }),
    trades:      vi.fn().mockResolvedValue({ data: { trades: [] } }),
    weekly:      vi.fn().mockResolvedValue({ data: {} }),
    weeklyList:  vi.fn().mockResolvedValue({ data: [] }),
  },
  signalsApi: {
    active:    vi.fn().mockResolvedValue({ data: [] }),
    latest:    vi.fn().mockResolvedValue({ data: [] }),
    history:   vi.fn().mockResolvedValue({ data: [] }),
    summary:   vi.fn().mockResolvedValue({ data: {} }),
    analytics: vi.fn().mockResolvedValue({ data: {} }),
    generate:  vi.fn().mockResolvedValue({ data: {} }),
    setAlert:  vi.fn().mockResolvedValue({ data: {} }),
  },
  dataLayerApi: {
    health:         vi.fn().mockResolvedValue({ data: {} }),
    tick:           vi.fn().mockResolvedValue({ data: {} }),
    sentiment:      vi.fn().mockResolvedValue({ data: { signal: { news_sentiment_score: 0, news_sentiment_momentum: 0, news_article_count_1h: 0, news_bullish_ratio: 0.5 }, recent_articles: [] } }),
    macro:          vi.fn().mockResolvedValue({ data: { calendar_features: {}, macro_features: {}, is_blackout: false, impact_score: 0, upcoming_events: [] } }),
    microstructure: vi.fn().mockResolvedValue({ data: { snapshot: null, features: {} } }),
    quality:        vi.fn().mockResolvedValue({ data: {} }),
    lineage:        vi.fn().mockResolvedValue({ data: [] }),
    feeds:          vi.fn().mockResolvedValue({ data: [] }),
  },
  calendarApi: {
    upcoming:     vi.fn().mockResolvedValue({ data: [] }),
    today:        vi.fn().mockResolvedValue({ data: [] }),
    highImpact:   vi.fn().mockResolvedValue({ data: [] }),
    autoPause:    vi.fn().mockResolvedValue({ data: {} }),
    setAutoPause: vi.fn().mockResolvedValue({ data: {} }),
    fomc:         vi.fn().mockResolvedValue({ data: [] }),
  },
  correlationApi: {
    matrix: vi.fn().mockResolvedValue({ data: { matrix: {}, symbols: [] } }),
    cot:    vi.fn().mockResolvedValue({ data: {} }),
  },
  walkForwardApi: {
    list: vi.fn().mockResolvedValue({ data: [] }),
    get:  vi.fn().mockResolvedValue({ data: {} }),
    run:  vi.fn().mockResolvedValue({ data: {} }),
  },
  leaderboardApi: {
    list: vi.fn().mockResolvedValue({ data: [] }),
  },
  accountsApi: {
    listSubAccounts:  vi.fn().mockResolvedValue({ data: [] }),
    createSubAccount: vi.fn().mockResolvedValue({ data: {} }),
    updateSubAccount: vi.fn().mockResolvedValue({ data: {} }),
    deleteSubAccount: vi.fn().mockResolvedValue({ data: {} }),
    listTeams:        vi.fn().mockResolvedValue({ data: [] }),
    createTeam:       vi.fn().mockResolvedValue({ data: {} }),
    inviteMember:     vi.fn().mockResolvedValue({ data: {} }),
    updateMember:     vi.fn().mockResolvedValue({ data: {} }),
    removeMember:     vi.fn().mockResolvedValue({ data: {} }),
  },
  auditApi: {
    list:   vi.fn().mockResolvedValue({ data: [] }),
    export: vi.fn().mockResolvedValue({ data: new Blob() }),
  },
  superadminApi: {
    overview:          vi.fn().mockResolvedValue({ data: {
      system_health: 'healthy', uptime_pct: 99.9, engine_status: 'running',
      total_users: 1000, active_users_24h: 50, new_users_7d: 10,
      revenue_mtd: 50000, revenue_currency: 'USD', total_trades_today: 200,
      open_positions: 5, active_sessions: 30, ml_model_accuracy: 87.5,
      signals_generated_today: 120,
    } }),
    users:             vi.fn().mockResolvedValue({ data: [] }),
    systemMetrics:     vi.fn().mockResolvedValue({ data: {} }),
    jobs:              vi.fn().mockResolvedValue({ data: [] }),
    apiKeyAudit:       vi.fn().mockResolvedValue({ data: [] }),
    revokeApiKey:      vi.fn().mockResolvedValue({ data: {} }),
    infraHealth:       vi.fn().mockResolvedValue({ data: { status: 'ok', services: [] } }),
    cacheStats:        vi.fn().mockResolvedValue({ data: { hit_rate: 0.95, memory_used: 128 } }),
    dbStats:           vi.fn().mockResolvedValue({ data: { connections: 5, query_time_ms: 2 } }),
    queueStats:        vi.fn().mockResolvedValue({ data: { queues: [] } }),
    flushCache:        vi.fn().mockResolvedValue({ data: {} }),
    mlStatus:          vi.fn().mockResolvedValue({ data: {} }),
    mlModels:          vi.fn().mockResolvedValue({ data: [] }),
    engineStatus:      vi.fn().mockResolvedValue({ data: {} }),
    revenueStats:      vi.fn().mockResolvedValue({ data: {} }),
    subscriptionStats: vi.fn().mockResolvedValue({ data: {} }),
    securityEvents:    vi.fn().mockResolvedValue({ data: [] }),
    blockedIPs:        vi.fn().mockResolvedValue({ data: [] }),
    activeSessions:    vi.fn().mockResolvedValue({ data: [] }),
    logs:              vi.fn().mockResolvedValue({ data: [] }),
    featureFlags:      vi.fn().mockResolvedValue({ data: [] }),
    auditLog:          vi.fn().mockResolvedValue({ data: [] }),
    brokerHealth:      vi.fn().mockResolvedValue({ data: [] }),
    tcaMetrics:        vi.fn().mockResolvedValue({ data: [] }),
    kycQueue:          vi.fn().mockResolvedValue({ data: [] }),
    amlAlerts:         vi.fn().mockResolvedValue({ data: [] }),
    circuitBreakers:   vi.fn().mockResolvedValue({ data: [] }),
    varMetrics:        vi.fn().mockResolvedValue({ data: {} }),
    tenants:           vi.fn().mockResolvedValue({ data: [] }),
  },
  // CSRF helpers — imported by store/index.ts (resetCsrfCache) and settings pages
  getCsrfToken:      vi.fn().mockResolvedValue('test-csrf-token'),
  prefetchCsrfToken: vi.fn().mockResolvedValue(undefined),
  resetCsrfCache:    vi.fn(),
  api: {
    defaults: { baseURL: '/api', timeout: 15000, headers: { 'Content-Type': 'application/json' } },
    interceptors: {
      request:  { handlers: [{}], use: vi.fn() },
      response: { handlers: [{}], use: vi.fn() },
    },
    get:    vi.fn().mockResolvedValue({ data: {} }),
    post:   vi.fn().mockResolvedValue({ data: {} }),
    put:    vi.fn().mockResolvedValue({ data: {} }),
    patch:  vi.fn().mockResolvedValue({ data: {} }),
    delete: vi.fn().mockResolvedValue({ data: {} }),
  },
  affiliateApi: {
    account:        vi.fn().mockResolvedValue({ data: { has_affiliate_account: false } }),
    signup:         vi.fn().mockResolvedValue({ data: {} }),
    referrals:      vi.fn().mockResolvedValue({ data: { referrals: [] } }),
    leaderboard:    vi.fn().mockResolvedValue({ data: { leaderboard: [] } }),
    withdraw:       vi.fn().mockResolvedValue({ data: {} }),
    commissions:    vi.fn().mockResolvedValue({ data: { commissions: [] } }),
    updatePayment:  vi.fn().mockResolvedValue({ data: {} }),
  },
  socialApi: {
    feed:             vi.fn().mockResolvedValue({ data: { items: [], total: 0, page: 1 } }),
    react:            vi.fn().mockResolvedValue({ data: {} }),
    comments:         vi.fn().mockResolvedValue({ data: { comments: [] } }),
    addComment:       vi.fn().mockResolvedValue({ data: {} }),
    optIn:            vi.fn().mockResolvedValue({ data: {} }),
    optOut:           vi.fn().mockResolvedValue({ data: {} }),
    optStatus:        vi.fn().mockResolvedValue({ data: { opted_in: false } }),
    copyTrader:       vi.fn().mockResolvedValue({ data: {} }),
    stopCopy:         vi.fn().mockResolvedValue({ data: {} }),
    activeCopies:     vi.fn().mockResolvedValue({ data: [] }),
    updateAllocation: vi.fn().mockResolvedValue({ data: {} }),
    profile:          vi.fn().mockResolvedValue({ data: {} }),
    follow:           vi.fn().mockResolvedValue({ data: {} }),
    unfollow:         vi.fn().mockResolvedValue({ data: {} }),
  },
  profileApi: {
    get:          vi.fn().mockResolvedValue({ data: {} }),
    update:       vi.fn().mockResolvedValue({ data: {} }),
    uploadAvatar: vi.fn().mockResolvedValue({ data: {} }),
    follow:       vi.fn().mockResolvedValue({ data: {} }),
    unfollow:     vi.fn().mockResolvedValue({ data: {} }),
    followers:    vi.fn().mockResolvedValue({ data: [] }),
    following:    vi.fn().mockResolvedValue({ data: [] }),
    signals:      vi.fn().mockResolvedValue({ data: [] }),
    strategies:   vi.fn().mockResolvedValue({ data: [] }),
    stats:        vi.fn().mockResolvedValue({ data: {} }),
  },
  adminApi: {
    users:           vi.fn().mockResolvedValue({ data: { users: [], total: 0 } }),
    user:            vi.fn().mockResolvedValue({ data: {} }),
    updateUser:      vi.fn().mockResolvedValue({ data: {} }),
    banUser:         vi.fn().mockResolvedValue({ data: {} }),
    unbanUser:       vi.fn().mockResolvedValue({ data: {} }),
    resetPassword:   vi.fn().mockResolvedValue({ data: {} }),
    auditLog:        vi.fn().mockResolvedValue({ data: { events: [], total: 0 } }),
    auditExport:     vi.fn().mockResolvedValue({ data: {} }),
    platformConfig:  vi.fn().mockResolvedValue({ data: {} }),
    updateConfig:    vi.fn().mockResolvedValue({ data: {} }),
    maintenanceMode: vi.fn().mockResolvedValue({ data: {} }),
    kycList:         vi.fn().mockResolvedValue({ data: { kyc: [] } }),
    kycApprove:      vi.fn().mockResolvedValue({ data: {} }),
    kycReject:       vi.fn().mockResolvedValue({ data: {} }),
    lockdown:        vi.fn().mockResolvedValue({ data: {} }),
    unblockIp:       vi.fn().mockResolvedValue({ data: {} }),
    blockIp:         vi.fn().mockResolvedValue({ data: {} }),
  },
  marketplaceApi: {
    strategies:      vi.fn().mockResolvedValue({ data: { strategies: [], total: 0 } }),
    strategy:        vi.fn().mockResolvedValue({ data: {} }),
    purchase:        vi.fn().mockResolvedValue({ data: {} }),
    featured:        vi.fn().mockResolvedValue({ data: [] }),
    stats:           vi.fn().mockResolvedValue({ data: {} }),
    list:            vi.fn().mockResolvedValue({ data: { strategies: [], total: 0 } }),
    myStrategies:    vi.fn().mockResolvedValue({ data: { strategies: [] } }),
    review:          vi.fn().mockResolvedValue({ data: {} }),
    reviews:         vi.fn().mockResolvedValue({ data: { reviews: [] } }),
    unsubscribe:     vi.fn().mockResolvedValue({ data: {} }),
    mySubscriptions: vi.fn().mockResolvedValue({ data: [] }),
  },
  journalApi: {
    trades:       vi.fn().mockResolvedValue({ data: { trades: [], total: 0 } }),
    trade:        vi.fn().mockResolvedValue({ data: {} }),
    updateTrade:  vi.fn().mockResolvedValue({ data: {} }),
    stats:        vi.fn().mockResolvedValue({ data: { total_trades: 0, win_rate: 0, avg_pnl: 0, best_trade_pnl: 0, worst_trade_pnl: 0, rule_deviation_count: 0, by_tag: [], by_emotion: [] } }),
    mistakes:     vi.fn().mockResolvedValue({ data: { mistakes: [] } }),
    emotionStats: vi.fn().mockResolvedValue({ data: {} }),
    weeklyReport: vi.fn().mockResolvedValue({ data: {} }),
    export:       vi.fn().mockResolvedValue({ data: {} }),
    tags:         vi.fn().mockResolvedValue({ data: [] }),
  },
}));

// ─── Helpers ──────────────────────────────────────────────────────────────────

const mockUser = { id: '1', email: 'a@b.com', username: 'trader1', role: 'trader' as const };

/**
 * Build a minimal valid JWT with an exp 1 hour in the future.
 * AuthGuard now calls isTokenExpired() so tests must supply a real-shaped token.
 */
function makeMockJwt(overrides: Record<string, unknown> = {}): string {
  const header  = btoa(JSON.stringify({ alg: 'HS256', typ: 'JWT' })).replace(/=/g, '');
  const payload = btoa(JSON.stringify({
    sub: '1',
    type: 'access',
    exp: Math.floor(Date.now() / 1000) + 3600,
    ...overrides,
  })).replace(/=/g, '');
  return `${header}.${payload}.sig`;
}

function renderWithRouter(ui: React.ReactElement, { initialEntries = ['/'] } = {}) {
  return render(
    <MemoryRouter initialEntries={initialEntries}>
      {ui}
    </MemoryRouter>
  );
}

beforeEach(() => {
  useStore.setState({
    token: null, user: null, isAuthenticated: false,
    prices: {}, priceHistory: {},
    positions: [], signals: [],
    account: null,
    wsStatus: 'disconnected', lastHeartbeat: null,
  });
});

// ─── AuthGuard ────────────────────────────────────────────────────────────────

describe('AuthGuard', () => {
  // Before each AuthGuard test, update authApi.me to echo back whatever user
  // the test sets in the store. This prevents AuthGuard's role-sync from
  // overwriting the role the test intentionally configured.
  beforeEach(() => {
    vi.mocked(useApiModule.authApi.me).mockImplementation(() =>
      Promise.resolve({ data: useStore.getState().user ?? { id: '1', email: 'a@b.com', username: 'trader1', role: 'trader' } }) as never
    );
  });

  it('redirects to /login when not authenticated', async () => {
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard><div>Protected</div></AuthGuard>} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>
    );
    // Asynchronous since audit O-01: an empty store first asks the refresh
    // cookie once, then redirects. The protected content never shows.
    expect(screen.queryByText('Protected')).not.toBeInTheDocument();
    expect(await screen.findByText('Login Page')).toBeInTheDocument();
    expect(screen.queryByText('Protected')).not.toBeInTheDocument();
  });

  // AuthGuard shows a spinner while syncing role from /api/auth/me on mount.
  // All tests that assert on authenticated content must use waitFor to wait
  // past the spinner before asserting.

  it('renders children when authenticated', async () => {
    useStore.getState().setAuth(makeMockJwt(), mockUser);
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard><div>Protected Content</div></AuthGuard>} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Protected Content')).toBeInTheDocument());
  });

  it('does not show login page when authenticated', async () => {
    useStore.getState().setAuth(makeMockJwt(), mockUser);
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard><div>Protected</div></AuthGuard>} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.queryByText('Login Page')).not.toBeInTheDocument());
  });

  it('shows access denied for insufficient role', async () => {
    useStore.getState().setAuth(makeMockJwt(), mockUser); // trader role
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard requiredRole="admin"><div>Admin Only</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Access Denied')).toBeInTheDocument());
    expect(screen.queryByText('Admin Only')).not.toBeInTheDocument();
  });

  it('allows access when role is sufficient', async () => {
    useStore.getState().setAuth(makeMockJwt(), { ...mockUser, role: 'admin' });
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard requiredRole="admin"><div>Admin Content</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Admin Content')).toBeInTheDocument());
  });

  it('superadmin can access admin-required routes', async () => {
    useStore.getState().setAuth(makeMockJwt(), { ...mockUser, role: 'superadmin' });
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard requiredRole="admin"><div>Admin Content</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Admin Content')).toBeInTheDocument());
  });

  it('user role cannot access trader-required routes', async () => {
    useStore.getState().setAuth(makeMockJwt(), { ...mockUser, role: 'user' });
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard requiredRole="trader"><div>Trader Content</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Access Denied')).toBeInTheDocument());
  });

  it('trader can access trader-required routes', async () => {
    useStore.getState().setAuth(makeMockJwt(), { ...mockUser, role: 'trader' });
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard requiredRole="trader"><div>Trader Content</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Trader Content')).toBeInTheDocument());
  });

  it('renders multiple children', async () => {
    useStore.getState().setAuth(makeMockJwt(), mockUser);
    renderWithRouter(
      <Routes>
        <Route path="/" element={
          <AuthGuard>
            <div>Child 1</div>
            <div>Child 2</div>
          </AuthGuard>
        } />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Child 1')).toBeInTheDocument());
    expect(screen.getByText('Child 2')).toBeInTheDocument();
  });

  it('access denied message mentions required role', async () => {
    useStore.getState().setAuth(makeMockJwt(), { ...mockUser, role: 'user' });
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard requiredRole="superadmin"><div>Super</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText(/superadmin/i)).toBeInTheDocument());
  });

  it('no requiredRole allows any authenticated user', async () => {
    useStore.getState().setAuth(makeMockJwt(), { ...mockUser, role: 'user' });
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard><div>Open Content</div></AuthGuard>} />
        <Route path="/login" element={<div>Login</div>} />
      </Routes>
    );
    await waitFor(() => expect(screen.getByText('Open Content')).toBeInTheDocument());
  });

  it('redirects expired token to /login', () => {
    // exp in the past → isTokenExpired returns true
    useStore.getState().setAuth(makeMockJwt({ exp: Math.floor(Date.now() / 1000) - 60 }), mockUser);
    renderWithRouter(
      <Routes>
        <Route path="/" element={<AuthGuard><div>Protected</div></AuthGuard>} />
        <Route path="/login" element={<div>Login Page</div>} />
      </Routes>
    );
    expect(screen.getByText('Login Page')).toBeInTheDocument();
    expect(screen.queryByText('Protected')).not.toBeInTheDocument();
  });
});

// ─── Login page ───────────────────────────────────────────────────────────────

describe('Login page', () => {

  async function renderLogin() {
    const Login = (await import('../pages/Login')).default;
    return renderWithRouter(
      <Routes>
        <Route path="/" element={<Login />} />
        <Route path="/dashboard" element={<div>Dashboard</div>} />
      </Routes>
    );
  }

  it('renders HOPEFX branding', async () => {
    await renderLogin();
    expect(screen.getByText(/HOPE/)).toBeInTheDocument();
  });

  it('renders email input', async () => {
    await renderLogin();
    expect(screen.getByLabelText(/email or username/i)).toBeInTheDocument();
  });

  it('renders password input', async () => {
    await renderLogin();
    expect(screen.getByLabelText(/^password$/i)).toBeInTheDocument();
  });

  it('renders sign in button', async () => {
    await renderLogin();
    expect(screen.getByRole('button', { name: /sign in/i })).toBeInTheDocument();
  });

  it('shows error when submitting empty form', async () => {
    await renderLogin();
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));
    expect(screen.getByText(/required/i)).toBeInTheDocument();
  });

  it('shows error when only email provided', async () => {
    await renderLogin();
    fireEvent.change(screen.getByLabelText(/email or username/i), { target: { value: 'user@test.com' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));
    expect(screen.getByText(/required/i)).toBeInTheDocument();
  });

  it('calls authApi.login with credentials', async () => {
    const { authApi } = await import('../hooks/useApi');
    vi.mocked(authApi.login).mockResolvedValueOnce({
      data: { access_token: 'tok', token_type: 'bearer', user: mockUser },
    } as never);

    await renderLogin();
    fireEvent.change(screen.getByLabelText(/email or username/i), { target: { value: 'trader@hopefx.io' } });
    fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: 'pass123' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(authApi.login).toHaveBeenCalledWith({ email: 'trader@hopefx.io', password: 'pass123' });  // pragma: allowlist secret
    });
  });

  it('stores token in store after successful login', async () => {
    const { authApi } = await import('../hooks/useApi');
    vi.mocked(authApi.login).mockResolvedValueOnce({
      data: { access_token: 'my-token', token_type: 'bearer', user: mockUser },
    } as never);

    await renderLogin();
    fireEvent.change(screen.getByLabelText(/email or username/i), { target: { value: 'trader@hopefx.io' } });
    fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: 'pass123' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(useStore.getState().token).toBe('my-token');
    });
  });

  it('shows error message on failed login', async () => {
    const { authApi } = await import('../hooks/useApi');
    vi.mocked(authApi.login).mockRejectedValueOnce({
      response: { data: { detail: 'Invalid credentials' } },
    });

    await renderLogin();
    fireEvent.change(screen.getByLabelText(/email or username/i), { target: { value: 'bad@test.com' } });
    fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: 'wrong' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(screen.getByText(/invalid credentials/i)).toBeInTheDocument();
    });
  });

  it('shows generic error when no detail in response', async () => {
    const { authApi } = await import('../hooks/useApi');
    vi.mocked(authApi.login).mockRejectedValueOnce(new Error('Network error'));

    await renderLogin();
    fireEvent.change(screen.getByLabelText(/email or username/i), { target: { value: 'user@test.com' } });
    fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: 'pass' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    // humaniseError passes through unrecognised messages as-is (≤120 chars)
    await waitFor(() => {
      expect(screen.getByText(/network error/i)).toBeInTheDocument();
    });
  });

  it('normalises email to lowercase before sending', async () => {
    const { authApi } = await import('../hooks/useApi');
    vi.mocked(authApi.login).mockResolvedValueOnce({
      data: { access_token: 'tok', token_type: 'bearer', user: mockUser },
    } as never);

    await renderLogin();
    fireEvent.change(screen.getByLabelText(/email or username/i), { target: { value: '  Trader@HopeFX.io  ' } });
    fireEvent.change(screen.getByLabelText(/^password$/i), { target: { value: 'pass' } });
    fireEvent.click(screen.getByRole('button', { name: /sign in/i }));

    await waitFor(() => {
      expect(authApi.login).toHaveBeenCalledWith({ email: 'trader@hopefx.io', password: 'pass' });  // pragma: allowlist secret
    });
  });

  it('has status page link', async () => {
    await renderLogin();
    expect(screen.getByText(/system status/i)).toBeInTheDocument();
  });

  it('has support link', async () => {
    await renderLogin();
    expect(screen.getByText(/support/i)).toBeInTheDocument();
  });

  it('password input is type=password', async () => {
    await renderLogin();
    const input = screen.getByLabelText(/^password$/i) as HTMLInputElement;
    expect(input.type).toBe('password');
  });
});

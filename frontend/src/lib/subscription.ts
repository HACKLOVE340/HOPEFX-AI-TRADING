/**
 * subscription.ts
 * Defines subscription plans, feature gates, and role-based access control.
 *
 * Role hierarchy (lowest → highest):
 *   user < trader < admin < superadmin
 *
 * Access rules:
 *   - superadmin  → bypasses EVERY gate: plan, role, feature flag, everything.
 *                   Has exclusive access to /superadmin and all superadmin-only
 *                   settings sections. Cannot be impersonated or demoted by admins.
 *   - admin       → bypasses plan gates but NOT superadmin-only gates.
 *                   Can access /admin, /audit, /security, /auto-heal, /whitelabel.
 *   - trader      → plan-gated features at starter/pro/enterprise/elite tiers.
 *   - user        → free tier only.
 *
 * Canonical 5-tier system (matches backend monetization/pricing.py):
 *   free | starter | professional | enterprise | elite
 *
 * The frontend uses 'pro' as a short alias for 'professional' in UI labels
 * and nav config. normalisePlan() maps API responses to the canonical set.
 */

import type { UserRole } from '../store';

/** Canonical plan IDs — must match backend SubscriptionTier values. */
export type Plan = 'free' | 'starter' | 'professional' | 'enterprise' | 'elite';

/** Short UI alias accepted in nav config and feature gates. */
export type PlanAlias = Plan | 'pro';

export const PLAN_RANK: Record<Plan, number> = {
  free:         0,
  starter:      1,
  professional: 2,
  enterprise:   3,
  elite:        4,
};

/**
 * Normalise any plan string (including legacy 'pro', 'basic') to a canonical Plan.
 * Called on every API response so the rest of the app always sees canonical values.
 */
export function normalisePlan(raw: string | undefined | null): Plan {
  const lower = (raw ?? 'free').toLowerCase();
  // Map legacy / alias values
  if (lower === 'pro') return 'professional';
  if (lower === 'basic') return 'starter';
  const valid: Plan[] = ['free', 'starter', 'professional', 'enterprise', 'elite'];
  return valid.includes(lower as Plan) ? (lower as Plan) : 'free';
}

/** Resolve a PlanAlias (including 'pro') to a canonical Plan rank. */
function aliasRank(alias: PlanAlias): number {
  return PLAN_RANK[normalisePlan(alias)];
}

/**
 * Rank of any plan string, normalising aliases and unknown values first.
 *
 * Use this rather than indexing PLAN_RANK directly with a `string` — Settings
 * kept its own untyped copy of the table specifically to avoid that friction,
 * which is how a second source of truth got created.
 */
export function planRank(plan: string | null | undefined): number {
  return PLAN_RANK[normalisePlan(plan ?? 'free')];
}

export const ROLE_RANK: Record<UserRole, number> = {
  user:       0,
  trader:     1,
  admin:      2,
  superadmin: 3,
};

/** Features gated by subscription plan.
 *
 * Every featureKey used in App.tsx gated() must appear here.
 * Missing keys fall through to 'free' (safe default) but are listed
 * explicitly so the gate is intentional and auditable.
 *
 * Uses canonical Plan values (no 'pro' alias here).
 */
export const PLAN_FEATURES: Record<string, Plan> = {
  // ── Free — available to all authenticated users ───────────────────────────
  dashboard:    'free',
  trade:        'free',   // paper trading terminal (paper mode always available)
  portfolio:    'free',
  watchlist:    'free',
  calendar:     'free',
  profile:      'free',
  settings:     'free',
  leaderboard:  'free',
  marketplace:  'free',
  affiliate:    'free',
  status:       'free',
  // Journal and performance are core trading tools — available on free tier
  // so new users can track their paper trades from day one.
  journal:      'free',
  performance:  'free',
  academy:      'free',   // Academy page is free; individual episodes gate per-plan server-side
  // Declared, not defaulted (Volume 01, V1-05): these four nav featureKeys
  // fell back to free silently. Free is what they already were.
  chat:          'free',
  notifications: 'free',
  kyc:           'free',
  mobile:        'free',

  // ── Starter ───────────────────────────────────────────────────────────────
  alerts:             'starter',
  'risk-calculator':  'starter',
  wallet:             'starter',

  // ── Professional ──────────────────────────────────────────────────────────
  trading:        'professional',   // advanced AI charting terminal (ChartDashboard)
  'ai-chart':     'professional',   // AI Chart Bot (same gate as 'trading')
  terminal:       'professional',   // classic trading terminal (TradingTerminal)
  geopolitical:   'professional',   // geopolitical risk intelligence
  'ai-strategy':  'professional',
  'copy-trading': 'professional',
  'strategy-builder': 'professional',   // no-code builder; api/nocode.py enforces the same gate
  'prop-firm':    'professional',
  correlation:    'professional',
  indicators:          'professional',
  'pattern-detector':  'professional',
  'walk-forward':      'professional',
  // Same tier as walk-forward, and the same reason: POST /api/backtesting/run
  // depends on require_plan('professional') on the server. The page is where that
  // operation is reached, so the page carries the gate the operation enforces.
  'backtest':          'professional',
  'ab-testing':   'professional',
  tca:            'professional',
  nuclear:        'professional',
  feed:           'professional',
  signals:        'professional',   // alias for feed (Signal Feed)

  // ── Enterprise ────────────────────────────────────────────────────────────
  research:       'enterprise',
  teams:          'enterprise',
  replay:         'enterprise',

  // ── Elite ─────────────────────────────────────────────────────────────────
  'sub-accounts': 'elite',
  'elite':        'elite',   // Elite Hub: dedicated support, custom dev, account manager
};

// ADMIN_ONLY_ROUTES / SUPERADMIN_ONLY_ROUTES were removed (audit #71).
//
// They were exported and never imported anywhere, and they had already drifted:
// App.tsx gates seven routes with adminOnly() — including /observability and
// /ml-ops, which these sets never listed. A second, stale copy of the routing
// rules is worse than none, because the next reader cannot tell which one is
// authoritative. App.tsx's adminOnly()/superAdminOnly() wrappers are the single
// source of truth; nav visibility comes from navConfig.

// ── Role predicates ───────────────────────────────────────────────────────────

/** True only for superadmin — the highest privilege level. */
export function isSuperAdmin(role: UserRole): boolean {
  return role === 'superadmin';
}

/** True for admin or superadmin. */
export function isAdmin(role: UserRole): boolean {
  return role === 'admin' || role === 'superadmin';
}

/** True if role meets or exceeds the required role in the hierarchy. */
export function hasRole(role: UserRole, required: UserRole): boolean {
  return ROLE_RANK[role] >= ROLE_RANK[required];
}

// ── Feature access ────────────────────────────────────────────────────────────

/**
 * Check feature access.
 *
 * - superadmin: always passes (bypasses plan AND role gates).
 * - admin:      bypasses plan gates (can access all plan-gated features).
 * - trader/user: must meet the required plan tier.
 */
export function hasFeatureAccess(
  role: UserRole,
  userPlan: Plan,
  featureKey: string,
): boolean {
  if (isSuperAdmin(role)) return true;
  if (isAdmin(role)) return true;
  const requiredAlias = (PLAN_FEATURES[featureKey] ?? 'free') as PlanAlias;
  return PLAN_RANK[userPlan] >= aliasRank(requiredAlias);
}

/**
 * Check superadmin-only feature access.
 * Only superadmin passes — admins do NOT bypass this gate.
 */
export function hasSuperAdminAccess(role: UserRole): boolean {
  return isSuperAdmin(role);
}

/** Return the minimum plan required for a feature. */
export function requiredPlan(featureKey: string): Plan {
  return PLAN_FEATURES[featureKey] ?? 'free';
}

// ── Display metadata ──────────────────────────────────────────────────────────

export const PLAN_LABELS: Record<Plan, string> = {
  free:         'Free',
  starter:      'Starter',
  professional: 'Professional',
  enterprise:   'Enterprise',
  elite:        'Elite',
};

export const PLAN_COLORS: Record<Plan, string> = {
  // F-123: #475569 is a slate literal, and it is read as an INK (the plan chip,
  // the sidebar badge, the gate's heading): 2.38:1 on the dark theme's surface.
  // --text-dim is the neutral role it was standing in for, in both themes.
  free:         'var(--text-dim)',
  starter:      'var(--link)',
  professional: 'var(--accent)',
  enterprise:   'var(--link)',
  elite:        'var(--warn)',
};

// PLAN_PRICES was removed (audit #59). It was exported and never read — a
// fourth copy of the price table with nothing keeping it in step with
// api/billing.py::_PLANS, which is canonical. Prices reach the UI from
// GET /billing/plans; the amount charged is resolved server-side.

export const ROLE_LABELS: Record<UserRole, string> = {
  user:       'User',
  trader:     'Trader',
  admin:      'Admin',
  superadmin: 'Super Admin',
};

export const ROLE_COLORS: Record<UserRole, string> = {
  user:       'var(--text-dim)',
  trader:     'var(--link)',
  admin:      'var(--accent)',
  superadmin: 'var(--loss)',
};

export const ROLE_BADGE_STYLES: Record<UserRole, { bg: string; color: string; border: string }> = {
  user:       { bg: 'var(--raised)', color: 'var(--text-muted)', border: 'var(--border)' },
  trader:     { bg: 'var(--accent-soft)', color: 'var(--link)', border: 'var(--accent)' },
  admin:      { bg: 'var(--raised)', color: 'var(--ai-model)', border: 'var(--ai-model)' },
  superadmin: { bg: 'var(--raised)', color: 'var(--loss)', border: 'var(--loss)' },
};

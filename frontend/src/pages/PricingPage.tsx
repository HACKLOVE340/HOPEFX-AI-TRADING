/**
 * PricingPage — full plan comparison with live prices from /api/pricing/plans.
 *
 * Wires to:
 *   GET /api/pricing/plans        — canonical 5-tier plan catalogue
 *   GET /api/pricing/faq          — FAQ entries
 *   GET /api/billing/subscription — current user plan (to highlight active)
 *
 * Falls back to /api/billing/plans if /api/pricing/plans is unavailable.
 */

import React, { useState, useMemo } from 'react';
import { fmtPctRaw } from '../lib/utils';
import { Link, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api, pricingApi } from '../hooks/useApi';
import { useStore, selectIsAuth } from '../store';
import { normalisePlan } from '../lib/subscription';
import { PageHeader } from '../components/PageHeader';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { BarChart3, BookOpen, Check, CircleDot, ClipboardList, Handshake, Trophy, X } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

/** Every limit is optional — the catalogue omits them for some plans (audit #40). */
interface PlanLimits {
  signals_per_day?: number;
  backtests_per_month?: number;
  live_accounts?: number;
  max_strategies?: number;
  max_brokers?: number;
}

interface PlanData {
  id: string;
  name: string;
  tagline?: string;
  price_usd_monthly: number;
  price_usd_annual: number;
  annual_savings_pct?: number;
  commission_rate: number;
  commission_label?: string;
  badge?: string | null;
  cta?: string;
  cta_href?: string;
  features: Record<string, boolean> | string[];
  limits?: PlanLimits;
  highlights?: string[];
}

function hasFeature(plan: PlanData, key: string): boolean {
  if (Array.isArray(plan.features)) return plan.features.includes(key);
  return Boolean((plan.features as Record<string, boolean>)[key]);
}

// ── Constants ─────────────────────────────────────────────────────────────────

const FEATURE_LABELS: Record<string, string> = {
  paper_trading:       'Paper trading',
  live_trading:        'Live trading',
  ai_signals:          'AI signals',
  backtesting:         'Backtesting',
  pattern_recognition: 'Pattern recognition',
  api_access:          'API access',
  priority_support:    'Priority support',
  news_integration:    'News integration',
  white_label:         'White-label branding',
  dedicated_support:   'Dedicated support',
  custom_development:  'Custom development',
};

const ALL_FEATURES = Object.keys(FEATURE_LABELS);

/** F-115: each plan's accent is a *fill* here, so the badge's ink has to be that
 *  token's on-colour. `color: 'var(--text)'` measured 1.86:1 on `--accent` and
 *  1.70:1 on `--warn` in the dark theme. */
const PLAN_ON_ACCENT: Record<string, string> = {
  free:         'var(--bg)',
  starter:      'var(--accent-ink)',
  professional: 'var(--accent-ink)',
  enterprise:   'var(--accent-ink)',
  elite:        'var(--on-warn)',
};

const PLAN_ACCENTS: Record<string, string> = {
  free:         'var(--text-muted)',
  starter:      'var(--link)',
  professional: 'var(--accent)',
  enterprise:   'var(--link)',
  elite:        'var(--warn)',
};

const PLAN_BADGES: Record<string, string | null> = {
  free:         null,
  starter:      null,
  professional: 'Most Popular',
  enterprise:   null,
  elite:        'Best Value',
};

/** `-1` means unlimited; absent means the catalogue did not state a limit. */
function fmtLimit(v: number | undefined): string {
  if (v == null) return '—';
  return v === -1 ? 'Unlimited' : v.toString();
}

function fmtPrice(plan: PlanData, annual: boolean): string {
  if (plan.price_usd_monthly === 0) return 'Free';
  const monthly = annual && plan.price_usd_annual > 0
    ? Math.round(plan.price_usd_annual / 12)
    : plan.price_usd_monthly;
  return '$' + monthly.toLocaleString();
}

// ── Plan card ─────────────────────────────────────────────────────────────────

interface PlanCardProps {
  plan: PlanData;
  annual: boolean;
  isActive: boolean;
  /** A stranger has no plan yet: their button opens registration, and says so. */
  signedIn: boolean;
  onSelect: () => void;
}

function PlanCard({ plan, annual, isActive, signedIn, onSelect }: PlanCardProps) {
  const accent = PLAN_ACCENTS[plan.id] ?? 'var(--text-faint)';
  const onAccent = PLAN_ON_ACCENT[plan.id] ?? 'var(--text)';
  const badge  = plan.badge ?? PLAN_BADGES[plan.id] ?? null;
  const isFree = plan.price_usd_monthly === 0;

  return (
    <div style={{
      background: 'var(--raised)', border: '2px solid ' + (isActive ? accent : 'var(--border-strong)'),
      borderRadius: 16, padding: '28px 24px', display: 'flex', flexDirection: 'column',
      position: 'relative', transition: 'border-color 0.2s, transform 0.2s',
      transform: badge ? 'scale(1.03)' : 'scale(1)',
    }}>
      {badge && (
        <div style={{
          position: 'absolute', top: -12, left: '50%', transform: 'translateX(-50%)',
          background: accent, color: onAccent, fontSize: 'var(--fs-label)', fontWeight: 700,
          padding: '3px 12px', borderRadius: 20, whiteSpace: 'nowrap',
        }}>{badge}</div>
      )}
      {isActive && (
        <div style={{
          position: 'absolute', top: 12, right: 12,
          background: accent + '22', color: accent, fontSize: 'var(--fs-micro)', fontWeight: 700,
          padding: '2px 8px', borderRadius: 10, border: '1px solid ' + accent + '44',
        }}>CURRENT</div>
      )}
      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: accent,
        textTransform: 'uppercase', letterSpacing: '0.08em', marginBottom: 4 }}>
        {plan.name}
      </div>
      {plan.tagline && (
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 8, lineHeight: 1.4 }}>
          {plan.tagline}
        </div>
      )}
      <div style={{ marginBottom: 4 }}>
        <span style={{ fontSize: 'var(--fs-display)', fontWeight: 800, color: 'var(--text-strong)' }}>
          {fmtPrice(plan, annual)}
        </span>
        {!isFree && <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginLeft: 4 }}>/mo</span>}
      </div>
      {!isFree && annual && plan.price_usd_annual > 0 && (
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--gain)', marginBottom: 4 }}>
          {/* The saving comes from the catalogue (audit #70). `annual_savings_pct`
              was declared on PlanData and never read, while this line asserted
              "2 months free" — a commercial claim hardcoded in the UI that is
              only true while the backend keeps the discount at ~17%.
              LandingPage already renders the live figure. */}
          Billed ${(plan.price_usd_annual ?? 0).toLocaleString()}/yr
          {plan.annual_savings_pct != null && ` — save ${plan.annual_savings_pct}%`}
        </div>
      )}
      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 20 }}>
        {fmtPctRaw((plan.commission_rate ?? 0) * 100, 1)} commission per trade
      </div>
      <button
        onClick={onSelect}
        aria-label={
          isActive
            ? 'Current plan'
            : `${isFree ? 'Get started' : 'Upgrade'} — opens ${signedIn ? 'checkout' : 'the register page'}`
        }
        style={{
        width: '100%', padding: '11px 0', borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 700,
        cursor: 'pointer', border: 'none', marginBottom: 24,
        // F-123: `accent + '22'` was hex-alpha string surgery on a token (it
        // silently produced `var(--link)22` — no tint at all), and the ink was
        // a literal #fff on fills that are LIGHT in the dark theme: 1.80:1 on
        // --link, 2.04 on --warn, 2.24 on --accent. PLAN_ON_ACCENT already
        // carried the right pairing and was read one line above, unused.
        background: isActive ? `color-mix(in srgb, ${accent} 22%, var(--surface))` : accent,
        // The ACTIVE pill is a 22% tint of the plan colour, and the plan colour
        // itself as ink on that tint measured 4.14:1 (the free plan's
        // 'Current Plan'). --text-strong on the same tint: 9.6-10.2 dark,
        // 13.7-13.9 light — and the card's 2px border already carries the plan
        // colour, so nothing is lost.
        color: isActive ? 'var(--text-strong)' : onAccent, transition: 'opacity 0.15s',
      }}>
        {isActive ? 'Current Plan' : isFree ? 'Get Started' : 'Upgrade'}
      </button>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 6, marginBottom: 20 }}>
        {([
          ['Signals / day',     fmtLimit(plan.limits?.signals_per_day)],
          ['Backtests / month', fmtLimit(plan.limits?.backtests_per_month)],
          ['Live accounts',     fmtLimit(plan.limits?.live_accounts)],
          ['Strategies',        fmtLimit(plan.limits?.max_strategies)],
          ['Brokers',           fmtLimit(plan.limits?.max_brokers)],
        ] as [string, string][]).map(([label, val]) => (
          <div key={label} style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-body)'}}>
            <span style={{ color: 'var(--text-muted)' }}>{label}</span>
            <span style={{ color: 'var(--text)', fontWeight: 600 }}>{val}</span>
          </div>
        ))}
      </div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
        {plan.highlights && plan.highlights.length > 0
          ? plan.highlights.map(h => (
              <div key={h} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 'var(--fs-body)'}}>
                <span style={{ color: 'var(--gain)', fontSize: 'var(--fs-body)', flexShrink: 0 }}><Check size="1em" aria-hidden /></span>
                <span style={{ color: 'var(--text-dim)' }}>{h}</span>
              </div>
            ))
          : ALL_FEATURES.map(f => {
              const included = hasFeature(plan, f);
              return (
                <div key={f} style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 'var(--fs-body)'}}>
                  <span style={{ color: included ? 'var(--gain)' : 'var(--text-faint)', fontSize: 'var(--fs-body)', flexShrink: 0 }}>
                    {included ? <Check size="1em" aria-label="Included" /> : <X size="1em" aria-label="Not included" />}
                  </span>
                  <span style={{ color: included ? 'var(--text-dim)' : 'var(--text-faint)' }}>
                    {FEATURE_LABELS[f] ?? f}
                  </span>
                </div>
              );
            })
        }
      </div>
    </div>
  );
}

// ── Full feature comparison table ─────────────────────────────────────────────

function ComparisonTable({ plans }: { plans: PlanData[] }) {
  const LIMIT_ROWS: Array<{ label: string; key: keyof PlanLimits }> = [
    { label: 'Signals / day',     key: 'signals_per_day' },
    { label: 'Backtests / month', key: 'backtests_per_month' },
    { label: 'Live accounts',     key: 'live_accounts' },
    { label: 'Strategies',        key: 'max_strategies' },
    { label: 'Brokers',           key: 'max_brokers' },
  ];

  return (
    <div style={{ overflowX: 'auto', marginBottom: 48 }}>
      <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 'var(--fs-body)'}}>
        <thead>
          <tr>
            <th style={{ width: '20%', textAlign: 'left', padding: '12px 16px',
              color: 'var(--text-muted)', fontWeight: 600, borderBottom: '1px solid var(--border-strong)' }}>
              Feature
            </th>
            {plans.map(p => {
              const accent = PLAN_ACCENTS[p.id] ?? 'var(--text-faint)';
              return (
                <th key={p.id} style={{ textAlign: 'center', padding: '12px 8px',
                  color: accent, fontWeight: 700, borderBottom: '1px solid var(--border-strong)',
                  textTransform: 'uppercase', fontSize: 'var(--fs-label)', letterSpacing: '0.06em' }}>
                  {p.name}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          <tr>
            <td colSpan={plans.length + 1} style={{ padding: '10px 16px 4px',
              fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
              letterSpacing: '0.08em', background: 'var(--surface)' }}>
              Limits
            </td>
          </tr>
          {LIMIT_ROWS.map(({ label, key }, ri) => (
            <tr key={key} style={{ background: ri % 2 === 0 ? 'var(--raised)' : 'var(--surface)' }}>
              <td style={{ padding: '10px 16px', color: 'var(--text-dim)', borderBottom: '1px solid var(--border)' }}>
                {label}
              </td>
              {plans.map(p => (
                <td key={p.id} style={{ textAlign: 'center', padding: '10px 8px',
                  color: 'var(--text)', fontWeight: 600, borderBottom: '1px solid var(--border)' }}>
                  {fmtLimit(p.limits?.[key])}
                </td>
              ))}
            </tr>
          ))}
          <tr>
            <td colSpan={plans.length + 1} style={{ padding: '10px 16px 4px',
              fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
              letterSpacing: '0.08em', background: 'var(--surface)' }}>
              Features
            </td>
          </tr>
          {ALL_FEATURES.map((f, fi) => (
            <tr key={f} style={{ background: fi % 2 === 0 ? 'var(--raised)' : 'var(--surface)' }}>
              <td style={{ padding: '10px 16px', color: 'var(--text-dim)', borderBottom: '1px solid var(--border)' }}>
                {FEATURE_LABELS[f] ?? f}
              </td>
              {plans.map(p => {
                const included = hasFeature(p, f);
                return (
                  <td key={p.id} style={{ textAlign: 'center', padding: '10px 8px',
                    borderBottom: '1px solid var(--border)' }}>
                    <span style={{ color: included ? 'var(--gain)' : 'var(--text-faint)', fontSize: 'var(--fs-value)'}}>
                      {included ? <Check size="1em" aria-label="Included" /> : <X size="1em" aria-label="Not included" />}
                    </span>
                  </td>
                );
              })}
            </tr>
          ))}
          <tr>
            <td colSpan={plans.length + 1} style={{ padding: '10px 16px 4px',
              fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)', textTransform: 'uppercase',
              letterSpacing: '0.08em', background: 'var(--surface)' }}>
              Pricing
            </td>
          </tr>
          <tr style={{ background: 'var(--raised)' }}>
            <td style={{ padding: '10px 16px', color: 'var(--text-dim)', borderBottom: '1px solid var(--border)' }}>
              Commission rate
            </td>
            {plans.map(p => (
              <td key={p.id} style={{ textAlign: 'center', padding: '10px 8px',
                color: 'var(--text)', fontWeight: 700, borderBottom: '1px solid var(--border)' }}>
                {fmtPctRaw((p.commission_rate ?? 0) * 100, 1)}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </div>
  );
}

// ── FAQ ───────────────────────────────────────────────────────────────────────

const FAQ_FALLBACK = [
  { question: 'Can I change plans at any time?',
    answer: 'Yes. Upgrades take effect immediately. Downgrades apply at the end of your billing period.' },
  { question: 'What payment methods are accepted?',
    answer: 'We accept all major credit cards via Stripe, plus crypto payments (USDT, BTC, ETH) and Flutterwave for African markets.' },
  { question: 'Is there a free trial?',
    answer: 'The Free tier is permanently free with no credit card required. Paid plans include a 14-day money-back guarantee.' },
  { question: 'What is the commission rate?',
    answer: 'Commission is charged per executed trade as a percentage of notional value. Higher tiers have lower rates — Elite pays just 0.1%.' },
  { question: 'What does "Unlimited" mean?',
    answer: 'Enterprise and Elite plans have no hard caps on strategies, brokers, or API calls. Fair-use policy applies.' },
];

function FAQItem({ q, a }: { q: string; a: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div style={{ borderBottom: '1px solid var(--border)' }}>
      <button onClick={() => setOpen(o => !o)} style={{
        width: '100%', textAlign: 'left', background: 'none', border: 'none',
        padding: '16px 0', cursor: 'pointer', display: 'flex',
        justifyContent: 'space-between', alignItems: 'center',
      }}>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>{q}</span>
        <span style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-title)',
          transform: open ? 'rotate(45deg)' : 'none', transition: 'transform 0.2s' }}>+</span>
      </button>
      {open && (
        <p style={{ margin: '0 0 16px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.6 }}>{a}</p>
      )}
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

/** The pricing board: the catalogue and the FAQ, read once by the page for both routes. */
export function pricingBoardConfig({ plans, plansLoading, faq, annual }: {
  plans?: { plans: PlanData[] } | null;
  plansLoading: boolean;
  faq?: Array<{ question: string; answer: string }> | null;
  annual: boolean;
}): AutoBoardConfig {
  return {
    id: 'pricing',
    title: 'Plan board',
    sources: [
      {
        id: 'plans',
        label: 'Catalogue',
        endpoint: '/api/pricing/plans',
        params: { billing_cycle: annual ? 'annual' : 'monthly' },
        state: plansLoading ? 'loading' : plans ? 'ready' : 'error',
        error: plans ? null : 'the plan catalogue did not answer',
        payload: plans,
      },
      {
        id: 'faq',
        label: 'FAQ',
        endpoint: '/api/pricing/faq',
        state: faq === undefined ? 'loading' : faq ? 'ready' : 'error',
        error: faq === undefined ? null : faq ? null : 'the FAQ read did not answer — the page is showing its bundled fallback',
        payload: faq,
        note: faq === undefined ? null : faq ? null : 'bundled fallback shown on the page, not server copy',
      },
    ],
  };
}

const PricingPage: React.FC = () => {
  const navigate = useNavigate();
  const isAuth   = useStore(selectIsAuth);
  const userPlan = useStore(s => s.plan);
  const [annual, setAnnual]       = useState(false);
  const [showTable, setShowTable] = useState(false);

  const { data: plansData, isLoading } = useQuery({
    queryKey: ['pricing-plans', annual ? 'annual' : 'monthly'],
    queryFn: () =>
      pricingApi.getPlans(annual ? 'annual' : 'monthly')
        .then(r => r.data as { plans: PlanData[] })
        .catch(() =>
          api.get<{ plans: PlanData[] }>('/billing/plans').then(r => r.data)
        ),
    staleTime: 5 * 60_000,
  });

  const { data: faqData } = useQuery({
    queryKey: ['pricing-faq'],
    queryFn: () =>
      pricingApi.getFaq()
        .then(r => (r.data as { faq: Array<{ question: string; answer: string }> }).faq)
        .catch(() => null),
    staleTime: 30 * 60_000,
  });

  // The board reads the same two answers the page shows: the catalogue and the FAQ. When the FAQ
  // read fails the page renders its bundled fallback, and the board must say that, not present the
  // fallback as the server's words.
  const board = useMemo<AutoBoardConfig>(
    () => pricingBoardConfig({ plans: plansData, plansLoading: isLoading, faq: faqData, annual }),
    [plansData, isLoading, faqData, annual],
  );

  const plans    = plansData?.plans ?? [];
  const faqItems = faqData ?? FAQ_FALLBACK;

  const handleSelect = (planId: string) => {
    if (!isAuth) { navigate('/register?plan=' + planId); return; }
    if (planId === 'free') return;
    navigate('/checkout?plan=' + planId + '&billing=' + (annual ? 'annual' : 'monthly'));
  };

  const breadcrumbs = isAuth
    ? [{ label: 'Dashboard', href: '/dashboard' }, { label: 'Upgrade' }]
    : [{ label: 'Home', href: '/' }, { label: 'Pricing' }];

  return (
    <div className="page-content" style={{ maxWidth: 1300 }}>
      <PageHeader
        title="Pricing"
        subtitle="Simple, transparent pricing. No hidden fees."
        breadcrumbs={breadcrumbs}
        actions={
          isAuth ? (
            <Link to="/settings" style={{
              fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textDecoration: 'none',
              padding: '6px 14px', border: '1px solid var(--border-strong)', borderRadius: 6,
            }}>
              Account Settings
            </Link>
          ) : (
            <Link to="/login" style={{
              fontSize: 'var(--fs-body)', color: 'var(--text-dim)', textDecoration: 'none',
              padding: '6px 14px', border: '1px solid var(--border-strong)', borderRadius: 6,
            }}>
              Login
            </Link>
          )
        }
      />

      <PayloadWorkspace config={board} testId="pricing-workspace" height={250} />

      {/* Hero */}
      <div style={{ textAlign: 'center', marginBottom: 48 }}>
        <h1 style={{ margin: '0 0 12px', fontSize: 'var(--fs-display)', fontWeight: 800, color: 'var(--text-strong)' }}>
          Simple, transparent pricing
        </h1>
        <p style={{ margin: '0 0 28px', fontSize: 'var(--fs-value)', color: 'var(--text-dim)',
          maxWidth: 520, marginInline: 'auto' }}>
          From paper trading to institutional-grade execution.
        </p>
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 12,
          background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 30, padding: '6px 8px' }}>
          <button onClick={() => setAnnual(false)} aria-pressed={!annual} style={{
            padding: '6px 18px', borderRadius: 24, border: 'none', cursor: 'pointer', fontSize: 'var(--fs-body)',
            fontWeight: 600, background: !annual ? 'var(--surface-hover)' : 'transparent',
            color: !annual ? 'var(--text)' : 'var(--text-muted)',
          }}>Monthly</button>
          <button onClick={() => setAnnual(true)} aria-pressed={annual} style={{
            padding: '6px 18px', borderRadius: 24, border: 'none', cursor: 'pointer', fontSize: 'var(--fs-body)',
            fontWeight: 600, background: annual ? 'var(--surface-hover)' : 'transparent',
            color: annual ? 'var(--text)' : 'var(--text-muted)',
          }}>
            Annual
            <span style={{ marginLeft: 6, fontSize: 'var(--fs-micro)', color: 'var(--gain)', fontWeight: 700 }}>−17%</span>
          </button>
        </div>
      </div>

      {/* Plan grid */}
      {isLoading ? (
        <div style={{ textAlign: 'center', color: 'var(--text-muted)', padding: 40 }}>Loading plans…</div>
      ) : plans.length === 0 ? (
        <div style={{ textAlign: 'center', padding: '48px 0' }}>
          <div style={{ fontSize: 40, marginBottom: 12 }}><ClipboardList size="1em" aria-hidden /></div>
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-value)'}}>Plans unavailable — please try again shortly.</div>
        </div>
      ) : (
        <>
          <div style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))',
            gap: 20, marginBottom: 48, alignItems: 'start',
          }}>
            {plans.map(plan => (
              <PlanCard
                key={plan.id}
                plan={plan}
                annual={annual}
                // A stranger has no plan: `normalisePlan(undefined)` is 'free', which
                // made the free card claim "Current Plan" to someone with no account —
                // a false statement and a door that did not say it was a door.
                isActive={Boolean(isAuth) && normalisePlan(userPlan) === plan.id}
                signedIn={Boolean(isAuth)}
                onSelect={() => handleSelect(plan.id)}
              />
            ))}
          </div>

          {/* Toggle comparison table */}
          <div style={{ textAlign: 'center', marginBottom: 32 }}>
            <button onClick={() => setShowTable(t => !t)} style={{
              background: 'none', border: '1px solid var(--border-strong)', borderRadius: 8,
              color: 'var(--text-dim)', fontSize: 'var(--fs-body)', padding: '8px 20px', cursor: 'pointer',
            }}>
              {showTable ? 'Hide' : 'Show'} full feature comparison ↕
            </button>
          </div>

          {showTable && <ComparisonTable plans={plans} />}

          {/* Commission bar */}
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 16,
            padding: '32px 28px', marginBottom: 64 }}>
            <h2 style={{ margin: '0 0 20px', fontSize: 'var(--fs-head)', fontWeight: 700,
              color: 'var(--text)', textAlign: 'center' }}>
              Commission rates by plan
            </h2>
            <div style={{ display: 'flex', gap: 0, borderRadius: 8, overflow: 'hidden',
              border: '1px solid var(--border-strong)' }}>
              {plans.map((plan, i) => {
                const accent = PLAN_ACCENTS[plan.id] ?? 'var(--text-faint)';
                return (
                  <div key={plan.id} onClick={() => handleSelect(plan.id)} style={{
                    flex: 1, padding: '16px 12px', textAlign: 'center', cursor: 'pointer',
                    background: i % 2 === 0 ? 'var(--surface)' : 'var(--raised)',
                    borderRight: i < plans.length - 1 ? '1px solid var(--border-strong)' : 'none',
                  }}>
                    <div style={{ fontSize: 'var(--fs-label)', color: accent, fontWeight: 700,
                      marginBottom: 6, textTransform: 'uppercase' }}>{plan.name}</div>
                    <div style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--text-strong)' }}>
                      {(plan.commission_rate * 100).toFixed(1)}%
                    </div>
                    <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 4 }}>per trade</div>
                  </div>
                );
              })}
            </div>
          </div>
        </>
      )}

      {/* FAQ */}
      <div style={{ maxWidth: 720, margin: '0 auto 64px' }}>
        <h2 style={{ margin: '0 0 24px', fontSize: 'var(--fs-head)', fontWeight: 700,
          color: 'var(--text)', textAlign: 'center' }}>
          Frequently asked questions
        </h2>
        {faqItems.map(item => (
          <FAQItem key={item.question} q={item.question} a={item.answer} />
        ))}
      </div>

      <CrossLinkBar title="Explore" links={[
        { label: 'Dashboard',    href: '/dashboard',  icon: BarChart3, color: 'var(--link)' },
        { label: 'Affiliate',    href: '/affiliate',  icon: Handshake, color: 'var(--warn)' },
        { label: 'Docs',         href: '/docs',       icon: BookOpen, color: 'var(--text-muted)' },
        { label: 'Status',       href: '/system-status', icon: CircleDot, color: 'var(--gain)' },
        { label: 'Leaderboard',  href: '/leaderboard',icon: Trophy, color: 'var(--warn)' },
      ]} style={{ marginBottom: 32 }} />

      {/* CTA footer */}
      <div style={{ textAlign: 'center', padding: '40px 0', borderTop: '1px solid var(--border)' }}>
        <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 16 }}>
          Questions? Contact us at{' '}
          <a href="mailto:support@hopefx.io" style={{ color: 'var(--accent)', textDecoration: 'none' }}>
            support@hopefx.io
          </a>
        </p>
        <div style={{ display: 'flex', gap: 12, justifyContent: 'center', flexWrap: 'wrap' }}>
          {!isAuth && (
            <Link to="/register" style={{
              padding: '12px 32px', background: 'var(--accent)', color: 'var(--accent-ink)', border: 'none',
              borderRadius: 8, fontSize: 'var(--fs-value)', fontWeight: 700, textDecoration: 'none', display: 'inline-block',
            }}>
              Start for free
            </Link>
          )}
          <Link to={isAuth ? '/dashboard' : '/login'} style={{
            padding: '12px 32px', background: 'transparent', color: 'var(--text-dim)',
            border: '1px solid var(--border-strong)', borderRadius: 8, fontSize: 'var(--fs-value)',
            fontWeight: 600, textDecoration: 'none', display: 'inline-block',
          }}>
            {isAuth ? 'Go to Dashboard' : 'Login'}
          </Link>
        </div>
      </div>
    </div>
  );
};

export default PricingPage;

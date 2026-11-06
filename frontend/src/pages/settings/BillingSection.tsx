// settings/BillingSection.tsx — Subscription plan, billing info, transactions
import React, { useState, useEffect, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { api, pricingApi } from '../../hooks/useApi';
import type { BillingInfo } from './types';
import { Card, SectionHeader, Button, StatusBadge, Divider } from './ui';
import { extractApiError } from '../../lib/utils';
import { ErrorBanner } from '../../components/ErrorBanner';
import { Check, CreditCard } from 'lucide-react';
interface Transaction {
  id: string;
  amount: number;
  currency: string;
  description: string;
  status: string;
  created_at: string;
}

interface DisplayPlan {
  id: string;
  name: string;
  price: string;
  features: string[];
  highlight?: boolean;
}

// Backend shape from GET /api/pricing/plans (subset we render here).
interface ApiPlan {
  id: string;
  name: string;
  price_usd_monthly: number;
  badge?: string | null;
  highlights?: string[];
  features?: Record<string, boolean> | string[];
}

// Used only if /api/pricing/plans is unavailable, so the panel still renders.
const FALLBACK_PLANS: DisplayPlan[] = [
  { id: 'free',         name: 'Free',         price: '$0',      features: ['Paper trading', '5 signals/day', '3 backtests/mo', '1 strategy'] },
  { id: 'starter',      name: 'Starter',      price: '$1,800',  features: ['Live trading', '20 signals/day', '10 backtests/mo', '3 strategies'] },
  { id: 'professional', name: 'Professional', price: '$4,500',  features: ['AI charting', 'ML signals', 'Pattern recognition', 'Copy trading', 'API access'], highlight: true },
  { id: 'enterprise',   name: 'Enterprise',   price: '$7,500',  features: ['Unlimited strategies', 'News integration', 'Research tools', 'Teams', 'Market replay'] },
  { id: 'elite',        name: 'Elite',        price: '$10,000', features: ['Sub-accounts', 'Dedicated support', 'Custom development', 'White-label', '0.1% commission'] },
];

function formatPrice(usdMonthly: number): string {
  return usdMonthly === 0 ? '$0' : '$' + usdMonthly.toLocaleString();
}

const PLAN_COLORS: Record<string, string> = {
  free:         'var(--text-muted)',
  starter:      'var(--link)',
  professional: 'var(--accent)',
  pro:          'var(--accent)',  // legacy alias
  enterprise:   'var(--link)',
  elite:        'var(--warn)',
};

const BillingSection: React.FC = () => {
  const navigate = useNavigate();
  const [billing, setBilling] = useState<BillingInfo | null>(null);
  const [transactions, setTransactions] = useState<Transaction[]>([]);
  const [plans, setPlans] = useState<DisplayPlan[]>(FALLBACK_PLANS);
  const [loading, setLoading] = useState(true);
  const [txLoading, setTxLoading] = useState(true);
  // This panel is read-only, so a failed load costs no data — but it does make
  // false statements to a paying customer: "No subscription found. Choose a
  // plan" and "No transactions yet".
  const [billingErr, setBillingErr] = useState('');
  const [txErr, setTxErr] = useState('');

  const loadBilling = useCallback(() => {
    setLoading(true);
    api.get<BillingInfo>('/billing/subscription')
      .then((r) => { setBilling(r.data); setBillingErr(''); })
      .catch((err: unknown) => setBillingErr(extractApiError(err, 'Could not load your subscription')))
      .finally(() => setLoading(false));
  }, []);

  const loadTransactions = useCallback(() => {
    setTxLoading(true);
    api.get<{ transactions: Transaction[] }>('/billing/transactions')
      .then((r) => { setTransactions(r.data.transactions ?? []); setTxErr(''); })
      .catch((err: unknown) => setTxErr(extractApiError(err, 'Could not load your transaction history')))
      .finally(() => setTxLoading(false));
  }, []);

  useEffect(() => {
    loadBilling();
    loadTransactions();

    // Source live pricing from the canonical catalogue so this panel never
    // drifts from the real plan prices; fall back to a static list on error.
    pricingApi.getPlans('monthly')
      .then((r) => {
        const apiPlans: ApiPlan[] = r.data?.plans ?? [];
        if (!apiPlans.length) return;
        setPlans(apiPlans.map((p) => ({
          id: p.id,
          name: p.name,
          price: formatPrice(p.price_usd_monthly),
          highlight: Boolean(p.badge),
          features: p.highlights?.length
            ? p.highlights
            : Array.isArray(p.features)
              ? p.features
              : FALLBACK_PLANS.find((f) => f.id === p.id)?.features ?? [],
        })));
      })
      .catch((err: unknown) => console.warn('[Settings/Billing] plans:', err));
  }, [loadBilling, loadTransactions]);

  const planColor = billing ? (PLAN_COLORS[billing.plan?.toLowerCase()] ?? 'var(--link)') : 'var(--link)';

  return (
    <div>
      <SectionHeader icon={<CreditCard size={18} aria-hidden />} title="Billing & Subscription" description="Your current plan, usage, and payment history." />

      {/* Current plan */}
      <Card>
        {loading ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Loading subscription…</div>
        ) : billingErr ? (
          <div>
            <ErrorBanner message={`${billingErr}. If you have an active plan it is unaffected — this is a display problem.`} />
            <div style={{ marginTop: 'var(--space-12)' }}>
              <Button variant="secondary" onClick={loadBilling}>Retry</Button>
            </div>
          </div>
        ) : billing ? (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', marginBottom: 'var(--space-6)' }}>
                  <span style={{
                    fontSize: 'var(--fs-head)', fontWeight: 800, color: planColor,
                    textTransform: 'uppercase', letterSpacing: '0.05em',
                  }}>
                    {billing.plan}
                  </span>
                  <StatusBadge
                    status={billing.status === 'active' ? 'ok' : billing.status === 'trialing' ? 'info' : 'warning'}
                    label={billing.status}
                  />
                </div>
                {billing.renewal_date && (
                  <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
                    Renews {new Date(billing.renewal_date).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' })}
                  </div>
                )}
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-4)' }}>Wallet balance</div>
                <div style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--gain)', fontFamily: 'JetBrains Mono, monospace' }}>
                  {billing.currency} {billing.balance?.toLocaleString(undefined, { minimumFractionDigits: 2 }) ?? '0.00'}
                </div>
              </div>
            </div>

            {billing.features?.length > 0 && (
              <>
                <Divider />
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: 'var(--space-8)' }}>
                  {billing.features.map((f) => (
                    <div key={f} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
                      <Check size="1em" aria-hidden style={{ color: 'var(--gain)', verticalAlign: '-2px' }} /> {f}
                    </div>
                  ))}
                </div>
              </>
            )}

            <Divider />
            <div style={{ display: 'flex', gap: 'var(--space-10)' }}>
              <Button onClick={() => navigate('/checkout')} variant="primary">
                {billing.plan?.toLowerCase() === 'free' ? 'Upgrade plan' : 'Change plan'}
              </Button>
              <Button onClick={() => navigate('/wallet')} variant="secondary">
                Manage wallet
              </Button>
            </div>
          </>
        ) : (
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
            No subscription found.{' '}
            <button
              onClick={() => navigate('/checkout')}
              style={{ background: 'none', border: 'none', color: 'var(--link)', cursor: 'pointer', fontSize: 'var(--fs-body)', padding: 0 }}
            >
              Choose a plan →
            </button>
          </div>
        )}
      </Card>

      {/* Plan comparison */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-16)' }}>Available plans</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(120px,1fr))', gap: 'var(--space-10)' }}>
          {plans.map(({ id, name, price, features, highlight }) => (
            <div key={id} style={{
              padding: '14px', borderRadius: 10,
              border: `1px solid ${highlight ? 'var(--link)' : 'var(--border-strong)'}`,
              background: highlight ? 'var(--raised)' : 'var(--surface)',
              position: 'relative',
            }}>
              {highlight && (
                <div style={{
                  position: 'absolute', top: -10, left: '50%', transform: 'translateX(-50%)',
                  background: 'var(--link)', color: 'var(--accent-ink)', fontSize: 'var(--fs-micro)', fontWeight: 700,
                  padding: '2px 8px', borderRadius: 10, whiteSpace: 'nowrap',
                }}>
                  MOST POPULAR
                </div>
              )}
              <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-4)' }}>{name}</div>
              <div style={{ fontSize: 'var(--fs-title)', fontWeight: 800, color: PLAN_COLORS[id] ?? 'var(--text-dim)', marginBottom: 'var(--space-10)' }}>
                {price}<span style={{ fontSize: 'var(--fs-label)', fontWeight: 400, color: 'var(--text-muted)' }}>/mo</span>
              </div>
              {features.map((f) => (
                <div key={f} style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', marginBottom: 'var(--space-3)', display: 'flex', gap: 'var(--space-5)' }}>
                  <Check size="1em" aria-hidden style={{ color: 'var(--gain)', verticalAlign: '-2px' }} /> {f}
                </div>
              ))}
              <Button
                variant={highlight ? 'primary' : 'secondary'}
                size="sm"
                onClick={() => navigate('/checkout')}
                style={{ marginTop: 'var(--space-10)', width: '100%', justifyContent: 'center' }}
              >
                {billing?.plan?.toLowerCase() === id ? 'Current plan' : 'Select'}
              </Button>
            </div>
          ))}
        </div>
      </Card>

      {/* Transaction history */}
      <Card>
        <h3 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', marginTop: 0, marginBottom: 'var(--space-16)' }}>
          Transaction history
        </h3>
        {txLoading ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Loading transactions…</div>
        ) : txErr ? (
          <div>
            <ErrorBanner message={txErr} />
            <div style={{ marginTop: 'var(--space-12)' }}>
              <Button variant="secondary" onClick={loadTransactions}>Retry</Button>
            </div>
          </div>
        ) : transactions.length === 0 ? (
          <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>No transactions yet.</div>
        ) : (
          transactions.map((tx) => (
            <div key={tx.id} style={{
              display: 'flex', justifyContent: 'space-between', alignItems: 'center',
              padding: '12px 0', borderBottom: '1px solid var(--border)',
            }}>
              <div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text)', fontWeight: 500 }}>{tx.description}</div>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 'var(--space-2)' }}>
                  {new Date(tx.created_at).toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })}
                </div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: tx.amount >= 0 ? 'var(--gain)' : 'var(--loss)', fontFamily: 'JetBrains Mono, monospace' }}>
                  {tx.amount >= 0 ? '+' : ''}{tx.currency} {Math.abs(tx.amount).toFixed(2)}
                </div>
                <StatusBadge
                  status={tx.status === 'completed' ? 'ok' : tx.status === 'pending' ? 'warning' : 'error'}
                  label={tx.status}
                />
              </div>
            </div>
          ))
        )}
      </Card>
    </div>
  );
};

export default BillingSection;

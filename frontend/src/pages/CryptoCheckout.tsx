/**
 * CryptoCheckout — crypto payment flow for plan upgrades.
 *
 * Wires to:
 *   GET  /api/billing/plans                    — live plan catalogue
 *   GET  /api/payments/crypto/rates            — live USD exchange rates
 *   POST /api/payments/crypto/address          — generate deposit address
 *   GET  /api/payments/crypto/status/{id}      — real confirmation polling
 *   GET  /api/billing/payments/flutterwave/status
 *   POST /api/billing/payments/flutterwave/init
 *
 * Fixes vs previous version:
 *   - Rates response shape: backend returns { rates: { BTC: { usd_per_coin } } }
 *     — now correctly parsed instead of treating flat keys as rates.
 *   - Confirmation polling: replaced setInterval counter with real
 *     GET /api/payments/crypto/status/{id} polling every 5 s.
 *   - Plan pre-selection: reads ?plan= from URL search params. It does NOT
 *     read ?billing=: /api/billing/plans exposes price_usd_monthly and
 *     nothing else, so a billing cycle is not a choice this page can honour,
 *     and the parameter was read into a variable nothing used.
 *   - Plan list: fetched from /api/billing/plans at runtime; hardcoded
 *     constants are fallback-only while the request is in-flight.
 */

import React, { useState, useEffect, useCallback, useRef, useMemo } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import type { AutoBoardConfig } from '../hub/spatial/autoScene';
import QRCode from '../components/QRCode';
import { useRefreshPlan } from '../hooks/usePlan';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { PLAN_COLORS } from '../lib/subscription';
import { extractApiError } from '../lib/utils';
import { useDataFreshness } from '../hooks/useDataFreshness';
import { StaleDataNotice } from '../components/ui/StaleDataNotice';
import { AlertTriangle, BarChart3, Camera, Check, CheckCircle2, CreditCard, Gem, Hourglass, Settings } from 'lucide-react';
// ── Types ─────────────────────────────────────────────────────────────────────

type CryptoOption = 'BTC' | 'ETH' | 'USDT';
type USDTNetwork  = 'TRC20' | 'ERC20' | 'BEP20';
type CheckoutStep = 'select' | 'address' | 'confirming' | 'complete';

interface Plan {
  id: string;
  name: string;
  price_usd: number;
  price_usd_monthly?: number;
  features: string[];
}

interface DepositAddress {
  payment_id: string;
  address: string;
  qr_code: string;
  network: string;
  min_deposit: number;
  confirmations_required: number;
  amount_crypto: number;
  expires_at: string;
  rate_usd?: number;
}

interface PaymentStatus {
  payment_id: string;
  status: 'pending' | 'confirming' | 'complete' | 'expired' | 'failed';
  confirmations: number;
  confirmations_required: number;
  currency: string;
  amount_crypto: number;
  tx_hash?: string | null;
}
// ── Constants ─────────────────────────────────────────────────────────────────

/** Fallback plan list used only while /api/billing/plans is loading. */
/** The plan shown when neither the URL nor the catalogue names one. Declared
    separately so it is not an index into FALLBACK_PLANS, which
    noUncheckedIndexedAccess types as possibly undefined (audit #38). */
const DEFAULT_PLAN: Plan = { id: 'starter', name: 'Starter', price_usd: 1800, features: ['3 strategies', '1 broker', 'Live trading'] };

const FALLBACK_PLANS: Plan[] = [
  DEFAULT_PLAN,
  { id: 'professional', name: 'Professional', price_usd: 4500,  features: ['7 strategies', '3 brokers', 'AI signals', 'Backtesting'] },
  { id: 'enterprise',   name: 'Enterprise',   price_usd: 7500,  features: ['Unlimited strategies', 'All brokers', 'White-label'] },
  { id: 'elite',        name: 'Elite',        price_usd: 10000, features: ['Everything in Enterprise', 'Dedicated support'] },
];

/**
 * `color` is the BRAND MARK — a border, a fill, a bar. `ink` is what paints a
 * GLYPH. They are not the same value: #f7931a measures 1.92:1 as text on the
 * light card (F-122), and a brand colour is not allowed to be illegible just
 * because it is authentic. The ink token keeps the hue and moves the
 * lightness per theme/scope.
 */
const CRYPTO_META: Record<CryptoOption, { name: string; color: string; ink: string; icon: React.ReactNode; networks?: USDTNetwork[] }> = {
  BTC:  { name: 'Bitcoin',  color: '#f7931a', ink: 'var(--coin-btc)',  icon: '₿' },
  ETH:  { name: 'Ethereum', color: '#627eea', ink: 'var(--coin-eth)',  icon: 'Ξ' },
  USDT: { name: 'Tether',   color: 'var(--coin-usdt)', ink: 'var(--coin-usdt)', icon: '₮', networks: ['TRC20', 'ERC20', 'BEP20'] },
};

/** Status-poll cadence. Exported so a test advances real time by the real
  * interval rather than a guessed one that silently stops matching. */
export const POLL_INTERVAL_MS = 5000;

/**
 * Consecutive failed status polls before the page admits it has lost contact.
 *
 * Not 1: a single dropped request is normal and saying so on every blip trains
 * the customer to ignore the notice. Not 10 either — at this cadence that is
 * most of a minute of a page claiming to watch for money it cannot see.
 */
export const POLL_FAILURES_BEFORE_DEGRADED = 3;

// ── Helpers ───────────────────────────────────────────────────────────────────

const fmt = (n: number, d = 2) =>
  n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });

const fmtCrypto = (amount: number, currency: CryptoOption) => {
  const decimals = currency === 'BTC' ? 8 : currency === 'ETH' ? 6 : 2;
  return amount.toFixed(decimals) + ' ' + currency;
};

async function copyToClipboard(text: string): Promise<void> {
  if (navigator.clipboard) {
    await navigator.clipboard.writeText(text);
  } else {
    const ta = document.createElement('textarea');
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
  }
}

/**
 * Parse the rates response from /api/payments/crypto/rates.
 * Backend returns: { rates: { BTC: { usd_per_coin: N }, ETH: { usd_per_coin: N }, ... } }
 * or flat: { BTC: N, ETH: N, ... }
 */
function parseRates(data: unknown): Record<CryptoOption, number> {
  const d = data as Record<string, unknown>;
  // Nested shape: { rates: { BTC: { usd_per_coin: N } } }
  if (d.rates && typeof d.rates === 'object') {
    const r = d.rates as Record<string, { usd_per_coin?: number } | number>;
    const get = (k: string): number => {
      const v = r[k];
      if (typeof v === 'number') return v;
      if (v && typeof v === 'object' && 'usd_per_coin' in v) return (v as { usd_per_coin: number }).usd_per_coin;
      return 0;
    };
    return { BTC: get('BTC'), ETH: get('ETH'), USDT: get('USDT') || 1 };
  }
  // Flat shape: { BTC: N, ETH: N, USDT: N }
  const get = (k: string): number => {
    const v = d[k] ?? d[k.toLowerCase()];
    return typeof v === 'number' ? v : 0;
  };
  return { BTC: get('BTC'), ETH: get('ETH'), USDT: get('USDT') || 1 };
}
// ── Sub-components ────────────────────────────────────────────────────────────

const PlanCard: React.FC<{ plan: Plan; selected: boolean; onSelect: () => void }> = ({
  plan, selected, onSelect,
}) => {
  const accent = PLAN_COLORS[plan.id as keyof typeof PLAN_COLORS] ?? 'var(--text-faint)';
  return (
    <div onClick={onSelect} style={{
      background: selected ? 'var(--accent-soft)' : 'var(--raised)',
      border: '2px solid ' + (selected ? accent : 'var(--border-strong)'),
      borderRadius: 12, padding: '16px 14px', cursor: 'pointer',
      transition: 'border-color 0.15s, background 0.15s',
    }}>
      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: accent,
        textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 4 }}>
        {plan.name}
      </div>
      <div style={{ fontSize: 'var(--fs-head)', fontWeight: 800, color: 'var(--text-strong)', marginBottom: 8 }}>
        ${plan.price_usd.toLocaleString()}
        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', fontWeight: 400 }}>/mo</span>
      </div>
      <ul style={{ margin: 0, padding: '0 0 0 14px', fontSize: 'var(--fs-body)', color: 'var(--text-dim)', lineHeight: 1.7 }}>
        {plan.features.slice(0, 3).map(f => <li key={f}>{f}</li>)}
      </ul>
      {selected && (
        <div style={{ marginTop: 8, fontSize: 'var(--fs-label)', fontWeight: 700, color: accent }}><Check size="1em" aria-hidden /> Selected</div>
      )}
    </div>
  );
};

const CryptoButton: React.FC<{ currency: CryptoOption; selected: boolean; onSelect: () => void }> = ({
  currency, selected, onSelect,
}) => {
  const meta = CRYPTO_META[currency];
  return (
    <button onClick={onSelect} style={{
      display: 'flex', alignItems: 'center', gap: 10, padding: '12px 16px',
      border: '2px solid ' + (selected ? meta.color : 'var(--border-strong)'),
      background: selected ? meta.color + '18' : 'var(--raised)',
      borderRadius: 10, cursor: 'pointer', flex: 1, minWidth: 100,
    }}>
      <span style={{ fontSize: 'var(--fs-head)', color: meta.ink }}>{meta.icon}</span>
      <div style={{ textAlign: 'left' }}>
        <div style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>{meta.name}</div>
        <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>{currency}</div>
      </div>
    </button>
  );
};

/** Countdown timer that re-renders every second. */
const ExpiryCountdown: React.FC<{ expiresAt: string }> = ({ expiresAt }) => {
  const [remaining, setRemaining] = useState(0);
  useEffect(() => {
    const tick = () => {
      const ms = new Date(expiresAt).getTime() - Date.now();
      setRemaining(Math.max(0, Math.floor(ms / 1000)));
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => clearInterval(id);
  }, [expiresAt]);
  const mins = Math.floor(remaining / 60);
  const secs = remaining % 60;
  const urgent = remaining < 300;
  return (
    <span style={{ color: urgent ? 'var(--loss)' : 'var(--text-strong)', fontWeight: 700 }}>
      {mins}:{secs.toString().padStart(2, '0')}
    </span>
  );
};
// ── Main component ────────────────────────────────────────────────────────────

/** The checkout board: the catalogue, the rates and the provider answer — all three real reads. */
export function checkoutBoardConfig({ catalogue, catalogueLoading, catalogueError, rates, ratesError, flutterwave, flutterwaveError }: {
  catalogue: unknown;
  catalogueLoading: boolean;
  catalogueError: string | null;
  rates: unknown;
  ratesError: string | null;
  flutterwave: unknown;
  flutterwaveError: string | null;
}): AutoBoardConfig {
  return {
    id: 'checkout',
    title: 'Checkout board',
    sources: [
      {
        id: 'catalogue',
        label: 'Catalogue',
        endpoint: '/api/billing/plans',
        state: catalogueLoading ? 'loading' : catalogueError ? 'error' : catalogue ? 'ready' : 'loading',
        error: catalogueError,
        payload: catalogue,
        note: catalogueError ? 'the page is quoting its compiled-in fallback, not this catalogue' : null,
      },
      {
        id: 'rates',
        label: 'Crypto rates',
        endpoint: '/api/payments/crypto/rates',
        state: ratesError ? 'error' : rates ? 'ready' : 'loading',
        error: ratesError,
        payload: rates,
      },
      {
        id: 'provider',
        label: 'Card provider',
        endpoint: '/api/billing/payments/flutterwave/status',
        state: flutterwaveError ? 'error' : flutterwave ? 'ready' : 'loading',
        error: flutterwaveError,
        payload: flutterwave,
      },
    ],
  };
}

const CryptoCheckout: React.FC = () => {
  const refreshPlan   = useRefreshPlan();
  const [searchParams] = useSearchParams();

  // URL params: ?plan=starter&billing=monthly
  const urlPlanId  = searchParams.get('plan') ?? '';

  const [plans, setPlans]                   = useState<Plan[]>(FALLBACK_PLANS);
  const [plansLoading, setPlansLoading]     = useState(true);
  const [catalogueErr, setCatalogueErr]     = useState('');
  const [step, setStep]                     = useState<CheckoutStep>('select');
  const [selectedPlan, setSelectedPlan]     = useState<Plan>(
    FALLBACK_PLANS.find(p => p.id === urlPlanId) ?? DEFAULT_PLAN
  );
  const [selectedCrypto, setSelectedCrypto] = useState<CryptoOption>('BTC');
  const [usdtNetwork, setUsdtNetwork]       = useState<USDTNetwork>('TRC20');
  const [depositInfo, setDepositInfo]       = useState<DepositAddress | null>(null);
  const [loadingAddress, setLoadingAddress] = useState(false);
  const [addressError, setAddressError]     = useState<string | null>(null);
  const [copied, setCopied]                 = useState(false);
  const [paymentStatus, setPaymentStatus]   = useState<PaymentStatus | null>(null);
  // The status poll may fail without the payment failing, so it degrades
  // rather than stopping — but it must say so. See POLL_FAILURES_BEFORE_DEGRADED.
  const statusFreshness = useDataFreshness('payment status');
  const pollFailures = useRef(0);
  const [liveRates, setLiveRates]           = useState<Record<CryptoOption, number>>({ BTC: 0, ETH: 0, USDT: 1 });
  const [ratesErr, setRatesErr]             = useState<string | null>(null);
  // The three answers exactly as the server sent them. The board reads these, not the derived
  // numbers, so a fallback price or an unparsed rate can never be presented as a measured one.
  const [catalogue, setCatalogue]           = useState<unknown>(null);
  const [ratesAnswer, setRatesAnswer]       = useState<unknown>(null);
  const [flutterwave, setFlutterwave]       = useState<unknown>(null);
  const [flutterwaveErr, setFlutterwaveErr] = useState<string | null>(null);
  const [flwLoading, setFlwLoading]         = useState(false);
  const [flwEnabled, setFlwEnabled]         = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Fetch live plans from API
  useEffect(() => {
    api.get<{ plans: Array<{ id: string; name: string; price_usd_monthly: number; highlights?: string[]; features?: string[] }> }>('/billing/plans')
      .then(r => {
        setCatalogue(r.data ?? null);
        const fetched: Plan[] = (r.data.plans ?? []).map(p => ({
          id: p.id,
          name: p.name,
          price_usd: p.price_usd_monthly ?? 0,
          features: p.highlights ?? p.features ?? [],
        })).filter(p => p.id !== 'free');
        if (fetched.length > 0) {
          setPlans(fetched);
          // Re-apply URL plan selection against live data
          const match = fetched.find(p => p.id === urlPlanId);
          if (match) setSelectedPlan(match);
          else if (fetched[0]) setSelectedPlan(fetched[0]);
        }
      })
      .catch(() => {
        // Keep FALLBACK_PLANS so the page still renders, but say so: these are
        // a compiled-in copy of the price table (audit #59) and the amount
        // actually charged is resolved server-side from the live catalogue. A
        // silent fallback can quote a customer a price we will not charge them.
        setCatalogueErr(
          'Live pricing is unavailable, so the prices below may be out of date. '
          + 'The amount charged is always the current published price — please '
          + 'reload before paying.',
        );
        const match = FALLBACK_PLANS.find(p => p.id === urlPlanId);
        if (match) setSelectedPlan(match);
      })
      .finally(() => setPlansLoading(false));
  }, [urlPlanId]);

  // Fetch live rates + Flutterwave status + geo
  useEffect(() => {
    api.get('/payments/crypto/rates')
      .then(r => { setRatesAnswer(r.data ?? null); setLiveRates(parseRates(r.data)); })
      .catch(() => setRatesErr('Live rates unavailable — crypto amounts cannot be calculated.'));

    api.get<{ enabled: boolean }>('/billing/payments/flutterwave/status')
      .then(r => { setFlutterwave(r.data ?? null); setFlwEnabled(r.data.enabled); })
      .catch((err: unknown) => setFlutterwaveErr(extractApiError(err, 'the payment-provider read did not answer')));

    // Flutterwave used to be offered based on a call to ipapi.co, which sent the
    // customer's IP to a third party on checkout mount, with no consent, purely
    // to pick a button. Our own backend already knows the request IP; until it
    // exposes a region hint, offer the provider whenever it is enabled.
  }, []);

  // Cleanup polling on unmount
  useEffect(() => () => { if (pollRef.current) clearInterval(pollRef.current); }, []);

  const fetchDepositAddress = useCallback(async () => {
    setLoadingAddress(true);
    setAddressError(null);
    try {
      const network = selectedCrypto === 'USDT' ? usdtNetwork : undefined;
      // The price is derived from plan_id server-side and the payer comes from
      // the session. Sending either meant the client set its own price.
      const res = await api.post<DepositAddress>('/payments/crypto/address', {
        currency: selectedCrypto,
        network,
        plan_id: selectedPlan.id,
      });
      setDepositInfo(res.data);
      setStep('address');
    } catch (err) {
      setAddressError(extractApiError(err, 'Failed to generate deposit address. Please try again.'));
    } finally {
      setLoadingAddress(false);
    }
  }, [selectedCrypto, usdtNetwork, selectedPlan]);

  /** Start real polling against GET /api/payments/crypto/status/{id} */
  const startPolling = useCallback((paymentId: string) => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(async () => {
      try {
        const res = await api.get<PaymentStatus>('/payments/crypto/status/' + paymentId);
        pollFailures.current = 0;
        statusFreshness.markOk();
        setPaymentStatus(res.data);
        if (res.data.status === 'complete') {
          clearInterval(pollRef.current!);
          pollRef.current = null;
          setStep('complete');
          // Re-read the plan so the new tier is live immediately. Without this
          // the success screen says the subscription is active while every gated
          // feature stays locked until a hard reload.
          void refreshPlan();
        } else if (res.data.status === 'expired' || res.data.status === 'failed') {
          clearInterval(pollRef.current!);
          pollRef.current = null;
          setAddressError('Payment ' + res.data.status + '. Please start a new checkout.');
          setStep('select');
        }
      } catch {
        // Keep polling — a failed status read is not a failed payment, and the
        // customer may already have sent funds. But do not keep the failure to
        // ourselves: this screen states a confirmation count and the sentence
        // "This page polls automatically every N seconds", and neither is true
        // once the endpoint has stopped answering. Silently substituting the
        // last known state is the F1-01 defect (see hooks/useDataFreshness).
        pollFailures.current += 1;
        if (pollFailures.current >= POLL_FAILURES_BEFORE_DEGRADED) {
          statusFreshness.markFailed('payment status');
        }
      }
    }, POLL_INTERVAL_MS);
  }, [refreshPlan, statusFreshness]);

  const handleConfirmSent = () => {
    if (!depositInfo) return;
    setStep('confirming');
    setPaymentStatus(null);
    startPolling(depositInfo.payment_id);
  };

  const handleFlutterwavePay = async () => {
    setFlwLoading(true);
    try {
      const res = await api.post<{ payment_link: string }>('/billing/payments/flutterwave/init', {
        amount: selectedPlan.price_usd, currency: 'USD', plan: selectedPlan.id,
      });
      window.location.href = res.data.payment_link;
    } catch (err) {
      alert(extractApiError(err, 'Flutterwave payment init failed. Please try crypto payment.'));
    } finally {
      setFlwLoading(false);
    }
  };

  const copyAddress = async () => {
    if (!depositInfo) return;
    await copyToClipboard(depositInfo.address);
    setCopied(true);
    setTimeout(() => setCopied(false), 2500);
  };

  const meta = CRYPTO_META[selectedCrypto];
  const cryptoAmount = liveRates[selectedCrypto] > 0
    ? selectedPlan.price_usd / liveRates[selectedCrypto]
    : null;

  const breadcrumbs = [
    { label: 'Dashboard', href: '/dashboard' },
    { label: 'Upgrade', href: '/upgrade' },
    { label: 'Checkout' },
  ];
  const board = useMemo<AutoBoardConfig>(
    () => checkoutBoardConfig({
      catalogue, catalogueLoading: plansLoading, catalogueError: catalogueErr,
      rates: ratesAnswer, ratesError: ratesErr,
      flutterwave, flutterwaveError: flutterwaveErr,
    }),
    [catalogue, plansLoading, catalogueErr, ratesAnswer, ratesErr, flutterwave, flutterwaveErr],
  );

  // ── Step: Select ───────────────────────────────────────────────────────────
  if (step === 'select') {
  return (
      <PageShell reads={false} title="Crypto Checkout" subtitle="Pay with Bitcoin, Ethereum, or USDT — no card required."
          breadcrumbs={breadcrumbs}
          actions={
            // F-35: the door names the page it opens. /upgrade and /pricing are the
            // same catalogue, so the label says pricing rather than "all plans".
            // /upgrade and /pricing render the same catalogue; pointing at /pricing
            // makes the label name the page it opens.
            <Link to="/pricing" style={st.headerLink}>← Pricing &amp; plans</Link>
          }
      >

        <PayloadWorkspace config={board} testId="checkout-workspace" height={240} />

        {catalogueErr && <div style={st.warnBox} role="alert">{catalogueErr}</div>}
        {ratesErr && <div style={st.warnBox}>{ratesErr}</div>}
        {addressError && <div style={st.errorBox}>{addressError}</div>}

        <section style={st.section}>
          <h2 style={st.sectionTitle}>1. Choose a plan</h2>
          {plansLoading ? (
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>Loading plans…</div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 12 }}>
              {plans.map(p => (
                <PlanCard key={p.id} plan={p} selected={selectedPlan.id === p.id}
                  onSelect={() => setSelectedPlan(p)} />
              ))}
            </div>
          )}
        </section>

        <section style={st.section}>
          <h2 style={st.sectionTitle}>2. Choose cryptocurrency</h2>
          <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
            {(Object.keys(CRYPTO_META) as CryptoOption[]).map(c => (
              <CryptoButton key={c} currency={c} selected={selectedCrypto === c}
                onSelect={() => setSelectedCrypto(c)} />
            ))}
          </div>
          {selectedCrypto === 'USDT' && (
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
              <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Network:</span>
              {(['TRC20', 'ERC20', 'BEP20'] as USDTNetwork[]).map(n => (
                <button key={n} onClick={() => setUsdtNetwork(n)} style={{
                  padding: '5px 14px', borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer',
                  background: usdtNetwork === n ? 'color-mix(in srgb, var(--coin-usdt) 13%, var(--surface))' : 'transparent',
                  border: '1px solid ' + (usdtNetwork === n ? 'var(--coin-usdt)' : 'var(--border-strong)'),
                  color: usdtNetwork === n ? 'var(--coin-usdt)' : 'var(--text-dim)',
                }}>{n}</button>
              ))}
            </div>
          )}
        </section>

        {flwEnabled && (
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
            padding: '20px 24px', marginBottom: 20 }}>
            <div style={{ fontWeight: 600, color: 'var(--text-strong)', marginBottom: 6 }}>Pay with Flutterwave</div>
            <p style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', margin: '0 0 12px' }}>
              Recommended for West &amp; Central Africa — card, bank transfer, mobile money.
            </p>
            <button onClick={handleFlutterwavePay} disabled={flwLoading} style={{
              ...st.proceedBtn, background: '#f5a623', opacity: flwLoading ? 0.7 : 1,
            }}>
              {flwLoading ? 'Redirecting…' : 'Pay $' + selectedPlan.price_usd.toLocaleString() + ' with Flutterwave →'}
            </button>
          </div>
        )}

        <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
          padding: '16px 20px', display: 'flex', alignItems: 'center',
          justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{selectedPlan.name}</span>
            <span style={{ color: 'var(--text-muted)' }}> — ${selectedPlan.price_usd.toLocaleString()}/mo</span>
            {cryptoAmount !== null && (
              <span style={{ color: 'var(--text-dim)', fontSize: 'var(--fs-body)'}}>
                {' '}≈ {fmtCrypto(cryptoAmount, selectedCrypto)}
              </span>
            )}
          </div>
          <button onClick={fetchDepositAddress} disabled={loadingAddress} style={{
            ...st.proceedBtn, opacity: loadingAddress ? 0.7 : 1,
          }}>
            {loadingAddress ? 'Generating address…' : 'Pay with ' + meta.name + ' →'}
          </button>
        </div>

        <CrossLinkBar title="Related" style={{ marginTop: 24 }} links={[
          { label: 'Wallet', icon: CreditCard,       href: '/wallet',   color: 'var(--focus)' },
          { label: 'Pricing', icon: Gem,      href: '/pricing',  color: 'var(--ai-model)' },
          { label: 'Settings', icon: Settings,    href: '/settings', color: 'var(--gain)' },
          { label: 'Dashboard', icon: BarChart3,   href: '/dashboard',color: 'var(--warn)' },
        ]}/>
      </PageShell>
    );
  }

  // ── Step: Address ───────────────────────────────────────────────────────────
  if (step === 'address' && depositInfo) {
    return (
      <PageShell reads={false} title="Send Payment" breadcrumbs={breadcrumbs}
          actions={<button onClick={() => setStep('select')} style={st.backBtn}>← Back</button>}
      >

        <div style={st.card}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 16, marginBottom: 20 }}>
            <span style={{ color: meta.ink, fontSize: 'var(--fs-display-sm)' }}>{meta.icon}</span>
            <div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>Send exactly</div>
              <div style={{ fontSize: 'var(--fs-hero)', fontWeight: 800, color: 'var(--text-strong)' }}>
                {fmtCrypto(depositInfo.amount_crypto, selectedCrypto)}
              </div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
                ≈ ${fmt(selectedPlan.price_usd)} · {depositInfo.network.toUpperCase()} network
              </div>
            </div>
          </div>

          {/* QR code — generated locally. This encodes the deposit address, so
              it must never be built by a third-party image service: whoever
              controls that response controls where the funds go. */}
          <div style={{ display: 'flex', justifyContent: 'center', margin: '16px 0' }}>
            <QRCode
              value={depositInfo.address}
              size={180}
              alt={`Payment QR code for ${selectedCrypto} deposit address ${depositInfo.address}`}
              fallback={
                <div style={{ width: 180, height: 180, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                  borderRadius: 8, display: 'flex', flexDirection: 'column', alignItems: 'center',
                  justifyContent: 'center', gap: 8 }}>
                  <span style={{ fontSize: 32 }}><Camera size="1em" aria-hidden /></span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textAlign: 'center', padding: '0 12px' }}>
                    QR unavailable — copy address below
                  </div>
                </div>
              }
            />
          </div>

          {/* Address */}
          <div style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 8,
            padding: '12px 14px', marginBottom: 14 }}>
            <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginBottom: 6 }}>Deposit address</div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <code style={{ flex: 1, fontSize: 'var(--fs-body)', color: 'var(--text-dim)', wordBreak: 'break-all',
                lineHeight: 1.5 }}>{depositInfo.address}</code>
              <button onClick={copyAddress} style={{ ...st.copyBtn, flexShrink: 0 }}>
                {copied ? <><CheckCircle2 size="1em" aria-hidden="true" /> Copied</> : 'Copy'}
              </button>
            </div>
          </div>

          <div style={{ background: 'color-mix(in srgb, var(--warn) 12%, var(--surface))', border: '1px solid var(--warn)', borderRadius: 8,
            padding: '10px 14px', fontSize: 'var(--fs-body)', color: 'var(--warn)', marginBottom: 14 }}>
            <AlertTriangle size="1em" aria-hidden /> Send only <strong>{selectedCrypto}</strong> on the{' '}
            <strong>{depositInfo.network.toUpperCase()}</strong> network.
            Sending a different asset will result in permanent loss.
          </div>

          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-body)',
            color: 'var(--text-muted)', marginBottom: 20 }}>
            <span>Confirmations required: <strong style={{ color: 'var(--text-strong)' }}>{depositInfo.confirmations_required}</strong></span>
            <span>Expires in: <ExpiryCountdown expiresAt={depositInfo.expires_at} /></span>
          </div>

          <button onClick={handleConfirmSent} style={st.proceedBtn}>
            I've sent the payment →
          </button>
        </div>
      </PageShell>
    );
  }

  // ── Step: Confirming ────────────────────────────────────────────────────────
  if (step === 'confirming' && depositInfo) {
    const required = depositInfo.confirmations_required;
    const confirmed = paymentStatus?.confirmations ?? 0;
    const pct = Math.min(100, required > 0 ? (confirmed / required) * 100 : 0);
    return (
      <PageShell reads={false} title="Confirming Payment" breadcrumbs={breadcrumbs}
      >

        <StaleDataNotice
          failed={statusFreshness.failed}
          what="payment status"
          className="mb-4"
        />
        <div style={{ ...st.card, textAlign: 'center', padding: '40px 32px' }}>
          <div style={{ fontSize: 48, marginBottom: 16 }}><Hourglass size="1em" aria-hidden /></div>
          <div style={{ fontSize: 'var(--fs-title)', fontWeight: 600, color: 'var(--text-strong)', marginBottom: 8 }}>
            Waiting for blockchain confirmations
          </div>
          <div style={{ color: 'var(--text-muted)', marginBottom: 24 }}>
            {confirmed} / {required} confirmations
            {paymentStatus?.tx_hash && (
              <div style={{ fontSize: 'var(--fs-body)', marginTop: 6, wordBreak: 'break-all' }}>
                TX: {paymentStatus.tx_hash}
              </div>
            )}
          </div>
          <div style={{ width: '100%', height: 8, background: 'var(--raised)', borderRadius: 4,
            overflow: 'hidden', marginBottom: 16 }}>
            <div style={{ height: '100%', borderRadius: 4, background: meta.color,
              width: pct + '%', transition: 'width 0.5s ease' }} />
          </div>
          <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
            This typically takes {selectedCrypto === 'BTC' ? '30–60 minutes' : '2–5 minutes'}.
            {/* Only claim the poll is working while it is. Saying "polls
                automatically" under a dead connection is the sentence that made
                this screen indistinguishable from a healthy one. */}
            {statusFreshness.failed
              ? ' Still retrying every ' + POLL_INTERVAL_MS / 1000 + ' seconds — the count above is the last one we could read.'
              : ' This page polls automatically every ' + POLL_INTERVAL_MS / 1000 + ' seconds.'}
          </div>
        </div>
      </PageShell>
    );
  }

  // ── Step: Complete ──────────────────────────────────────────────────────────
  if (step === 'complete') {
    return (
      <PageShell reads={false} title="Payment Confirmed" breadcrumbs={breadcrumbs}
      >

        <div style={{ ...st.card, textAlign: 'center', padding: '48px 32px' }}>
          <div style={{ fontSize: 56, marginBottom: 16 }}><CheckCircle2 size="1em" aria-hidden /></div>
          <h2 style={{ fontSize: 'var(--fs-head)', fontWeight: 700, color: 'var(--text-strong)', marginBottom: 8 }}>
            Payment confirmed!
          </h2>
          <p style={{ color: 'var(--text-dim)', marginBottom: 28 }}>
            Your <strong style={{ color: 'var(--text-strong)' }}>{selectedPlan.name}</strong> subscription is now active.
          </p>
          <div style={{ display: 'flex', gap: 12, justifyContent: 'center', flexWrap: 'wrap' }}>
            <Link to="/dashboard" style={{ ...st.proceedBtn, textDecoration: 'none', display: 'inline-block' }}>
              Go to Dashboard →
            </Link>
            <Link to="/settings" style={{ ...st.proceedBtn, background: 'var(--surface-hover)',
              textDecoration: 'none', display: 'inline-block' }}>
              Account Settings
            </Link>
          </div>
        </div>
      </PageShell>
    );
  }

  // Fallback: step='address' or 'confirming' but depositInfo not yet set
  // (can occur during the React batch-render between setDepositInfo + setStep)
  return (
    <PageShell reads={false}
        title={step === 'confirming' ? 'Confirming Payment' : 'Send Payment'}
        breadcrumbs={breadcrumbs}
        actions={
          <button onClick={() => { setStep('select'); setAddressError(null); }} style={st.backBtn}>
            ← Back
          </button>
        }
    >

      <div style={{ ...st.card, textAlign: 'center', padding: '40px 32px' }}>
        {addressError ? (
          <>
            <div style={{ fontSize: 32, marginBottom: 12 }}><AlertTriangle size="1em" aria-hidden /></div>
            <div style={{ fontSize: 'var(--fs-value)', fontWeight: 600, color: 'var(--loss)', marginBottom: 8 }}>
              Failed to generate deposit address
            </div>
            <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 20 }}>{addressError}</div>
            <button
              onClick={() => { setAddressError(null); setStep('select'); }}
              style={st.backBtn}
            >
              ← Back to Plan Selection
            </button>
          </>
        ) : (
          <>
            <div style={{
              width: 36, height: 36,
              border: '3px solid var(--border)', borderTopColor: 'var(--link)',
              borderRadius: '50%', animation: 'spin 0.7s linear infinite',
              margin: '0 auto 16px',
            }} />
            <style>{`@keyframes spin { to { transform: rotate(360deg); } }`}</style>
            <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)'}}>
              {loadingAddress ? 'Generating deposit address…' : 'Loading payment details…'}
            </div>
          </>
        )}
      </div>
    </PageShell>
  );
};

// ── Styles ────────────────────────────────────────────────────────────────────

const st: Record<string, React.CSSProperties> = {
  page:       { maxWidth: 800, margin: '0 auto', padding: '24px 16px', color: 'var(--text-strong)' },
  section:    { marginBottom: 28 },
  sectionTitle: { fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)', margin: '0 0 12px' },
  card:       { background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 24, marginBottom: 16 },
  proceedBtn: { padding: '12px 24px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
    borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' },
  backBtn:    { background: 'none', border: '1px solid var(--border-strong)', borderRadius: 6,
    color: 'var(--text-dim)', fontSize: 'var(--fs-body)', padding: '6px 14px', cursor: 'pointer' },
  copyBtn:    { background: 'var(--surface-hover)', border: 'none', borderRadius: 6,
    color: 'var(--text)', fontSize: 'var(--fs-body)', padding: '5px 12px', cursor: 'pointer' },
  headerLink: { fontSize: 'var(--fs-body)', color: 'var(--text-muted)', textDecoration: 'none',
    padding: '6px 14px', border: '1px solid var(--border-strong)', borderRadius: 6 },
  warnBox:    { background: 'color-mix(in srgb, var(--warn) 12%, var(--surface))', border: '1px solid var(--warn)', borderRadius: 8,
    padding: '10px 14px', color: 'var(--warn)', fontSize: 'var(--fs-body)', marginBottom: 16 },
  errorBox:   { background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8,
    padding: '10px 14px', color: 'var(--loss)', fontSize: 'var(--fs-body)', marginBottom: 16 },
};

export default CryptoCheckout;

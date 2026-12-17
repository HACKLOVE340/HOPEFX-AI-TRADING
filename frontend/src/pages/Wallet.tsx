/**
 * Wallet & Payments — balance overview, transaction history, subscriptions,
 * and saved payment methods.
 *
 * Mobile-first: balance card stacks on xs, tabs scroll horizontally,
 * transaction rows wrap gracefully on small screens.
 *
 * Wires to: GET  /api/billing/balance
 *           GET  /api/billing/transactions
 *           GET  /api/billing/subscription
 *           GET  /api/billing/payment-methods
 *           POST /api/payments/deposit
 *           POST /api/payments/withdraw
 */

import { describeWalletBalance, formatUsd, type BalancePayload } from '../lib/walletBalance';
import React, { useState, useEffect, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../hooks/useApi';
import { PageShell } from '../components/system/PageShell';
import { RelatedPages } from '../components';
import { ArrowDownToLine, ArrowUpFromLine, BarChart3, Briefcase, Check, ClipboardList, CreditCard, Handshake, IdCard, Receipt, RefreshCw, Send, Settings, ShieldCheck, Star, Wallet as WalletIcon, Zap } from 'lucide-react';
import { MetricCard } from '../components/MetricCard';
import { EmptyState } from '../components/EmptyState';
import { ErrorBanner } from '../components/ErrorBanner';
import { CrossLinkBar } from '../components/CrossLinkBar';
import { Spinner } from '../components/Spinner';
import { DataAge } from '../components/ui/DataAge';
import { extractApiError, fmtPnl, describeSubmitFailure } from '../lib/utils';
import { useConfirm } from '../components/ConfirmDialog';



// ── Types ─────────────────────────────────────────────────────────────────────

interface Transaction {
  id: number;
  type: 'deposit' | 'withdrawal' | 'subscription' | 'copy_fee' | 'refund';
  amount: number;
  status: 'completed' | 'pending' | 'failed';
  date: string;
  method: string;
}

interface Subscription {
  tier: string;
  status: string;
  renewal_date: string | null;
  price_monthly: number | null;
  /**
   * Optional because the API omits it for some tiers. It was declared as a
   * required `string[]`, so `subscription.features.length` type-checked and
   * crashed the Subscription tab at runtime — the audit's root cause: `strict`
   * can only enforce what the types claim.
   */
  features?: string[];
}

interface PaymentMethod {
  id: string;
  brand: string;
  last4: string;
  exp_month: number;
  exp_year: number;
  is_default: boolean;
}

const TYPE_ICON: Record<string, React.ReactNode> = {
  deposit: '↓', withdrawal: '↑', subscription: <RefreshCw size="1em" aria-hidden="true" />, copy_fee: <BarChart3 size="1em" aria-hidden="true" />, refund: '↩',
};
const TYPE_COLOR: Record<string, string> = {
  deposit: 'var(--gain)', withdrawal: 'var(--loss)', subscription: 'var(--text-dim)',
  copy_fee: 'var(--warn)', refund: 'var(--link)',
};
const STATUS_COLOR: Record<string, string> = {
  completed: 'var(--gain)', pending: 'var(--warn)', failed: 'var(--loss)',
};

type WalletTab = 'overview' | 'transactions' | 'subscriptions' | 'payment-methods';

// ── Sub-components ────────────────────────────────────────────────────────────

/**
 * Attaching a card, on this page.
 *
 * The old control was a `<Link to="/settings?tab=billing">` labelled "Add Payment
 * Method": a click left the wallet to reach a form somewhere else, and the label
 * never said so. The owner's standard for every page is that it acts where it
 * stands, so the door is now a panel that opens here.
 *
 * What it does is measured, not assumed. It asks the server for the Stripe
 * configuration and renders whichever answer is true:
 *
 *   * the deployment has no Stripe keys — the endpoint refuses and the panel
 *     prints the refusal, stating that nothing was charged and no card stored;
 *   * Stripe is configured — the panel accepts the `pm_…` token a Stripe
 *     session creates and posts it to the attach endpoint this app already
 *     serves. Card entry itself is not mounted here: this build loads no
 *     third-party scripts, because production's CSP is `script-src 'self'` and
 *     loosening it to host Stripe.js would weaken a control the app guards.
 *     Saying that plainly is the honest half — a card form that pretended to
 *     work would be the dead control this programme exists to remove.
 */
const AddPaymentMethodPanel: React.FC<{ onAttached: () => void }> = ({ onAttached }) => {
  const [phase, setPhase] = useState<'checking' | 'ready' | 'blocked'>('checking');
  const [mode, setMode] = useState('');
  const [reason, setReason] = useState('');
  const [token, setToken] = useState('');
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState('');
  const [attached, setAttached] = useState(false);

  useEffect(() => {
    let live = true;
    api.get<{ mode?: string; publishable_key?: string }>('/billing/stripe/config')
      .then(r => {
        if (!live) return;
        setMode(String(r.data?.mode ?? 'unknown'));
        setPhase('ready');
      })
      .catch(e => {
        if (!live) return;
        setReason(extractApiError(e, 'The server refused the configuration read.'));
        setPhase('blocked');
      });
    return () => { live = false; };
  }, []);

  const attach = async () => {
    const id = token.trim();
    if (!id.startsWith('pm_')) {
      setAttached(false);
      setAnswer('A card token begins with pm_ — the card itself is tokenised by Stripe, never posted to this server.');
      return;
    }
    setBusy(true); setAnswer('');
    try {
      await api.post('/billing/payment-methods', { payment_method_id: id });
      setAttached(true);
      setToken('');
      setAnswer('Stripe attached the card. The list above re-read from the server.');
      onAttached();
    } catch (e) {
      setAttached(false);
      setAnswer(extractApiError(e, 'The server refused the card.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div id="wallet-add-card" className="mt-grid border border-terminal-border rounded-xl p-card bg-terminal-surface">
      {phase === 'checking' && (
        <p className="m-0 text-body text-[var(--text-dim)]">Asking the server whether this deployment can attach a card…</p>
      )}

      {phase === 'blocked' && (
        <>
          <p className="m-0 text-body font-semibold text-[var(--text-strong)]">No card can be attached on this deployment</p>
          <p className="mt-s2 mb-0 text-body text-[var(--text-dim)]">
            The server answered the Stripe configuration read with a refusal: {reason} Nothing was charged and no
            card was stored.
          </p>
        </>
      )}

      {phase === 'ready' && (
        <>
          <p className="m-0 text-body font-semibold text-[var(--text-strong)]">
            Attach a card (Stripe {mode} mode)
          </p>
          <p className="mt-s2 mb-0 text-body text-[var(--text-dim)]">
            This build loads no third-party scripts — production&rsquo;s content policy is script-src &lsquo;self&rsquo; — so
            card details are captured by the provider&rsquo;s own tokeniser, not by a form in this page. Paste the
            <code className="mx-s1">pm_…</code> token it returns; the card number never reaches this app.
          </p>
          <label id="wallet-card-token-label" htmlFor="wallet-card-token" className="block mt-s3 text-label font-semibold text-[var(--text-dim)]">
            Card token
          </label>
          <div className="flex flex-wrap items-center gap-s2 mt-s1">
            <input
              id="wallet-card-token"
              aria-labelledby="wallet-card-token-label"
              type="text"
              value={token}
              onChange={e => setToken(e.target.value)}
              placeholder="pm_…"
              autoComplete="off"
              spellCheck={false}
              className="min-w-0 flex-1 rounded border border-terminal-border bg-terminal-raised px-control-x py-control-y text-body text-[var(--text)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus)]"
            />
            <button
              type="button"
              onClick={() => void attach()}
              disabled={busy || token.trim() === ''}
              className="min-h-touch rounded border border-[var(--link)] px-control-x py-control-y text-body font-semibold text-[var(--link)] cursor-pointer disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus)]"
            >
              {busy ? 'Attaching…' : 'Attach card'}
            </button>
          </div>
          {answer && (
            <p className={`mt-s2 mb-0 text-body ${attached ? 'text-[var(--gain)]' : 'text-[var(--loss)]'}`}>{answer}</p>
          )}
        </>
      )}
    </div>
  );
};

const AmountForm: React.FC<{
  mode: 'deposit' | 'withdraw';
  onConfirm: (amount: string) => Promise<void>;
  onCancel: () => void;
}> = ({ mode, onConfirm, onCancel }) => {
  const [amount, setAmount] = useState('');
  const [busy, setBusy]     = useState(false);
  const [msg, setMsg]       = useState('');

  const handle = async () => {
    if (!amount || isNaN(Number(amount)) || Number(amount) <= 0) {
      setMsg('Enter a valid amount.'); return;
    }
    setBusy(true); setMsg('');
    try { await onConfirm(amount); }
    // F2-01: "Deposit failed" on a timeout is a claim about money we cannot
    // make. Today these endpoints persist nothing, so the cost is low — but
    // that is a property of the current backend, not of this message, and it
    // becomes wrong the moment a real processor is wired in.
    catch (e) { setMsg(describeSubmitFailure(e, mode === 'deposit' ? 'deposit' : 'withdrawal').message); }
    finally { setBusy(false); }
  };

  return (
    <div className="bg-terminal-surface border border-terminal-border rounded-xl p-4 sm:p-6 mb-4">
      <h3 className="text-[var(--text-strong)] text-base font-semibold mb-4 mt-0">
        {mode === 'deposit' ? 'Deposit Funds' : 'Withdraw Funds'}
      </h3>
      <label id="wallet-amount-usd-label" htmlFor="wallet-amount-usd" className="block text-[var(--text-dim)] text-xs font-semibold uppercase tracking-wider mb-1.5">
        Amount (USD)
      </label>
      <input id="wallet-amount-usd" aria-labelledby="wallet-amount-usd-label"
        type="number"
        min="1"
        value={amount}
        onChange={e => setAmount(e.target.value)}
        placeholder="e.g. 1000"
        className="w-full bg-terminal-raised border border-terminal-border rounded-lg px-3 py-2.5 text-[var(--text-strong)] text-sm outline-none focus:border-blue-500 transition-colors mb-3"
      />
      {/* Quick-amount chips */}
      <div className="flex gap-2 flex-wrap mb-4">
        {['100', '500', '1000', '5000'].map(v => (
          <button key={v} onClick={() => setAmount(v)}
            className={`px-3 py-1 rounded-lg text-xs font-semibold border cursor-pointer transition-colors ${
              amount === v
                ? 'bg-[var(--raised)] border-[var(--link)] text-[var(--link)]'
                : 'bg-terminal-raised border-terminal-border text-[var(--text-muted)] hover:text-[var(--text)]'
            }`}>
            ${v}
          </button>
        ))}
      </div>
      {msg && (
        <div className={`text-xs rounded px-3 py-2 mb-3 ${
          msg.includes('failed') || msg.includes('valid')
            ? 'bg-[var(--raised)] border border-[var(--loss)] text-[var(--loss)]'
            : 'bg-[var(--raised)] border border-[var(--gain)] text-[var(--gain)]'
        }`}>{msg}</div>
      )}
      <div className="flex gap-2">
        <button
          onClick={handle}
          disabled={busy || !amount}
          className="px-5 py-2.5 bg-blue-600 hover:bg-blue-500 text-[var(--accent-ink)] rounded-lg text-sm font-bold cursor-pointer transition-colors disabled:opacity-50 border-0"
        >
          {busy ? 'Processing…' : 'Confirm'}
        </button>
        <button
          onClick={onCancel}
          className="px-5 py-2.5 bg-terminal-raised border border-terminal-border text-[var(--text-dim)] rounded-lg text-sm font-semibold cursor-pointer hover:border-slate-500 transition-colors"
        >
          Cancel
        </button>
      </div>
    </div>
  );
};

// ── Main component ────────────────────────────────────────────────────────────

const Wallet: React.FC = () => {
  const confirm = useConfirm();
  const [tab, setTab]                   = useState<WalletTab>('overview');
  // What GET /billing/balance said, read through lib/walletBalance.ts: an
  // unmeasured balance is null (never drawn as $0.00) and the source is named.
  const [balancePayload, setBalancePayload] = useState<BalancePayload | null>(null);
  const [balanceLoading, setBalanceLoading] = useState(true);
  // When the balance was read. It is fetched once on mount and never refreshed,
  // so without this the figure below reads as current no matter how long the
  // page has been open (S10-05). Wallet subscribes to no socket, so this is the
  // only freshness signal available to it.
  const [balanceAt, setBalanceAt]       = useState<number | null>(null);
  const [balanceErr, setBalanceErr]     = useState('');
  const [transactions, setTxs]          = useState<Transaction[]>([]);
  const [txLoading, setTxLoading]       = useState(true);
  const [txErr, setTxErr]               = useState('');
  const [subscription, setSub]          = useState<Subscription | null>(null);
  const [subLoading, setSubLoading]     = useState(true);
  const [subErr, setSubErr]             = useState('');
  const [paymentMethods, setPMs]        = useState<PaymentMethod[]>([]);
  const [pmLoading, setPmLoading]       = useState(true);
  const [pmErr, setPmErr]               = useState('');
  const [addCardOpen, setAddCardOpen]   = useState(false);
  const [actionMode, setActionMode]     = useState<'deposit' | 'withdraw' | null>(null);
  const [actionMsg, setActionMsg]       = useState('');
  const balanceView = describeWalletBalance(balancePayload);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  useEffect(() => {
    const ctrl = new AbortController();

    api.get<BalancePayload>(
      '/billing/balance', { signal: ctrl.signal })
      .then(r => { setBalancePayload(r.data ?? null); setBalanceAt(Date.now()); })
      .catch(e => { if ((e as {name?:string}).name !== 'CanceledError') setBalanceErr(extractApiError(e, 'Failed to load balance.')); })
      .finally(() => { if (mountedRef.current) setBalanceLoading(false); });

    api.get<{ transactions: Transaction[] } | Transaction[]>(
      '/billing/transactions', { signal: ctrl.signal })
      .then(r => { const d = Array.isArray(r.data) ? r.data : (r.data as {transactions:Transaction[]}).transactions ?? []; setTxs(d); })
      .catch(e => { if ((e as {name?:string}).name !== 'CanceledError') setTxErr(extractApiError(e, 'Failed to load transactions.')); })
      .finally(() => { if (mountedRef.current) setTxLoading(false); });

    api.get<Subscription>('/billing/subscription', { signal: ctrl.signal })
      .then(r => setSub(r.data ?? null))
      .catch(e => { if ((e as {name?:string}).name !== 'CanceledError') setSubErr(extractApiError(e, 'Failed to load subscription.')); })
      .finally(() => { if (mountedRef.current) setSubLoading(false); });

    api.get<{ methods: PaymentMethod[] } | PaymentMethod[]>(
      '/billing/payment-methods', { signal: ctrl.signal })
      .then(r => { const d = Array.isArray(r.data) ? r.data : (r.data as {methods:PaymentMethod[]}).methods ?? []; setPMs(d); })
      .catch(e => { if ((e as {name?:string}).name !== 'CanceledError') setPmErr(extractApiError(e, 'Failed to load payment methods.')); })
      .finally(() => { if (mountedRef.current) setPmLoading(false); });

    return () => ctrl.abort();
  }, []);

  /**
   * Re-read the saved cards after the attach panel says the server accepted one.
   * No abort signal: the panel owns the moment, and a refusal here is reported
   * on the page rather than swallowed.
   */
  const refreshPaymentMethods = useCallback(() => {
    api.get<{ methods: PaymentMethod[] } | PaymentMethod[]>('/billing/payment-methods')
      .then(r => {
        const d = Array.isArray(r.data) ? r.data : (r.data as { methods: PaymentMethod[] }).methods ?? [];
        setPMs(d);
        setPmErr('');
      })
      .catch(e => setPmErr(extractApiError(e, 'Failed to reload payment methods.')));
  }, []);

  /**
   * Fiat deposit.
   *
   * `POST /payments/deposit` returns wire instructions and a `DEP-…` reference,
   * and — per its own docstring — persists nothing: no wallet_transactions row,
   * no balance change. The old code discarded that response, announced "Deposit
   * of $X initiated." and then refetched the balance, which cannot have moved.
   * So the user was told money was on its way, shown an unchanged balance, and
   * never given the reference they must quote on the transfer.
   *
   * Surface what the server actually said instead.
   */
  const handleDeposit = useCallback(async (amount: string) => {
    const r = await api.post<{
      reference?: string;
      message?: string;
      client_secret?: string;
      instructions?: { bank_name?: string; account_number?: string; routing_number?: string };
    }>('/payments/deposit', { amount: parseFloat(amount) });

    const inst = r.data?.instructions;
    const ref = r.data?.reference ?? '—';
    setActionMsg(
      inst
        ? `To complete this deposit, transfer $${amount} to ${inst.bank_name ?? 'the settlement bank'}` +
          ` · Acct ${inst.account_number ?? '—'} · Routing ${inst.routing_number ?? '—'}` +
          ` · quote reference ${ref}. Your balance updates once the transfer is received.`
        : r.data?.message ?? `Deposit reference ${ref} created. Your balance is unchanged until funds arrive.`,
    );
    setActionMode(null);
    // No balance refetch: this endpoint records nothing, so re-reading the
    // balance would only redraw the same number and imply something happened.
  }, []);

  /**
   * Fiat withdrawal.
   *
   * Also not persisted — the reference exists only in the response body, and
   * nothing is queued for disbursement. "Withdrawal of $X submitted." claimed
   * otherwise, so say what is actually true.
   */
  const handleWithdraw = useCallback(async (amount: string) => {
    const r = await api.post<{ reference?: string; balance_deducted?: boolean }>(
      '/payments/withdraw', { amount: parseFloat(amount) },
    );
    const ref = r.data?.reference ?? '—';
    // The server says whether the wallet was debited at request time. No payout is
    // sent yet, so no arrival time is given.
    const outcome = r.data?.balance_deducted
      ? 'The amount has been deducted from your wallet balance and is awaiting processing.'
      : 'No funds have been deducted from your wallet; the request is awaiting processing.';
    setActionMsg(
      `Withdrawal request received — reference ${ref}. ${outcome} ` +
      'Quote this reference if you contact support about it.',
    );
    setActionMode(null);
  }, []);

  const totalDeposited = transactions.filter(t => t.type === 'deposit').reduce((s, t) => s + t.amount, 0);
  const totalWithdrawn = Math.abs(transactions.filter(t => t.type === 'withdrawal').reduce((s, t) => s + t.amount, 0));
  const totalFees      = Math.abs(transactions.filter(t => ['subscription','copy_fee'].includes(t.type)).reduce((s, t) => s + t.amount, 0));

  // /billing/transactions reads Stripe charges and subscription events only — it
  // has no withdrawal source at all, and no deposit source unless Stripe is
  // configured. So these two totals are structurally $0.00 for anyone who used
  // the Deposit/Withdraw buttons above. Report "—" rather than a confident zero
  // that reads as "you have never deposited".
  const hasDepositRows    = transactions.some(t => t.type === 'deposit');
  const hasWithdrawalRows = transactions.some(t => t.type === 'withdrawal');

  const TABS: { id: WalletTab; label: string; icon: React.ReactNode }[] = [
    { id: 'overview',         label: 'Overview',         icon: <BarChart3 size={16} aria-hidden /> },
    { id: 'transactions',     label: 'Transactions',     icon: <ClipboardList size={16} aria-hidden /> },
    { id: 'subscriptions',    label: 'Subscription',     icon: <Star size={16} aria-hidden /> },
    { id: 'payment-methods',  label: 'Payment Methods',  icon: <CreditCard size={16} aria-hidden /> },
  ];

  return (
    <PageShell width="wide"
        title="Wallet & Payments"
        icon={WalletIcon}
        subtitle="Manage your balance, transactions, subscriptions, and payment methods"
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Account',   href: '/settings' },
          { label: 'Wallet' },
        ]}
        actions={
          <div className="flex gap-2 flex-wrap">
            <Link to="/trade"
              className="px-3 py-1.5 bg-[var(--raised)] border border-[var(--gain)] rounded-lg text-[var(--gain)] text-xs font-bold no-underline hover:bg-[var(--raised)] transition-colors">
              <Zap size="1em" aria-hidden /> Trade
            </Link>
            <Link to="/pricing"
              className="px-3 py-1.5 bg-[var(--raised)] border border-[var(--warn)] rounded-lg text-[var(--warn)] text-xs font-bold no-underline hover:bg-[var(--raised)] transition-colors">
              <Star size="1em" aria-hidden /> Upgrade
            </Link>
          </div>
        }
    >

      <CrossLinkBar links={[
        { label: 'Affiliate', icon: Handshake, href: '/affiliate', color: 'var(--gain)' },
        { label: 'KYC', icon: IdCard,       href: '/kyc',        color: 'var(--focus)' },
        { label: 'Settings', icon: Settings, href: '/settings',   color: 'var(--ai-model)' },
        { label: 'Pricing', icon: ClipboardList,   href: '/pricing',    color: 'var(--warn)' },
        { label: 'Portfolio', icon: Briefcase, href: '/portfolio',  color: 'var(--gain)' },
      ]} className="mb-5" />

      {balanceErr && <ErrorBanner message={balanceErr} onDismiss={() => setBalanceErr('')} />}

      {/* Balance hero card */}
      <div className="bg-terminal-surface border border-terminal-border rounded-xl p-4 sm:p-6 mb-4">
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4">
          <div>
            {/* Audit #14: never call this "Available Balance" beside
                Deposit/Withdraw. GET /billing/balance (api/billing.py::get_balance)
                answers from the wallet ledger once it is reconciled, else from the
                broker; the source is named under the figure, a ledger that
                disagrees is shown beside it, and an unmeasured balance reads
                "Unavailable", never $0.00 (lib/walletBalance.ts). */}
            <div className="text-[var(--text-muted)] text-xs font-semibold uppercase tracking-wider mb-1">
              Balance
            </div>
            {balanceLoading ? (
              <div className="flex items-center gap-3">
                <Spinner size="sm" />
                <span className="text-[var(--text-muted)] text-sm">Loading wallet…</span>
              </div>
            ) : (
              <>
                <div data-testid="wallet-balance" className="text-3xl sm:text-4xl font-black text-amber-400 tabular-nums tracking-tight">
                  {balanceView.amount === null ? 'Unavailable' : formatUsd(balanceView.amount)}
                </div>
                {balanceView.ledgerAmount !== null && (
                  <div data-testid="wallet-ledger-balance" className="text-sm text-[var(--warn)] tabular-nums mt-1">
                    Wallet ledger: {formatUsd(balanceView.ledgerAmount)}
                  </div>
                )}
                {(balanceView.frozen !== null || balanceView.pending !== null) && (
                  <div className="text-[var(--text-muted)] text-xs mt-1.5 flex gap-3 flex-wrap">
                    {balanceView.frozen !== null && <span>Margin used: <span className="text-[var(--text-dim)]">{formatUsd(balanceView.frozen)}</span></span>}
                    {balanceView.pending !== null && <span>Pending: <span className="text-[var(--text-dim)]">{formatUsd(balanceView.pending)}</span></span>}
                  </div>
                )}
                <div className="text-[var(--text-muted)] text-2xs mt-1 flex items-center gap-2 flex-wrap">
                  <span data-testid="wallet-balance-source">Source: {balanceView.sourceLabel}</span>
                  <DataAge at={balanceAt} label="read" staleAfterMs={120_000} />
                </div>
                {balanceView.notes.map((n) => (
                  <div key={n} className="text-[var(--text-muted)] text-2xs mt-1">{n}</div>
                ))}
              </>
            )}
          </div>
          <div className="flex gap-2 sm:flex-shrink-0">
            <button
              onClick={() => { setActionMode('deposit'); setActionMsg(''); }}
              className="flex-1 sm:flex-none px-5 py-2.5 bg-green-600 hover:bg-green-500 text-[var(--on-gain)] rounded-lg text-sm font-bold cursor-pointer transition-colors border-0"
            >
              ↓ Deposit
            </button>
            <button
              onClick={() => { setActionMode('withdraw'); setActionMsg(''); }}
              className="flex-1 sm:flex-none px-5 py-2.5 bg-terminal-raised border border-terminal-border text-[var(--text)] rounded-lg text-sm font-bold cursor-pointer hover:border-slate-500 transition-colors"
            >
              ↑ Withdraw
            </button>
          </div>
        </div>
      </div>

      {/* Action outcome. Deliberately informational, not green-for-success:
          neither deposit nor withdrawal completes anything here, and a green
          tick next to "your balance is unchanged" reads as a contradiction. */}
      {actionMsg && (
        <div role="status" className="bg-[var(--raised)] border border-[var(--link)] rounded-lg px-4 py-3 text-[var(--link)] text-sm mb-4">
          {actionMsg}
          <button onClick={() => setActionMsg('')} aria-label="Dismiss" className="ml-3 text-blue-400 hover:text-blue-200 bg-transparent border-0 cursor-pointer text-base leading-none">×</button>
        </div>
      )}

      {/* Deposit / Withdraw form */}
      {actionMode && (
        <AmountForm
          mode={actionMode}
          onConfirm={actionMode === 'deposit' ? handleDeposit : handleWithdraw}
          onCancel={() => setActionMode(null)}
        />
      )}

      {/* Tabs — horizontal scroll on mobile */}
      <div className="flex overflow-x-auto border-b border-terminal-border mb-5 gap-0"
        style={{ scrollbarWidth: 'none', WebkitOverflowScrolling: 'touch' } as React.CSSProperties}>
        {TABS.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)}
            className={`flex items-center gap-1.5 px-3 sm:px-4 py-2.5 text-xs sm:text-sm font-medium whitespace-nowrap cursor-pointer transition-colors bg-transparent border-0 border-b-2 ${
              tab === t.id
                ? 'text-blue-400 border-b-blue-500'
                : 'text-[var(--text-muted)] border-b-transparent hover:text-[var(--text)]'
            }`}
            style={{ borderBottom: tab === t.id ? '2px solid var(--info)' : '2px solid transparent' }}
          >
            <span className="text-xs">{t.icon}</span>
            <span>{t.label}</span>
          </button>
        ))}
      </div>

      {/* ── Overview ── */}
      {tab === 'overview' && (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <MetricCard icon={<ArrowDownToLine size={14} strokeWidth={2} aria-hidden />} label="Total Deposited"
              value={hasDepositRows
                ? `$${totalDeposited.toLocaleString('en-US', { minimumFractionDigits: 2 })}`
                : '—'}
              accent="green" />
            <MetricCard icon={<ArrowUpFromLine size={14} strokeWidth={2} aria-hidden />} label="Total Withdrawn"
              value={hasWithdrawalRows
                ? `$${totalWithdrawn.toLocaleString('en-US', { minimumFractionDigits: 2 })}`
                : '—'}
              accent="red" />
            <MetricCard icon={<Send size={18} aria-hidden />} label="Total Fees Paid"
              value={`$${totalFees.toFixed(2)}`}
              accent="amber" />
          </div>
          {(!hasDepositRows || !hasWithdrawalRows) && (
            <p className="text-[var(--text-muted)] text-xs mt-3 mb-0">
              Deposit and withdrawal totals cover transfers recorded by the payment
              processor. Bank transfers made against a reference appear once they are
              reconciled.
            </p>
          )}
        </>
      )}

      {/* ── Transactions ── */}
      {tab === 'transactions' && (
        <div>
          {txLoading && (
            <div className="flex justify-center py-12"><Spinner size="lg" /></div>
          )}
          {!txLoading && txErr && <ErrorBanner message={txErr} onDismiss={() => setTxErr('')} />}
          {!txLoading && !txErr && transactions.length === 0 && (
            <EmptyState icon={ClipboardList} title="No transactions yet"
              description="Your deposits, withdrawals, and subscription payments will appear here." />
          )}
          {!txLoading && transactions.map(tx => (
            <div key={tx.id}
              className="flex items-center gap-3 sm:gap-4 bg-terminal-surface border border-terminal-border rounded-xl px-3 sm:px-4 py-3 mb-2 hover:border-slate-600 transition-colors">
              {/* Icon */}
              <div className="w-9 h-9 rounded-full flex items-center justify-center text-base flex-shrink-0"
                style={{ background: `${TYPE_COLOR[tx.type] ?? 'var(--text-dim)'}22`, color: TYPE_COLOR[tx.type] ?? 'var(--text-dim)' }}>
                {TYPE_ICON[tx.type] ?? '•'}
              </div>
              {/* Info */}
              <div className="flex-1 min-w-0">
                <div className="text-[var(--text-strong)] text-sm font-semibold capitalize">
                  {tx.type.replace('_', ' ')}
                </div>
                <div className="text-[var(--text-muted)] text-xs mt-0.5 truncate">
                  {tx.method} · {tx.date}
                </div>
              </div>
              {/* Amount + status */}
              <div className="text-right flex-shrink-0">
                <div className={`text-sm font-bold tabular-nums ${(tx.amount ?? 0) >= 0 ? 'text-green-400' : 'text-red-400'}`}>
                  {fmtPnl(tx.amount)}
                </div>
                <div className="text-2xs font-semibold capitalize mt-0.5"
                  style={{ color: STATUS_COLOR[tx.status] ?? 'var(--text-muted)' }}>
                  {tx.status}
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* ── Subscription ── */}
      {tab === 'subscriptions' && (
        <div className="bg-terminal-surface border border-terminal-border rounded-xl p-4 sm:p-6">
          {subLoading && <div className="flex justify-center py-8"><Spinner size="md" /></div>}
          {!subLoading && subErr && <ErrorBanner message={subErr} onDismiss={() => setSubErr('')} />}
          {!subLoading && !subErr && !subscription && (
            <EmptyState icon={Star} title="No active subscription"
              description="Subscribe to unlock AI signals, copy trading, and advanced analytics."
              action={
                <Link to="/pricing"
                  className="px-5 py-2.5 bg-blue-600 hover:bg-blue-500 text-[var(--accent-ink)] rounded-lg text-sm font-bold no-underline transition-colors">
                  View Plans
                </Link>
              }
            />
          )}
          {!subLoading && !subErr && subscription && (
            <>
              <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 mb-4">
                <div>
                  <div className="text-[var(--text-strong)] text-lg font-bold capitalize">{subscription.tier} Plan</div>
                  <div className="text-[var(--text-muted)] text-sm mt-0.5">
                    {subscription.renewal_date
                      ? `Renews monthly · Next: ${subscription.renewal_date}`
                      : 'No renewal date'}
                  </div>
                </div>
                <div className="text-right sm:flex-shrink-0">
                  {subscription.price_monthly != null && (
                    <div className="text-amber-400 text-xl font-black tabular-nums">
                      ${subscription.price_monthly}/mo
                    </div>
                  )}
                  <div className={`text-xs font-semibold capitalize mt-0.5 ${
                    subscription.status === 'active' ? 'text-green-400' : 'text-amber-400'
                  }`}>
                    {subscription.status}
                  </div>
                </div>
              </div>
              {(subscription.features?.length ?? 0) > 0 && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mb-4">
                  {subscription.features?.map(f => (
                    <div key={f} className="flex items-center gap-2 text-[var(--text-dim)] text-sm">
                      <span className="text-green-400 flex-shrink-0"><Check size="1em" aria-hidden /></span> {f}
                    </div>
                  ))}
                </div>
              )}
              <div className="border-t border-terminal-border pt-4 flex gap-2 flex-wrap">
                <Link to="/pricing"
                  className="px-4 py-2 bg-blue-600 hover:bg-blue-500 text-[var(--accent-ink)] rounded-lg text-sm font-bold no-underline transition-colors">
                  Upgrade Plan
                </Link>
                {subscription.status === 'active' && (
                  <button
                    onClick={async () => {
                      // window.confirm is unstyled, unblockable by tests and
                      // suppressible by the browser ("prevent additional
                      // dialogs"), which would silently make this button dead.
                      const ok = await confirm({
                        title: 'Cancel your subscription?',
                        description:
                          'You keep access until the end of the current billing period. ' +
                          'After that your account returns to the free tier.',
                        confirmLabel: 'Cancel subscription',
                        variant: 'danger',
                      });
                      if (!ok) return;
                      try {
                        await api.post('/billing/subscription/cancel');
                        const r = await api.get<Subscription>('/billing/subscription');
                        setSub(r.data ?? null);
                      } catch (e) {
                        setSubErr(extractApiError(e, 'Failed to cancel subscription.'));
                      }
                    }}
                    className="px-4 py-2 bg-transparent border border-[var(--loss)] text-[var(--loss)] rounded-lg text-sm font-semibold cursor-pointer hover:bg-[var(--raised)] transition-colors">
                    Cancel Subscription
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* ── Payment Methods ── */}
      {tab === 'payment-methods' && (
        <div className="bg-terminal-surface border border-terminal-border rounded-xl p-4 sm:p-6">
          {pmLoading && <div className="flex justify-center py-8"><Spinner size="md" /></div>}
          {!pmLoading && pmErr && <ErrorBanner message={pmErr} onDismiss={() => setPmErr('')} />}
          {!pmLoading && !pmErr && paymentMethods.length === 0 && (
            <EmptyState icon={CreditCard} title="No payment methods saved"
              description="Add a card or crypto wallet to enable deposits and withdrawals." />
          )}
          {!pmLoading && !pmErr && paymentMethods.length > 0 && (
            <div className="flex flex-col gap-2 mb-4">
              {paymentMethods.map(pm => (
                <div key={pm.id}
                  className="flex items-center justify-between gap-3 bg-terminal-raised border border-terminal-border rounded-xl px-4 py-3">
                  <div className="flex items-center gap-3">
                    <div className="w-9 h-9 rounded-lg bg-blue-950 flex items-center justify-center text-lg flex-shrink-0">
                      <CreditCard size="1em" aria-hidden />
                    </div>
                    <div>
                      <div className="text-[var(--text-strong)] text-sm font-semibold capitalize">
                        {pm.brand} •••• {pm.last4}
                      </div>
                      <div className="text-[var(--text-muted)] text-xs">
                        Expires {pm.exp_month}/{pm.exp_year}
                      </div>
                    </div>
                  </div>
                  {pm.is_default && (
                    <span className="text-2xs font-bold px-2 py-0.5 rounded bg-[var(--raised)] border border-[var(--gain)] text-[var(--gain)] flex-shrink-0">
                      Default
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
          {/* F-35: this was a Link to /settings?tab=billing — a click left the
              wallet without the label saying so. It now opens the form in place. */}
          <button type="button"
            onClick={() => setAddCardOpen(v => !v)}
            aria-expanded={addCardOpen}
            aria-controls="wallet-add-card"
            className="min-h-touch px-control-x py-control-y bg-[var(--raised)] border border-[var(--link)] text-[var(--link)] rounded-lg text-body font-semibold cursor-pointer hover:bg-[var(--raised)] transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--focus)]">
            {addCardOpen ? 'Close card form' : '+ Add Payment Method'}
          </button>
          {addCardOpen && (
            <div className="mt-grid">
              <AddPaymentMethodPanel onAttached={refreshPaymentMethods} />
            </div>
          )}
        </div>
      )}

      <CrossLinkBar title="Related" className="mt-8" links={[
        { label: 'Affiliate', icon: Handshake, href: '/affiliate', color: 'var(--gain)' },
        { label: 'KYC', icon: IdCard,       href: '/kyc',        color: 'var(--focus)' },
        { label: 'Upgrade', icon: Star,   href: '/pricing',    color: 'var(--warn)' },
        { label: 'Portfolio', icon: Briefcase, href: '/portfolio',  color: 'var(--gain)' },
        { label: 'Settings', icon: Settings, href: '/settings',   color: 'var(--text-muted)' },
      ]} />
      <RelatedPages
        links={[
          { to: '/portfolio', label: 'Portfolio',      hint: 'What the balance is invested in', icon: Briefcase },
          { to: '/pnl',       label: 'P&L breakdown',  hint: 'How the balance changed',         icon: Receipt },
          { to: '/upgrade',   label: 'Plan & billing', hint: 'Change your subscription',        icon: CreditCard },
          { to: '/kyc',       label: 'Verification',   hint: 'Required before withdrawal',      icon: ShieldCheck },
        ]}
      />
    </PageShell>
  );
};

export default Wallet;

/**
 * What GET /api/billing/balance actually said, in words the Wallet page shows
 * (INSTITUTIONAL_PAGE_STANDARD Appendix B, /wallet: "ledger balance against the
 * broker balance (both shown)"; CLAUDE.md BALANCE-SOURCE-SPLIT).
 *
 * The page used to read `balance ?? 0` and always say "Reported by your
 * connected broker". Two defects followed:
 *   - a failed lookup (`balance_known: false`, `balance: null`) was drawn as
 *     $0.00, the same as an empty account;
 *   - once the wallet ledger became authoritative (`source: "wallet_ledger"`)
 *     the label still named the broker.
 */

export type BalanceSource = 'wallet_ledger' | 'broker' | 'subscription_manager' | string;

export interface BalancePayload {
  balance?: number | string | null;
  frozen?: number | string | null;
  pending?: number | string | null;
  currency?: string;
  balance_known?: boolean;
  source?: BalanceSource | null;
  ledger_balance?: number | string | null;
  sources_agree?: boolean | null;
  needs_reconciliation?: boolean;
  wallet_status?: 'ledger' | 'not_seeded' | 'not_created' | string;
  broker_simulated?: boolean;
}

export interface WalletBalanceView {
  /** null = not measured; never drawn as 0. */
  amount: number | null;
  frozen: number | null;
  pending: number | null;
  /** Ledger figure when it differs from the one shown, else null. */
  ledgerAmount: number | null;
  sourceLabel: string;
  /** Plain-language notes, most important first. */
  notes: string[];
  disagree: boolean;
}

function num(v: unknown): number | null {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v === 'string' && v.trim() !== '') {
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  return null;
}

export function describeWalletBalance(p: BalancePayload | null | undefined): WalletBalanceView {
  const amount = p && p.balance_known !== false ? num(p.balance) : null;
  const ledger = p ? num(p.ledger_balance) : null;
  const notes: string[] = [];
  let sourceLabel: string;

  if (!p || amount === null) {
    sourceLabel = 'Unavailable';
    notes.push('No balance source answered. This is not a zero balance; try again shortly.');
  } else if (p.source === 'wallet_ledger') {
    sourceLabel = 'Wallet ledger';
  } else if (p.source === 'broker') {
    sourceLabel = p.broker_simulated ? 'Paper broker account (simulated money)' : 'Connected broker account';
  } else if (p.source === 'subscription_manager') {
    sourceLabel = 'Subscription account record';
  } else {
    sourceLabel = String(p.source ?? 'Unknown source');
  }

  if (p && amount !== null && p.needs_reconciliation) {
    notes.push(
      p.wallet_status === 'not_created'
        ? 'Your wallet ledger has not been created yet, so this figure comes from the account above, not the ledger.'
        : 'Your wallet ledger has not been reconciled yet, so this figure comes from the account above, not the ledger.',
    );
  }
  // sources_agree: null means nothing was compared — never read it as agreement.
  // A reconciliation note above already says why; otherwise say it here.
  if (p && amount !== null && p.source !== 'wallet_ledger' && p.sources_agree == null && !p.needs_reconciliation) {
    notes.push(
      ledger === null
        ? 'The wallet ledger has no balance to compare, so this figure was not compared with it.'
        : 'This figure was not compared with the wallet ledger.',
    );
  }
  if (p?.broker_simulated) {
    notes.push('Simulated paper money. It cannot be withdrawn.');
  }
  const disagree = p?.sources_agree === false && ledger !== null;
  if (disagree) {
    notes.unshift('The wallet ledger and the account above disagree. Both figures are shown.');
  }

  return {
    amount,
    frozen: p ? num(p.frozen) : null,
    pending: p ? num(p.pending) : null,
    ledgerAmount: disagree ? ledger : null,
    sourceLabel,
    notes,
    disagree,
  };
}

export function formatUsd(v: number): string {
  return `$${v.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

/**
 * The Wallet balance says where it came from, and an unmeasured balance is not
 * $0.00 (INSTITUTIONAL_PAGE_STANDARD Appendix B /wallet; BALANCE-SOURCE-SPLIT).
 *
 * Before: the page read `balance ?? 0` and always printed "Reported by your
 * connected broker". A failed lookup (`balance_known: false`) was drawn as an
 * empty account, and a ledger-backed balance was attributed to the broker.
 */
import { describe, it, expect } from 'vitest';
import { describeWalletBalance } from '../lib/walletBalance';

describe('describeWalletBalance', () => {
  it('an unmeasured balance is Unavailable, never zero', () => {
    const v = describeWalletBalance({ balance: null, balance_known: false, source: null });
    expect(v.amount).toBeNull();
    expect(v.sourceLabel).toBe('Unavailable');
    expect(v.notes.join(' ')).toMatch(/not a zero balance/);
  });

  it('a balance marked unknown is not shown even if a number came with it', () => {
    expect(describeWalletBalance({ balance: 0, balance_known: false }).amount).toBeNull();
  });

  it('a reconciled ledger is named as the source', () => {
    const v = describeWalletBalance({
      balance: 1250.5, balance_known: true, source: 'wallet_ledger', ledger_balance: 1250.5,
      sources_agree: true, needs_reconciliation: false, wallet_status: 'ledger',
    });
    expect(v).toMatchObject({ amount: 1250.5, sourceLabel: 'Wallet ledger', ledgerAmount: null, disagree: false });
    expect(v.notes).toEqual([]);
  });

  it('a broker figure before reconciliation says the ledger has not caught up', () => {
    const v = describeWalletBalance({
      balance: 10000, frozen: 120, pending: 0, balance_known: true, source: 'broker',
      ledger_balance: null, sources_agree: null, needs_reconciliation: true,
      wallet_status: 'not_created', broker_simulated: true,
    });
    expect(v.sourceLabel).toBe('Paper broker account (simulated money)');
    expect(v.frozen).toBe(120);
    expect(v.notes.join(' ')).toMatch(/not been created yet/);
    expect(v.notes.join(' ')).toMatch(/cannot be withdrawn/);
  });

  it('a disagreeing ledger is shown beside the figure', () => {
    const v = describeWalletBalance({
      balance: 500, balance_known: true, source: 'broker', ledger_balance: '480.00',
      sources_agree: false, needs_reconciliation: true, wallet_status: 'not_seeded',
    });
    expect(v.disagree).toBe(true);
    expect(v.ledgerAmount).toBe(480);
    expect(v.notes[0]).toMatch(/disagree/);
  });

  it('a missing margin figure is not drawn as zero', () => {
    const v = describeWalletBalance({ balance: 1, balance_known: true, source: 'wallet_ledger', frozen: null, pending: null });
    expect(v.frozen).toBeNull();
    expect(v.pending).toBeNull();
  });
});

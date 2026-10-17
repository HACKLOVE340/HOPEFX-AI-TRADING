/**
 * walletScene.ts — the wallet as statements, not as a hero number.
 *
 *   /api/billing/balance         what the broker reports (and whether a ledger agrees)
 *   /api/billing/transactions    the ledger the app keeps
 *   /api/billing/subscription    the plan in force
 *   /api/billing/payment-methods what is on file
 *
 * The rule this adapter keeps: **a broker balance with no ledger entries is the broker's statement,
 * not a reconciliation**. ``sources_agree`` is ``null`` on that payload, and the board says so rather
 * than implying the two agree. A plan with no features is stated as a defect, not as a free tier.
 *
 * Nothing here moves money. The only action is a re-read, and it is a read.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialEdge, SpatialNode } from './SpatialScene';

export interface ApiBalance {
  readonly balance?: number | null;
  readonly frozen?: number | null;
  readonly pending?: number | null;
  readonly currency?: string | null;
  readonly balance_known?: boolean | null;
  readonly source?: string | null;
  readonly ledger_balance?: number | null;
  readonly sources_agree?: boolean | null;
}

export interface ApiSubscription {
  readonly tier?: string | null;
  readonly plan?: string | null;
  readonly status?: string | null;
  readonly subscription_id?: string | null;
  readonly start_date?: string | null;
  readonly end_date?: string | null;
  readonly auto_renew?: boolean | null;
  readonly features?: readonly string[] | null;
  readonly upgrade_url?: string | null;
}

export interface ApiTransaction {
  readonly id?: string | number | null;
  readonly reference?: string | null;
  readonly type?: string | null;
  readonly amount?: number | null;
  readonly status?: string | null;
  readonly created_at?: string | null;
  readonly description?: string | null;
}

export interface ApiPaymentMethod {
  readonly id?: string | null;
  readonly brand?: string | null;
  readonly last4?: string | null;
  readonly expiry?: string | null;
}

export interface WalletActions {
  readonly refresh: () => Promise<void>;
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

const money = (currency: string | null | undefined, value: number | null | undefined): string | null => {
  if (typeof value !== 'number' || !Number.isFinite(value)) return null;
  const symbol = (currency ?? 'USD') === 'USD' ? '$' : `${currency} `;
  return `${symbol}${value.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
};

/** The one comparison the payload lets us make. Null means "not compared", never "agree". */
export const reconcile = (balance: ApiBalance | undefined): { agrees: boolean | null; why: string } => {
  if (!balance) return { agrees: null, why: 'No balance payload was returned.' };
  if (balance.sources_agree === true) return { agrees: true, why: 'The broker and the ledger report the same figure.' };
  if (balance.sources_agree === false) return { agrees: false, why: 'The broker and the ledger disagree; both figures are shown.' };
  if (typeof balance.ledger_balance === 'number') {
    const same = typeof balance.balance === 'number' && Math.abs(balance.balance - balance.ledger_balance) < 0.005;
    return { agrees: same, why: same ? 'The two figures match to the cent.' : 'The two figures differ; both are shown.' };
  }
  return { agrees: null, why: 'The ledger published no balance, so nothing was compared.' };
};

export function sceneFromWallet(
  balance: ApiBalance | undefined,
  subscription: ApiSubscription | undefined,
  transactions: readonly ApiTransaction[],
  methods: readonly ApiPaymentMethod[],
): { nodes: readonly SpatialNode[]; edges: readonly SpatialEdge[] } {
  const nodes: SpatialNode[] = [];
  const position = money(balance?.currency, balance?.balance);
  if (position) {
    const rec = reconcile(balance);
    nodes.push({
      id: 'wallet:balance',
      label: position,
      kind: rec.agrees === false ? 'risk' : 'balance',
      position: { x: 0, y: 0, z: 0 },
      size: 20,
      metric: rec.agrees === null ? 'broker · not compared' : rec.agrees ? 'broker = ledger' : 'broker ≠ ledger',
      measured: balance?.balance_known !== false,
    });
  }
  if (subscription?.tier || subscription?.plan) {
    nodes.push({
      id: 'wallet:subscription',
      label: subscription.tier ?? subscription.plan ?? 'plan',
      kind: 'plan',
      position: { x: -1.15, y: -0.85, z: 0.25 },
      size: 10,
      metric: subscription.status ?? 'status not stated',
      measured: Boolean(subscription.status),
    });
  }
  if (transactions.length === 0) {
    // An empty ledger is a fact of the payload, so it earns a record of its own rather than a
    // blank patch of canvas beside the balance. `measured: false` marks it as an absence.
    nodes.push({
      id: 'wallet:transactions',
      label: 'no entries',
      kind: 'ledger',
      position: { x: 1.45, y: -0.35, z: 0.1 },
      size: 7,
      metric: 'ledger silent',
      measured: false,
    });
  }
  transactions.slice(0, 6).forEach((txn, index) => {
    nodes.push({
      id: `wallet:transaction:${txn.reference ?? txn.id ?? index}`,
      label: txn.type ?? 'entry',
      kind: 'ledger',
      position: { x: 1.1 + (index % 2) * 0.28, y: -0.6 + index * 0.22, z: 0.12 },
      size: 6,
      metric: money(balance?.currency, txn.amount) ?? 'no amount',
      measured: typeof txn.amount === 'number',
    });
  });
  if (methods.length === 0) {
    nodes.push({
      id: 'wallet:methods',
      label: 'none on file',
      kind: 'methods',
      position: { x: 0.15, y: 1.35, z: 0.1 },
      size: 6,
      metric: 'no method',
      measured: false,
    });
  }
  methods.slice(0, 3).forEach((method, index) => {
    nodes.push({
      id: `wallet:method:${method.id ?? index}`,
      label: method.brand ?? 'method',
      kind: 'method',
      position: { x: -0.15 + (index % 2) * 0.3, y: 1.25 + index * 0.18, z: 0.1 },
      size: 6,
      metric: method.last4 ? `••${method.last4}` : 'no suffix',
      measured: Boolean(method.last4),
    });
  });
  // No edge is drawn between the broker balance and the ledger unless the payload actually compared
  // them; an edge would assert a reconciliation that `sources_agree: null` says never happened.
  return { nodes, edges: [] };
}

export function drillFromWallet(
  balance: ApiBalance | undefined,
  subscription: ApiSubscription | undefined,
  transactions: readonly ApiTransaction[],
  methods: readonly ApiPaymentMethod[],
  actions: WalletActions,
): DrillNode {
  const rec = reconcile(balance);
  const currency = balance?.currency ?? 'USD';
  const features = subscription?.features ?? [];

  const transactionNode = (txn: ApiTransaction, index: number): DrillNode => {
    const id = `wallet:transaction:${txn.reference ?? txn.id ?? index}`;
    return {
      id,
      title: txn.description || txn.type || txn.reference || 'ledger entry',
      subtitle: `${money(currency, txn.amount) ?? 'no amount'} · ${txn.status ?? 'status not stated'}`,
      kind: 'ledger',
      measured: typeof txn.amount === 'number',
      fields: [
        f('reference', 'reference', txn.reference ?? null, { mono: true }),
        f('type', 'type', txn.type ?? null),
        f('amount', 'amount', money(currency, txn.amount), { mono: true }),
        f('status', 'status', txn.status ?? null),
        f('at', 'recorded at', txn.created_at ?? null, { mono: true }),
        f('description', 'description', txn.description ?? null),
      ],
      children: [payloadTree('as recorded', txn, `${id}/raw`)],
      leafReason: 'One ledger entry. It is a record of a movement, not a movement this page can make.',
    };
  };

  return {
    id: 'wallet',
    title: 'Wallet',
    subtitle: `${money(currency, balance?.balance) ?? 'no balance'} · ${subscription?.tier ?? subscription?.plan ?? 'no plan'} plan · ${transactions.length} ledger entr${transactions.length === 1 ? 'y' : 'ies'}`,
    kind: 'wallet',
    measured: true,
    fields: [
      f('balance', 'broker balance', money(currency, balance?.balance), { mono: true, tone: balance?.balance_known === false ? 'warn' : undefined }),
      f('frozen', 'margin used', money(currency, balance?.frozen), { mono: true }),
      f('pending', 'pending', money(currency, balance?.pending), { mono: true }),
      f('ledger', 'ledger balance', money(currency, balance?.ledger_balance), {
        mono: true,
        source: typeof balance?.ledger_balance === 'number' ? undefined : 'the ledger published no balance — the broker figure is unreconciled',
      }),
      f('agree', 'sources agree', rec.agrees, { source: rec.why }),
      f('plan', 'plan', subscription?.tier ?? subscription?.plan ?? null),
      f('status', 'subscription status', subscription?.status ?? null),
      f('entries', 'ledger entries', transactions.length, { mono: true }),
      f('methods', 'payment methods', methods.length, { mono: true }),
    ],
    children: [
      {
        id: 'wallet:balance',
        title: 'Balance',
        subtitle: money(currency, balance?.balance) ?? 'no balance published',
        kind: 'balance',
        measured: balance?.balance_known !== false && typeof balance?.balance === 'number',
        fields: [
          f('balance', 'balance', money(currency, balance?.balance), { mono: true }),
          f('frozen', 'margin used', money(currency, balance?.frozen), { mono: true }),
          f('pending', 'pending', money(currency, balance?.pending), { mono: true }),
          f('known', 'balance known', balance?.balance_known ?? null),
          f('source', 'reported by', balance?.source ?? null),
          f('ledger', 'ledger balance', money(currency, balance?.ledger_balance), { mono: true }),
          f('agree', 'sources agree', rec.agrees, { source: rec.why }),
        ],
        children: [payloadTree('as recorded', balance ?? { balance: null }, 'wallet:balance/raw')],
        leafReason: rec.why,
      },
      {
        id: 'wallet:subscription',
        title: 'Plan',
        subtitle: `${subscription?.tier ?? subscription?.plan ?? 'none'} · ${subscription?.status ?? 'status not stated'}`,
        kind: 'plan',
        measured: Boolean(subscription?.tier ?? subscription?.plan),
        fields: [
          f('tier', 'tier', subscription?.tier ?? null),
          f('plan', 'plan', subscription?.plan ?? null),
          f('status', 'status', subscription?.status ?? null),
          f('renew', 'auto renew', subscription?.auto_renew ?? null),
          f('start', 'started', subscription?.start_date ?? null, { mono: true }),
          f('end', 'ends', subscription?.end_date ?? null, { mono: true }),
          f('features', 'features', features.length, { mono: true }),
        ],
        children: [
          {
            id: 'wallet:subscription:features',
            title: 'Features',
            subtitle: features.length ? `${features.length} granted` : 'none granted',
            kind: 'features',
            measured: features.length > 0,
            fields: [f('count', 'features', features.length, { mono: true })],
            children: features.map((feature, index) => ({
              id: `wallet:subscription:features:${index}`,
              title: feature,
              subtitle: 'string · granted',
              kind: 'value',
              measured: true,
              fields: [f('value', 'feature', feature)],
              children: [payloadTree('as recorded', feature, `wallet:subscription:features:${index}/raw`)],
              leafReason: 'The walk ends here: this is a value, not a collection.',
            })),
            leafReason: features.length ? undefined : 'The plan grants no features. That is a defect in the entitlement, not a quiet free tier.',
          },
          payloadTree('as recorded', subscription ?? { tier: null }, 'wallet:subscription/raw'),
        ],
        leafReason:
          (subscription?.tier ?? subscription?.plan)
            ? `This account is on the ${subscription?.tier ?? subscription?.plan} plan. Changing it is a billing action, not a control on this board.`
            : 'No subscription payload was returned.',
      },
      {
        id: 'wallet:transactions',
        title: 'Ledger',
        subtitle: transactions.length ? `${transactions.length} recorded` : 'no entries',
        kind: 'ledger',
        measured: transactions.length > 0,
        fields: [
          f('entries', 'entries', transactions.length, { mono: true }),
          f('total', 'the endpoint reports', transactions.length, { mono: true }),
        ],
        children: transactions.map((txn, index) => transactionNode(txn, index)),
        leafReason: transactions.length
          ? undefined
          : 'The ledger has no entries. A balance with no ledger entries is the broker’s statement, not a reconciled ledger — and this page will not present it as one.',
      },
      {
        id: 'wallet:methods',
        title: 'Payment methods',
        subtitle: methods.length ? `${methods.length} on file` : 'none on file',
        kind: 'methods',
        measured: methods.length > 0,
        fields: [f('count', 'methods', methods.length, { mono: true })],
        children: methods.map((method, index) => ({
          id: `wallet:method:${method.id ?? index}`,
          title: method.brand ?? 'method',
          subtitle: method.last4 ? `••${method.last4}` : 'no suffix',
          kind: 'method',
          measured: Boolean(method.last4),
          fields: [
            f('brand', 'brand', method.brand ?? null),
            f('last4', 'last four', method.last4 ?? null, { mono: true }),
            f('expiry', 'expiry', method.expiry ?? null, { mono: true }),
          ],
          children: [payloadTree('as recorded', method, `wallet:method:${method.id ?? index}/raw`)],
          leafReason: 'A stored method. It is not charged by this page.',
        })),
        leafReason: methods.length ? undefined : 'No payment method is on file. Deposits by card cannot be made from this account.',
      },
    ],
    leafReason: undefined,
    actions: [{ id: 'refresh', label: 'Re-read', run: () => actions.refresh() }],
  };
}

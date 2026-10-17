/**
 * WalletWorkspace.tsx — the wallet as statements, and the one thing it will not claim.
 *
 * The page below already states that the figure is the broker's, not a cash wallet. This board goes
 * further: the ledger's silence, the plan's features and the payment methods are records you can open,
 * and the broker balance is never drawn as reconciled against a ledger that published nothing.
 *
 * It moves no money. The only control is "Re-read", which refetches the four statements and stamps
 * the time it read them.
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { billingApi } from '../../hooks/useApi';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  drillFromWallet,
  reconcile,
  sceneFromWallet,
  type ApiBalance,
  type ApiPaymentMethod,
  type ApiSubscription,
  type ApiTransaction,
  type WalletActions,
} from '../../hub/spatial/walletScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

export const WalletWorkspace: React.FC<{ height?: number }> = ({ height = 380 }) => {
  const queryClient = useQueryClient();
  const [recordKey, setRecordKey] = useState<string | null>(null);
  const [readAt, setReadAt] = useState<number | null>(null);

  const balance = useQuery<ApiBalance>({
    queryKey: ['wallet', 'balance'],
    queryFn: async () => (await billingApi.balance()).data,
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const subscription = useQuery<ApiSubscription>({
    queryKey: ['wallet', 'subscription'],
    queryFn: async () => (await billingApi.subscription()).data,
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });
  const transactions = useQuery<ApiTransaction[]>({
    queryKey: ['wallet', 'transactions'],
    queryFn: async () => {
      const raw = (await billingApi.transactions({ limit: 50 })).data as
        | ApiTransaction[]
        | { transactions?: ApiTransaction[] };
      return Array.isArray(raw) ? raw : raw?.transactions ?? [];
    },
    staleTime: 30_000,
    refetchOnWindowFocus: false,
  });
  const methods = useQuery<ApiPaymentMethod[]>({
    queryKey: ['wallet', 'methods'],
    queryFn: async () => {
      const raw = (await billingApi.paymentMethods()).data as ApiPaymentMethod[] | { methods?: ApiPaymentMethod[] };
      return Array.isArray(raw) ? raw : raw?.methods ?? [];
    },
    staleTime: 60_000,
    refetchOnWindowFocus: false,
  });

  useEffect(() => {
    const stamps = [balance.dataUpdatedAt, subscription.dataUpdatedAt, transactions.dataUpdatedAt, methods.dataUpdatedAt];
    const newest = Math.max(0, ...stamps);
    if (newest > 0) setReadAt(newest);
  }, [balance.dataUpdatedAt, subscription.dataUpdatedAt, transactions.dataUpdatedAt, methods.dataUpdatedAt]);

  const refresh = useCallback(async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['wallet', 'balance'] }),
      queryClient.invalidateQueries({ queryKey: ['wallet', 'subscription'] }),
      queryClient.invalidateQueries({ queryKey: ['wallet', 'transactions'] }),
      queryClient.invalidateQueries({ queryKey: ['wallet', 'methods'] }),
    ]);
  }, [queryClient]);

  const actions: WalletActions = useMemo(() => ({ refresh }), [refresh]);
  const txns = useMemo(() => (Array.isArray(transactions.data) ? transactions.data : []), [transactions.data]);
  const cards = useMemo(() => (Array.isArray(methods.data) ? methods.data : []), [methods.data]);

  const scene = useMemo(
    () => sceneFromWallet(balance.data, subscription.data, txns, cards),
    [balance.data, subscription.data, txns, cards],
  );
  const tree = useMemo(
    () => drillFromWallet(balance.data, subscription.data, txns, cards, actions),
    [balance.data, subscription.data, txns, cards, actions],
  );

  const resolved = useMemo(() => {
    if (!recordKey) return undefined;
    const walk = (node: typeof tree, key: string): typeof tree[] | null => {
      if (node.id === key) return [node];
      for (const child of node.children ?? []) {
        const found = walk(child, key);
        if (found) return [node, ...found];
      }
      return null;
    };
    return walk(tree, recordKey) ?? undefined;
  }, [tree, recordKey]);

  if (balance.isLoading) return <div style={box}>Reading the wallet statements…</div>;
  if (balance.isError) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The wallet could not be read. Nothing is drawn rather than drawing a balance —{' '}
        <button
          type="button"
          onClick={() => void balance.refetch()}
          style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-body)', padding: '2px 8px', cursor: 'pointer' }}
        >
          retry
        </button>
      </div>
    );
  }

  const rec = reconcile(balance.data);
  const amount = balance.data?.balance;
  const shown =
    typeof amount === 'number' && Number.isFinite(amount)
      ? `${!balance.data?.currency || balance.data.currency === 'USD' ? '$' : `${balance.data.currency} `}${amount.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : 'no balance';

  return (
    <div data-testid="wallet-workspace" style={{ display: 'grid', gap: 10 }}>
      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Wallet: ${shown} from the broker, ${subscription.data?.tier ?? subscription.data?.plan ?? 'no'} plan, ${txns.length} ledger entries, ${cards.length} payment methods.`}
          emptyLabel="No wallet statement was published."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector root={tree} initialPath={resolved}
          focusPath={resolved} height={height} onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)} />
      </div>

      <div style={{ display: 'flex', gap: 14, flexWrap: 'wrap', alignItems: 'center', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span>{shown}</span>
        <span>{rec.agrees === null ? 'not reconciled' : rec.agrees ? 'broker = ledger' : 'broker ≠ ledger'}</span>
        <span>{txns.length} ledger entr{txns.length === 1 ? 'y' : 'ies'}</span>
        <span>{subscription.data?.tier ?? subscription.data?.plan ?? 'no plan'}</span>
        <span>read {readAt ? new Date(readAt).toLocaleTimeString('en-GB', { hour12: false }) : '—'}</span>
        <button
          type="button"
          onClick={() => void refresh()}
          style={{ marginLeft: 'auto', display: 'inline-flex', alignItems: 'center', gap: 5, border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'transparent', color: 'var(--text-strong)', fontSize: 'var(--fs-body)', padding: '4px 10px', cursor: 'pointer' }}
        >
          <RefreshCw size={12} aria-hidden /> Re-read
        </button>
      </div>
    </div>
  );
};

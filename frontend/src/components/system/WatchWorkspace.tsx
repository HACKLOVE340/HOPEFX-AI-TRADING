/**
 * WatchWorkspace.tsx — the board that edits itself.
 *
 * The watchlist page used to navigate away on a row click: three of its four controls left the page,
 * so the census scored it 100% away. This board does the work here — add a symbol, remove one, set a
 * threshold alert, pause, resume or delete it — and every one of those is a record you can open.
 *
 * Nothing here can trade. An alert fires a notification; it never places an order, and the record
 * says so where a person might assume otherwise.
 */
import React, { useMemo, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, X } from 'lucide-react';
import { watchlistApi } from '../../hooks/useApi';
import { useConfirm } from '../ConfirmDialog';
import { useToast } from '../Toast';
import { SpatialScene } from '../../hub/spatial/SpatialScene';
import { DrilldownInspector } from '../../hub/spatial/DrilldownInspector';
import {
  ALERT_TYPES,
  drillFromWatch,
  sceneFromWatch,
  type ApiAlert,
  type ApiQuote,
  type ApiWatchlist,
} from '../../hub/spatial/watchScene';

const box: React.CSSProperties = {
  border: '1px solid var(--border)',
  borderRadius: 'var(--r-md)',
  padding: '10px 12px',
  color: 'var(--text-dim)',
  fontSize: 'var(--fs-label)',
  background: 'var(--surface)',
};

export const WatchWorkspace: React.FC<{ height?: number }> = ({ height = 420 }) => {
  const queryClient = useQueryClient();
  const confirm = useConfirm();
  const toast = useToast();

  const list = useQuery<ApiWatchlist>({
    queryKey: ['watch', 'list'],
    queryFn: async () => (await watchlistApi.list()).data,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
  });
  const prices = useQuery<ApiQuote[]>({
    queryKey: ['watch', 'prices'],
    queryFn: async () => (await watchlistApi.prices()).data,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
  });
  const alerts = useQuery<ApiAlert[]>({
    queryKey: ['watch', 'alerts'],
    queryFn: async () => (await watchlistApi.alerts()).data,
    staleTime: 15_000,
    refetchOnWindowFocus: false,
  });

  const [recordKey, setRecordKey] = useState<string | null>(null);
  const [symbolDraft, setSymbolDraft] = useState('');
  const [alertSymbol, setAlertSymbol] = useState('');
  const [alertType, setAlertType] = useState<string>(ALERT_TYPES[0].id);
  const [threshold, setThreshold] = useState('');
  const [busy, setBusy] = useState<string | null>(null);

  const symbols = useMemo(() => list.data?.symbols ?? [], [list.data]);
  const quotes = useMemo(() => (Array.isArray(prices.data) ? prices.data : []), [prices.data]);
  const rules = useMemo(() => (Array.isArray(alerts.data) ? alerts.data : []), [alerts.data]);

  const refresh = async () => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['watch'] }),
      // The board and the pages that read quotes share a cache key family; refresh both.
      queryClient.invalidateQueries({ queryKey: ['desk'] }),
    ]);
  };

  const add = async (symbol: string) => {
    const clean = symbol.trim().toUpperCase();
    if (!clean) return;
    setBusy('add');
    try {
      await watchlistApi.add(clean);
      setSymbolDraft('');
      toast.success(`${clean} added`);
      await refresh();
    } catch (error) {
      toast.error(`Could not add ${clean} — ${(error as { message?: string })?.message ?? 'no answer'}`);
    } finally {
      setBusy(null);
    }
  };

  const remove = async (symbol: string) => {
    setBusy(`remove:${symbol}`);
    try {
      await watchlistApi.remove(symbol);
      toast.success(`${symbol} removed`);
      await refresh();
    } catch (error) {
      toast.error(`Could not remove ${symbol} — ${(error as { message?: string })?.message ?? 'no answer'}`);
    } finally {
      setBusy(null);
    }
  };

  const createAlert = async (symbol: string, type: string, value: number) => {
    if (!Number.isFinite(value) || value <= 0) {
      toast.error('A threshold has to be a positive number.');
      return;
    }
    setBusy(`alert:${symbol}`);
    try {
      await watchlistApi.createAlert({
        name: `${symbol} ${ALERT_TYPES.find((t) => t.id === type)?.label ?? type} ${value}`,
        symbol,
        conditions: [{ type, threshold: value }],
        notification_channels: [],
        priority: 'high',
      });
      toast.success(`Alert set on ${symbol}`);
      await refresh();
    } catch (error) {
      toast.error(`Could not set the alert — ${(error as { message?: string })?.message ?? 'no answer'}`);
    } finally {
      setBusy(null);
    }
  };

  const submitAlert = async () => {
    const symbol = alertSymbol || symbols[0] || '';
    const value = Number(threshold);
    if (!symbol) {
      toast.error('Add a symbol first — an alert has to watch something.');
      return;
    }
    const ok = await confirm({
      title: `Set an alert on ${symbol}?`,
      description: `It will notify when the ${ALERT_TYPES.find((t) => t.id === alertType)?.label ?? alertType} ${value}. It does not place an order.`,
      confirmLabel: 'Set alert',
      variant: 'default',
    });
    if (!ok) return;
    await createAlert(symbol, alertType, value);
    setThreshold('');
  };

  const pauseAlert = async (id: string) => {
    await watchlistApi.pauseAlert(id);
    await refresh();
  };
  const resumeAlert = async (id: string) => {
    await watchlistApi.resumeAlert(id);
    await refresh();
  };
  const deleteAlert = async (id: string) => {
    await watchlistApi.deleteAlert(id);
    await refresh();
  };

  const actions = useMemo(
    () => ({ add, remove, createAlert, pauseAlert, resumeAlert, deleteAlert, canEdit: true, whyNot: null }),
    // eslint-disable-next-line react-hooks/exhaustive-deps -- callbacks read only the query cache
    [],
  );

  // How many symbols have a price the server actually published. A symbol without one is drawn
  // flat and dashed on the board and says so beneath it — it is never given a price of zero.
  const quotedCount = symbols.filter((symbol) => {
    const quote = quotes.find((q) => String(q.symbol ?? '').toUpperCase() === symbol.toUpperCase());
    const raw = quote?.price ?? quote?.bid ?? quote?.ask;
    return typeof raw === 'number' && Number.isFinite(raw) && raw > 0;
  }).length;
  const unquoted = symbols.length - quotedCount;

  const scene = useMemo(() => sceneFromWatch(list.data, quotes, rules), [list.data, quotes, rules]);
  const tree = useMemo(() => drillFromWatch(list.data, quotes, rules, actions), [list.data, quotes, rules, actions]);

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

  if (list.isLoading) return <div style={box}>Reading the watchlist…</div>;
  if (list.isError) {
    return (
      <div style={{ ...box, borderColor: 'var(--loss)' }}>
        The watchlist read failed. Nothing is drawn rather than drawing an empty board —{' '}
        <button
          type="button"
          onClick={() => void list.refetch()}
          style={{ background: 'transparent', border: '1px solid currentColor', borderRadius: 4, color: 'inherit', fontSize: 'var(--fs-label)', padding: '2px 8px', cursor: 'pointer' }}
        >
          retry
        </button>
      </div>
    );
  }

  return (
    <div data-testid="watch-workspace" style={{ display: 'grid', gap: 10 }}>
      {/* Two operations, in place: the board's contents and its rules. */}
      <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void add(symbolDraft);
          }}
          style={{ display: 'flex', gap: 6, alignItems: 'flex-end' }}
        >
          <label style={{ display: 'grid', gap: 3, fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)' }}>
            Add a symbol
            <input
              value={symbolDraft}
              onChange={(event) => setSymbolDraft(event.target.value.toUpperCase())}
              placeholder="XAUUSD"
              aria-label="Symbol to add"
              style={{ minHeight: 34, width: 130, padding: '0 8px', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'var(--bg)', color: 'var(--text)', fontSize: 'var(--fs-body)', fontFamily: 'ui-monospace, monospace' }}
            />
          </label>
          <button
            type="submit"
            disabled={busy === 'add' || !symbolDraft.trim()}
            style={{ minHeight: 34, padding: '0 12px', borderRadius: 'var(--r-sm)', border: '1px solid var(--accent)', background: 'var(--accent)', color: 'var(--accent-ink)', fontWeight: 700, fontSize: 'var(--fs-body)', cursor: 'pointer', display: 'inline-flex', alignItems: 'center', gap: 5 }}
          >
            <Plus size={13} aria-hidden /> Add
          </button>
        </form>

        <form
          onSubmit={(event) => {
            event.preventDefault();
            void submitAlert();
          }}
          style={{ display: 'flex', gap: 6, alignItems: 'flex-end' }}
        >
          <label style={{ display: 'grid', gap: 3, fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)' }}>
            Symbol
            <select
              value={alertSymbol || symbols[0] || ''}
              onChange={(event) => setAlertSymbol(event.target.value)}
              aria-label="Symbol to alert on"
              style={{ minHeight: 34, padding: '0 6px', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'var(--bg)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}
            >
              {symbols.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 3, fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)' }}>
            Condition
            <select
              value={alertType}
              onChange={(event) => setAlertType(event.target.value)}
              aria-label="Alert condition"
              style={{ minHeight: 34, padding: '0 6px', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'var(--bg)', color: 'var(--text)', fontSize: 'var(--fs-body)' }}
            >
              {ALERT_TYPES.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          <label style={{ display: 'grid', gap: 3, fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-faint)' }}>
            Threshold
            <input
              value={threshold}
              onChange={(event) => setThreshold(event.target.value)}
              inputMode="decimal"
              placeholder="3400"
              aria-label="Alert threshold"
              style={{ minHeight: 34, width: 100, padding: '0 8px', border: '1px solid var(--border)', borderRadius: 'var(--r-sm)', background: 'var(--bg)', color: 'var(--text)', fontSize: 'var(--fs-body)', fontVariantNumeric: 'tabular-nums' }}
            />
          </label>
          <button
            type="submit"
            disabled={!symbols.length || busy?.startsWith('alert')}
            style={{ minHeight: 34, padding: '0 12px', borderRadius: 'var(--r-sm)', border: '1px solid var(--border)', background: 'transparent', color: 'var(--text-strong)', fontWeight: 700, fontSize: 'var(--fs-body)', cursor: symbols.length ? 'pointer' : 'not-allowed' }}
          >
            Set alert
          </button>
        </form>

        <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-faint)', marginLeft: 'auto', maxWidth: 320, lineHeight: 1.5 }}>
          An alert notifies. It never places, closes or sizes an order.
        </span>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr) minmax(380px, 560px)', gap: 10, alignItems: 'stretch' }}>
        <SpatialScene
          nodes={scene.nodes}
          edges={scene.edges}
          height={height}
          describe={`Watchlist: ${symbols.length} symbols, ${rules.length} alert rules.`}
          emptyLabel="No symbols yet — add one above."
          onSelect={(id) => setRecordKey(id)}
        />
        <DrilldownInspector root={tree} initialPath={resolved}
          focusPath={resolved} height={height} onPathChange={(path) => setRecordKey(path[path.length - 1]?.id ?? null)} />
      </div>

      <div style={{ display: 'flex', gap: 16, flexWrap: 'wrap', fontSize: 'var(--fs-body)', color: 'var(--text-faint)' }}>
        <span>{symbols.length} symbols</span>
        <span>{quotedCount} quoted</span>
        {unquoted > 0 && <span>no quote for {unquoted} — drawn flat and dashed, not a price</span>}
        <span>{rules.length} alert rules</span>
        <span>{rules.filter((r) => r.status === 'paused').length} paused</span>
        {list.data?.symbols?.slice(0, 8).map((s) => (
          <button
            key={s}
            type="button"
            onClick={() => void remove(s)}
            title={`Remove ${s}`}
            style={{ display: 'inline-flex', alignItems: 'center', gap: 3, border: '1px solid var(--border)', borderRadius: 999, background: 'transparent', color: 'var(--text-dim)', fontSize: 'var(--fs-body)', padding: '2px 9px', cursor: 'pointer' }}
          >
            {s} <X size={9} aria-hidden />
          </button>
        ))}
      </div>
    </div>
  );
};

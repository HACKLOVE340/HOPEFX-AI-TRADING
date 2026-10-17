/**
 * Order detail — the blotter's dead end, opened.
 *
 * `/orders/{order_id}` already answered DELETE (cancel) and PATCH (modify), so
 * an order could be cancelled and amended through a URL that could not be read.
 * The blotter's rows had no destination at all. This page is the read: it
 * resolves the one order the row stands for, from the same collection the list
 * endpoint serves, and shows the facts the row has no room for.
 *
 * Two things it deliberately does *not* do. It does not invent a fill time: the
 * paper broker's `Order` carries one `timestamp` and no separate fill time, so
 * where the record has nothing to say the page shows an em dash rather than a
 * plausible-looking date. And it does not offer a control that pretends to
 * enforce something — cancel and modify live on the blotter, where the row they
 * act on is still in front of you.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, Receipt } from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { PayloadWorkspace } from '../components/system/PayloadWorkspace';
import { useLiveBoard } from '../hub/spatial/liveBoard';
import { EmptyState } from '../components/EmptyState';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { KeyValue, MetricStrip, Tag } from '../components/system/Data';
import { extractApiError, fmtDateTime, fmtPrice, fmtRelative } from '../lib/utils';
import { tradingApi } from '../hooks/useApi';

/** Absent, not zero — the one rule every figure on this page obeys. */
const DASH = '—';

/**
 * The order row as both readers see it.
 *
 * `id` is accepted alongside `order_id` because the list has served both: live
 * broker orders carry the order's own id, and the ledger fallback carries the
 * trade's. A page that only recognised one of them would render "not found" for
 * a row the user can see on the previous screen.
 */
interface OrderRecord {
  order_id?: string;
  id?: string;
  symbol?: string;
  side?: string;
  order_type?: string;
  type?: string;
  quantity?: number | null;
  filled_quantity?: number | null;
  price?: number | null;
  stop_price?: number | null;
  status?: string;
  created_at?: string;
  filled_at?: string;
}

/**
 * The pre-trade decision, as `GET /trading/orders/{id}/risk-decision` serves it.
 *
 * `recorded: false` is an ANSWER with a reason — the order predates the ledger,
 * or a path placed it that does not run the gates — and the response says it is
 * not a claim that nothing was checked. The panel repeats that distinction
 * rather than collapsing it into "no decision".
 */
interface GateResult {
  gate?: string;
  decision?: string;
  reason?: string;
}

interface RiskDecisionPayload {
  recorded?: boolean;
  reason?: string | null;
  not_a_claim?: string | null;
  decision?: {
    decision_id?: string;
    outcome?: string;
    refused_by?: string | null;
    decided_at?: string;
    inputs_hash?: string;
    gates?: GateResult[];
  } | null;
}

const idOf = (o: OrderRecord): string => String(o.order_id ?? o.id ?? '');

const num = (v: number | null | undefined): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

const price = (v: number | null | undefined): string => {
  const n = num(v);
  return n === null ? DASH : fmtPrice(n);
};

const qty = (v: number | null | undefined): string => {
  const n = num(v);
  return n === null ? DASH : fmtPrice(n, 4).replace(/0+$/, '').replace(/\.$/, '');
};

/** Notional, only when both halves are known. Half a notional is not a figure. */
const notional = (q: number | null | undefined, p: number | null | undefined): string => {
  const quantity = num(q);
  const px = num(p);
  if (quantity === null || px === null) return DASH;
  const value = quantity * px;
  return `$${fmtPrice(value, 2)}`;
};

const OrderDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [order, setOrder] = useState<OrderRecord | null>(null);
  // The pre-trade decision behind this order. The endpoint answers `recorded:
  // false` with a reason when nothing was recorded, which is an answer; a failed
  // read is held separately so the board can say the read failed rather than
  // drawing the absence of a decision.
  const [decision, setDecision] = useState<RiskDecisionPayload | null>(null);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [state, setState] = useState<'loading' | 'loaded' | 'closed-not-found' | 'forbidden' | 'error'>('loading');
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!id) {
      setState('closed-not-found');
      return;
    }
    setState('loading');
    setError(null);
    try {
      const res = await tradingApi.order(id);
      const record = res.data as OrderRecord | null;
      // A 200 with an empty body is not a record. Treat it as absent rather
      // than rendering a page of dashes that implies an order exists.
      if (!record || (!record.order_id && !record.id && !record.symbol)) {
        setOrder(null);
        setState('closed-not-found');
        return;
      }
      setOrder(record);
      setState('loaded');
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      // 404 is the answer for "not yours" as well as "does not exist", so the
      // copy below must not tell the user which one it was.
      setState(status === 404 ? 'closed-not-found' : status === 403 ? 'forbidden' : 'error');
      setError(extractApiError(err, 'Order could not be loaded'));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  // Read once the order resolves. A refusal is not an error and not a reason to
  // hide the order: the order page still has its record, and the board draws the
  // decision source in whichever state it reached.
  useEffect(() => {
    if (!id || !order) return;
    let cancelled = false;
    setDecision(null);
    setDecisionError(null);
    tradingApi
      .orderRiskDecision(id)
      .then((res) => {
        if (!cancelled) setDecision(res.data as RiskDecisionPayload);
      })
      .catch((err: unknown) => {
        if (!cancelled) setDecisionError(extractApiError(err, 'the decision read failed'));
      });
    return () => {
      cancelled = true;
    };
  }, [id, order]);

  const board = useLiveBoard({
    id: 'order-detail',
    title: 'Order board',
    subtitle: 'order → the gate that decided it → the exchange that answered',
    sources: [
      {
        id: 'order',
        label: 'Order record',
        endpoint: `/api/trading/orders/${encodeURIComponent(id ?? '')}`,
        note: 'the same read this page made to draw the figures above',
      },
      {
        id: 'decision',
        label: decisionError ? 'Pre-trade decision — read failed' : 'Pre-trade decision',
        endpoint: `/api/trading/orders/${encodeURIComponent(id ?? '')}/risk-decision`,
        note: decisionError ?? 'recorded: false is an answer with a reason, not a missing decision',
      },
    ],
  });

  const crumbs = [
    { label: 'Orders', href: '/orders' },
    { label: order ? `${order.symbol ?? 'Order'} ${idOf(order).slice(0, 8)}` : 'Order' },
  ];

  if (!order) {
    const title = state === 'loading'
      ? 'Checking this order'
      : state === 'forbidden'
        ? 'Order access is not permitted'
        : state === 'error'
          ? 'Order could not be loaded'
          : 'That order is not on this account';
    const description = state === 'loading'
      ? (id ? `Asking the order source for ${id}…` : 'Checking the order link…')
      : state === 'forbidden'
        ? 'The orders API refused access to this account. No order state is shown.'
        : state === 'error'
          ? error ?? 'The order source failed before it could confirm the order.'
          : id
            ? `No order on this account matches ${id}. It may have been removed, or it may belong to another account.`
            : 'No order was named in the link.';
    return (
      <PageShell title="Order" width="standard" breadcrumbs={crumbs}>
        <Surface>
          <EmptyState
            icon={Receipt}
            title={title}
            description={description}
            links={[
              { label: 'All orders', href: '/orders' },
              { label: 'Open ticket', href: '/trade' },
            ]}
          />
          {(state === 'error' || state === 'forbidden') && (
            <div className="border-t border-hairline px-card py-s3 text-label text-dim" role="alert">
              {state === 'forbidden' ? 'Access was denied by the orders API.' : 'The source request failed.'}{' '}
              <button type="button" className="underline cursor-pointer" onClick={() => void load()}>
                Try again
              </button>
            </div>
          )}
        </Surface>
      </PageShell>
    );
  }

  const ordered = num(order.quantity);
  const filled = num(order.filled_quantity);
  const remaining = ordered !== null && filled !== null ? Math.max(ordered - filled, 0) : null;
  const status = (order.status ?? '').toLowerCase();
  const side = (order.side ?? '').toLowerCase();

  return (
    <PageShell
      width="wide"
      title={`${order.symbol ?? DASH} ${status ? status.toUpperCase() : ''}`.trim()}
      subtitle={`${side ? side.toUpperCase() : 'Order'} · ${order.order_type ?? order.type ?? 'order'} · placed ${fmtRelative(order.created_at)}`}
      breadcrumbs={crumbs}
      badge={<Tag tone={status === 'filled' ? 'gain' : status === 'cancelled' || status === 'rejected' ? 'loss' : 'neutral'}>{status || 'unknown'}</Tag>}
      actions={
        <Link
          to="/orders"
          className="inline-flex min-h-touch items-center gap-s2 rounded-sm2 border border-edge px-s4
                     text-label font-semibold text-ink no-underline transition-colors duration-fast
                     ease-out hover:border-accent focus-visible:outline-none focus-visible:ring-2
                     focus-visible:ring-focus"
        >
          <ArrowLeft size={13} strokeWidth={2} aria-hidden />
          All orders
        </Link>
      }
    >
      {/* The number the row could not fit: ordered against filled. */}
      <Surface tone="raised">
        <div className="flex flex-wrap items-start justify-between gap-s4 p-card">
          <div className="flex flex-col gap-s1">
            <span className="font-mono text-micro uppercase tabular-nums text-faint">{idOf(order)}</span>
            <span className="text-label text-dim">Filled of ordered</span>
          </div>
          <div className="text-right">
            <div className="font-mono text-hero font-bold tabular-nums text-strong">
              {qty(filled)} <span className="text-dim">/</span> {qty(ordered)}
            </div>
            <div className="mt-s1 font-mono text-micro tabular-nums text-faint">
              {remaining === null
                ? 'Remaining is not derivable from this record'
                : remaining > 0
                  ? `${qty(remaining)} still working`
                  : 'Fully filled'}
            </div>
          </div>
        </div>
      </Surface>

      <MetricStrip
        items={[
          { label: 'Ordered', value: qty(ordered) },
          { label: 'Filled', value: qty(filled) },
          {
            label: 'Remaining',
            value: remaining === null ? DASH : qty(remaining),
            sub: remaining === null ? 'needs both quantities' : undefined,
          },
          { label: 'Fill price', value: price(order.price) },
          { label: 'Notional', value: notional(filled ?? ordered, order.price), sub: 'at the fill price' },
        ]}
      />

      {/* The record as a place, not a paragraph: the order node opens into the gate that
          decided it and the exchange bodies both reads returned. Built from the payloads
          this page already holds — it performs no request of its own. */}
      <PayloadWorkspace config={board} testId="order-detail-workspace" height={240} />

      <div className="grid gap-grid [grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr))]">
        <Surface title="Order" titleId="od-order">
          <KeyValue
            rows={[
              { label: 'Instrument', value: order.symbol ?? DASH },
              { label: 'Side', value: side ? side.toUpperCase() : DASH, tone: side === 'sell' ? 'loss' : side === 'buy' ? 'gain' : 'neutral' },
              { label: 'Type', value: (order.order_type ?? order.type ?? DASH).toString().toUpperCase() },
              { label: 'Status', value: status ? status.toUpperCase() : DASH },
              { label: 'Stop attached', value: price(order.stop_price), tone: 'loss' },
              { label: 'Placed', value: fmtDateTime(order.created_at) },
            ]}
          />
        </Surface>


        <Surface title="The gate that decided it" titleId="od-gate">
          {decisionError ? (
            <SurfaceBody className="text-label text-dim" role="status">
              The pre-trade decision ledger could not be read: {decisionError}. That is a failed
              read, not a claim that no gate ran.
            </SurfaceBody>
          ) : decision === null ? (
            <SurfaceBody className="text-label text-dim" role="status">
              Reading the pre-trade decision that permitted this order…
            </SurfaceBody>
          ) : decision.recorded === false ? (
            <SurfaceBody className="text-label text-dim" role="status">
              No pre-trade decision is linked to this order — {decision.reason ?? 'the ledger recorded none'}.
              {decision.not_a_claim ? ` ${decision.not_a_claim}.` : ''}
            </SurfaceBody>
          ) : (
            <>
              <KeyValue
                rows={[
                  {
                    label: 'Outcome',
                    value: (decision.decision?.outcome ?? DASH).toUpperCase(),
                    tone: decision.decision?.outcome === 'refused' ? 'loss' : 'gain',
                  },
                  { label: 'Refused by', value: decision.decision?.refused_by ?? DASH },
                  { label: 'Decided', value: decision.decision?.decided_at ? fmtDateTime(decision.decision.decided_at) : DASH },
                  { label: 'Gates run', value: String(decision.decision?.gates?.length ?? DASH) },
                  {
                    label: 'Inputs hash',
                    value: decision.decision?.inputs_hash ? `${decision.decision.inputs_hash.slice(0, 16)}…` : DASH,
                  },
                ]}
              />
              {decision.decision?.gates?.length ? (
                <ul className="m-0 list-none border-t border-hairline" style={{ padding: 0 }} aria-label="Every gate in this decision">
                  {decision.decision.gates.map((g) => (
                    <li
                      key={`${g.gate}-${g.decision}`}
                      className="flex flex-wrap items-baseline justify-between gap-s2 border-b border-hairline px-card py-row text-label"
                    >
                      <span className="font-semibold text-strong">{g.gate ?? DASH}</span>
                      <span className={g.decision === 'refuse' ? 'text-loss' : g.decision === 'warn' ? 'text-warn' : 'text-gain'}>
                        {(g.decision ?? DASH).toUpperCase()}
                      </span>
                      <span className="w-full text-micro text-dim">{g.reason || 'no reason recorded'}</span>
                    </li>
                  ))}
                </ul>
              ) : null}
            </>
          )}
        </Surface>

        <Surface title="Fill" titleId="od-fill">
          <KeyValue
            rows={[
              { label: 'Ordered quantity', value: qty(ordered) },
              { label: 'Filled quantity', value: qty(filled) },
              { label: 'Remaining', value: remaining === null ? DASH : qty(remaining) },
              { label: 'Average price', value: price(order.price) },
              { label: 'Notional filled', value: notional(filled, order.price) },
              { label: 'Filled at', value: order.filled_at ? fmtDateTime(order.filled_at) : DASH },
            ]}
          />
          <SurfaceBody className="border-t border-hairline text-micro text-dim">
            A dash means the source did not record the value — this page never prints a zero in its
            place, because on an order record a zero filled quantity and an unrecorded one are
            different facts. Where the broker's own record carries no separate fill time, none is
            shown rather than inferred from the placement time.
          </SurfaceBody>
        </Surface>
      </div>
    </PageShell>
  );
};

export default OrderDetail;

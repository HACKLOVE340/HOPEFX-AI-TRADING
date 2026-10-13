/**
 * Trade detail — one closed trade, and the journal entry written about it.
 *
 * The journal lists trades as rows. A row can carry the symbol, the side and a
 * P&L, and nothing else: not the two prices the result came from, not the hold
 * time, not the note the trader wrote about it. Those are the reasons to open a
 * trade at all, and until this route they had no page.
 *
 * The record comes from `GET /api/journal/trades/{trade_id}`, which already
 * existed and already returns 404 for a trade that is not the caller's. This
 * page adds the read, not a second source of truth, and it is read-only: the
 * journal's own editor remains the one place a note is written, so an edit made
 * here could not disagree with an edit made there.
 */

import React, { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, BookOpen } from 'lucide-react';

import { PageShell } from '../components/system/PageShell';
import { EmptyState } from '../components/EmptyState';
import { Surface, SurfaceBody } from '../components/system/Surface';
import { KeyValue, MetricStrip, Tag, toneOf } from '../components/system/Data';
import { extractApiError, fmtDateTime, fmtPnl, fmtPrice, fmtRelative } from '../lib/utils';
import { journalApi } from '../hooks/useApi';

const DASH = '—';

interface TradeRecord {
  trade_id: string;
  symbol: string;
  side: string;
  entry_price: number;
  exit_price?: number | null;
  size: number;
  pnl?: number | null;
  opened_at: string;
  closed_at?: string | null;
  notes?: string;
  tags?: string[];
  emotion?: string | null;
  followed_rules?: boolean;
  rule_deviation?: string | null;
  screenshot_url?: string | null;
  created_at?: string;
  updated_at?: string;
}

const num = (v: number | null | undefined): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null;

const price = (v: number | null | undefined): string => {
  const n = num(v);
  return n === null ? DASH : fmtPrice(n);
};

const pnl = (v: number | null | undefined): string => {
  const n = num(v);
  return n === null ? DASH : fmtPnl(n);
};

/** Held time, computed only from two recorded endpoints. Otherwise absent. */
const held = (opened?: string | null, closed?: string | null): string => {
  if (!opened || !closed) return DASH;
  const from = new Date(opened).getTime();
  const to = new Date(closed).getTime();
  if (Number.isNaN(from) || Number.isNaN(to)) return DASH;
  const mins = Math.round((to - from) / 60000);
  if (mins < 0) return DASH;
  if (mins < 60) return `${mins}m`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ${mins % 60}m`;
  return `${Math.floor(hrs / 24)}d ${hrs % 24}h`;
};

const TradeDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const [trade, setTrade] = useState<TradeRecord | null>(null);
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
      const res = await journalApi.trade(id);
      const record = res.data as TradeRecord | null;
      if (!record || !record.trade_id) {
        setTrade(null);
        setState('closed-not-found');
        return;
      }
      setTrade(record);
      setState('loaded');
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      setState(status === 404 ? 'closed-not-found' : status === 403 ? 'forbidden' : 'error');
      setError(extractApiError(err, 'Trade could not be loaded'));
    }
  }, [id]);

  useEffect(() => {
    void load();
  }, [load]);

  const crumbs = [
    { label: 'Journal', href: '/journal' },
    { label: trade ? `${trade.symbol} ${String(trade.trade_id).slice(0, 8)}` : 'Trade' },
  ];

  if (!trade) {
    const title = state === 'loading'
      ? 'Checking this trade'
      : state === 'forbidden'
        ? 'Trade access is not permitted'
        : state === 'error'
          ? 'Trade could not be loaded'
          : 'That trade is not in this journal';
    const description = state === 'loading'
      ? (id ? `Asking the journal for ${id}…` : 'Checking the trade link…')
      : state === 'forbidden'
        ? 'The journal API refused access to this account. No trade state is shown.'
        : state === 'error'
          ? error ?? 'The journal request failed before it could confirm the trade.'
          : id
            ? `No journal entry matches ${id}. It may have been removed, or it may belong to another account.`
            : 'No trade was named in the link.';
    return (
      <PageShell title="Trade" width="standard" breadcrumbs={crumbs}>
        <Surface>
          <EmptyState
            icon={BookOpen}
            title={title}
            description={description}
            links={[
              { label: 'Trade journal', href: '/journal' },
              { label: 'All orders', href: '/orders' },
            ]}
          />
          {(state === 'error' || state === 'forbidden') && (
            <div className="border-t border-hairline px-card py-s3 text-label text-dim" role="alert">
              {state === 'forbidden' ? 'Access was denied by the journal API.' : 'The source request failed.'}{' '}
              <button type="button" className="underline cursor-pointer" onClick={() => void load()}>
                Try again
              </button>
            </div>
          )}
        </Surface>
      </PageShell>
    );
  }

  const result = num(trade.pnl);
  const side = (trade.side ?? '').toLowerCase();
  const tags = trade.tags ?? [];

  return (
    <PageShell
      width="wide"
      title={`${trade.symbol} ${side ? side.toUpperCase() : ''}`.trim()}
      subtitle={`closed ${fmtRelative(trade.closed_at ?? trade.opened_at)} · held ${held(trade.opened_at, trade.closed_at)}`}
      breadcrumbs={crumbs}
      badge={<Tag tone={toneOf(result)}>{result === null ? 'no result recorded' : pnl(result)}</Tag>}
      actions={
        <Link
          to="/journal"
          className="inline-flex min-h-touch items-center gap-s2 rounded-sm2 border border-edge px-s4
                     text-label font-semibold text-ink no-underline transition-colors duration-fast
                     ease-out hover:border-accent focus-visible:outline-none focus-visible:ring-2
                     focus-visible:ring-focus"
        >
          <ArrowLeft size={13} strokeWidth={2} aria-hidden />
          Trade journal
        </Link>
      }
    >
      <Surface tone="raised">
        <div className="flex flex-wrap items-start justify-between gap-s4 p-card">
          <div className="flex flex-col gap-s1">
            <span className="font-mono text-micro uppercase tabular-nums text-faint">
              {trade.trade_id} · size {fmtPrice(trade.size, 4)}
            </span>
            <span className="text-label text-dim">Realised on the closed trade</span>
          </div>
          <div className="text-right">
            <div
              className={`font-mono text-hero font-bold tabular-nums ${
                toneOf(result) === 'gain' ? 'text-gain' : toneOf(result) === 'loss' ? 'text-loss' : 'text-strong'
              }`}
            >
              {pnl(result)}
            </div>
            <div className="mt-s1 font-mono text-micro tabular-nums text-faint">
              {num(trade.exit_price) === null
                ? 'No exit price is recorded for this trade'
                : `${price(trade.entry_price)} → ${price(trade.exit_price)}`}
            </div>
          </div>
        </div>
      </Surface>

      <MetricStrip
        items={[
          { label: 'Entry', value: price(trade.entry_price) },
          { label: 'Exit', value: price(trade.exit_price) },
          { label: 'Size', value: fmtPrice(trade.size, 4) },
          { label: 'Realised', value: pnl(result), tone: toneOf(result) },
          { label: 'Held', value: held(trade.opened_at, trade.closed_at) },
        ]}
      />

      <div className="grid gap-grid [grid-template-columns:repeat(auto-fit,minmax(min(300px,100%),1fr))]">
        <Surface title="Execution" titleId="td-execution">
          <KeyValue
            rows={[
              { label: 'Instrument', value: trade.symbol },
              { label: 'Side', value: side ? side.toUpperCase() : DASH, tone: side === 'short' ? 'loss' : side === 'long' ? 'gain' : 'neutral' },
              { label: 'Size', value: fmtPrice(trade.size, 4) },
              { label: 'Entry price', value: price(trade.entry_price) },
              { label: 'Exit price', value: price(trade.exit_price) },
              { label: 'Opened', value: fmtDateTime(trade.opened_at) },
              { label: 'Closed', value: trade.closed_at ? fmtDateTime(trade.closed_at) : DASH },
              { label: 'Held', value: held(trade.opened_at, trade.closed_at) },
            ]}
          />
        </Surface>

        <Surface title="What the trader recorded" titleId="td-journal">
          <KeyValue
            rows={[
              { label: 'Realised', value: pnl(result), tone: toneOf(result) },
              { label: 'Emotion', value: trade.emotion || DASH },
              {
                label: 'Followed the rules',
                value: trade.followed_rules === undefined ? DASH : trade.followed_rules ? 'Yes' : 'No',
                tone: trade.followed_rules === false ? 'warn' : 'neutral',
              },
              { label: 'Deviation', value: trade.rule_deviation || DASH },
              { label: 'Tags', value: tags.length ? tags.join(', ') : DASH },
            ]}
          />
          <SurfaceBody className="border-t border-hairline">
            <div className="text-label text-dim">Notes</div>
            <p className="mt-s2 whitespace-pre-wrap text-body text-ink">
              {trade.notes && trade.notes.trim() ? trade.notes : `${DASH} no note was written for this trade`}
            </p>
            {trade.screenshot_url && (
              <a
                href={trade.screenshot_url}
                target="_blank"
                rel="noreferrer noopener"
                className="mt-s3 inline-flex min-h-touch items-center text-label font-semibold text-accent underline"
              >
                Open the attached screenshot
              </a>
            )}
          </SurfaceBody>
        </Surface>
      </div>
    </PageShell>
  );
};

export default TradeDetail;

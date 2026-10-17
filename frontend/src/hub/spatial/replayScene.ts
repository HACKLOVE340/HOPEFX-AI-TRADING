/**
 * replayScene.ts — replay sessions as records you can advance, not cards you can only select.
 *
 * This page is the *practice* surface: a session is a replay of historical bars, a step advances it
 * one bar, and a practice ticket is recorded against it. Nothing here reaches a broker. The board
 * therefore draws sessions by the bars they hold, groups them by the status the engine reports, and
 * lets a reader open a session to its bars, its practice trades, the exact payload — and act (step,
 * run, play, pause, delete) from the record itself.
 *
 * No edge is drawn between sessions: none of them delegates to another, and the platform records no
 * such relation.
 */
import type { DrillField, DrillNode } from './drill';
import { payloadTree } from './drill';
import type { SpatialNode } from './SpatialScene';

export interface ApiReplayTrade {
  readonly trade_id?: string;
  readonly side?: string;
  readonly entry_price?: number | null;
  readonly exit_price?: number | null;
  readonly size?: number | null;
  readonly pnl?: number | null;
  readonly status?: string | null;
  readonly opened_at?: string | null;
  readonly closed_at?: string | null;
}

export interface ApiReplayBar {
  readonly time?: number;
  readonly open?: number;
  readonly high?: number;
  readonly low?: number;
  readonly close?: number;
  readonly volume?: number;
}

export interface ApiReplaySession {
  readonly session_id: string;
  readonly symbol?: string;
  readonly timeframe?: string;
  readonly start_date?: string;
  readonly end_date?: string;
  readonly current_bar?: number;
  readonly total_bars?: number;
  readonly status?: string;
  readonly current_price?: number;
  readonly equity?: number;
  readonly pnl?: number;
  readonly trades?: readonly ApiReplayTrade[];
  readonly bars?: readonly ApiReplayBar[];
  readonly created_at?: string;
}

export interface ReplayActions {
  readonly step: (id: string) => void;
  readonly run: (id: string) => void;
  readonly play: (id: string) => void;
  readonly pause: (id: string) => void;
  readonly delete: (id: string) => void;
}

const f = (key: string, label: string, value: string | number | boolean | null, extra: Partial<DrillField> = {}): DrillField => ({
  key,
  label,
  value,
  ...extra,
});

const num = (value: number | null | undefined, digits = 5): string | null =>
  typeof value === 'number' && Number.isFinite(value) ? value.toFixed(digits) : null;

const sideOf = (session: ApiReplaySession): 'idle' | 'playing' | 'paused' | 'finished' =>
  session.status === 'playing' || session.status === 'paused' || session.status === 'finished' ? session.status : 'idle';

export function sceneFromReplay(sessions: readonly ApiReplaySession[]): { nodes: SpatialNode[]; edges: [] } {
  const rank = { playing: -0.9, paused: -0.3, idle: 0.3, finished: 0.9 } as const;
  const nodes: SpatialNode[] = sessions.map((session, index) => {
    const bars = session.total_bars ?? 0;
    const status = sideOf(session);
    const lane = sessions.length === 1 ? 0 : index - (sessions.length - 1) / 2;
    return {
      id: `replay:${session.session_id}`,
      label: `${session.symbol ?? 'session'} · ${session.timeframe ?? '—'}`,
      kind: status === 'finished' ? 'risk' : status === 'playing' ? 'action' : 'session',
      position: { x: lane * 0.55, y: rank[status], z: (index % 3) * 0.1 },
      size: Math.min(17, 7 + bars / 120),
      metric: `${status} · bar ${session.current_bar ?? 0}/${bars}`,
      measured: bars > 0,
    };
  });
  return { nodes, edges: [] };
}

export function drillFromReplay(
  sessions: readonly ApiReplaySession[],
  actions: ReplayActions,
): DrillNode {
  const counts = {
    idle: sessions.filter((s) => sideOf(s) === 'idle').length,
    playing: sessions.filter((s) => sideOf(s) === 'playing').length,
    paused: sessions.filter((s) => sideOf(s) === 'paused').length,
    finished: sessions.filter((s) => sideOf(s) === 'finished').length,
  };
  const tradeCount = sessions.reduce((total, s) => total + (s.trades?.length ?? 0), 0);

  const sessionNode = (session: ApiReplaySession): DrillNode => {
    const id = `replay:${session.session_id}`;
    const bars = session.bars ?? [];
    const trades = session.trades ?? [];
    const lastBar = bars.length ? bars[bars.length - 1] : undefined;
    const status = sideOf(session);
    return {
      id,
      title: `${session.symbol ?? 'session'} · ${session.timeframe ?? '—'}`,
      subtitle: `${status} · bar ${session.current_bar ?? 0}/${session.total_bars ?? 0} · ${trades.length} practice trade${trades.length === 1 ? '' : 's'}`,
      kind: 'session',
      measured: (session.total_bars ?? 0) > 0,
      fields: [
        f('id', 'session id', session.session_id, { mono: true }),
        f('status', 'engine status', status, { tone: status === 'finished' ? 'warn' : undefined }),
        f('symbol', 'symbol', session.symbol ?? null),
        f('timeframe', 'timeframe', session.timeframe ?? null),
        f('window', 'window', session.start_date || session.end_date ? `${session.start_date ?? '—'} → ${session.end_date ?? '—'}` : null, { mono: true }),
        f('bar', 'bar', `${session.current_bar ?? 0} / ${session.total_bars ?? 0}`, { mono: true }),
        f('price', 'current price', num(session.current_price), { mono: true }),
        f('equity', 'equity', num(session.equity, 2), { mono: true }),
        f('pnl', 'pnl', num(session.pnl, 2), { mono: true }),
        f('bars', 'bars loaded', bars.length, { mono: true }),
        f('trades', 'practice trades', trades.length, { mono: true }),
        f('created', 'created', session.created_at ?? null, { mono: true }),
      ],
      children: [
        {
          id: `${id}:bars`,
          title: 'Bars',
          subtitle: bars.length
            ? `${bars.length} loaded · showing first and last`
            : `no bar array in this payload · engine total ${session.total_bars ?? 0} bars`,
          kind: 'series',
          measured: bars.length > 0,
          fields: [
            f('count', 'bars', bars.length, { mono: true }),
            f('first', 'first bar', bars[0]?.time != null ? new Date((bars[0].time as number) * 1000).toISOString() : null, { mono: true }),
            f('last', 'last bar', lastBar?.time != null ? new Date((lastBar.time as number) * 1000).toISOString() : null, { mono: true }),
          ],
          children: bars.length
            ? [
                payloadTree('first bar', bars[0], `${id}:bars:first`),
                payloadTree('last bar', lastBar, `${id}:bars:last`),
              ]
            : [],
          leafReason: bars.length
            ? undefined
            : `This payload carries no bar array. The engine reports ${session.total_bars ?? 0} total bars for the session, so the summary names the history even though the list response does not ship it.`, 
        },
        {
          id: `${id}:trades`,
          title: 'Practice trades',
          subtitle: trades.length ? `${trades.length} recorded` : 'none recorded',
          kind: 'ledger',
          measured: trades.length > 0,
          fields: [f('count', 'trades', trades.length, { mono: true })],
          children: trades.map((trade, index) => ({
            id: `${id}:trade:${trade.trade_id ?? index}`,
            title: trade.trade_id ?? `trade ${index}`,
            subtitle: `${trade.side ?? 'side?'} ${trade.size ?? '—'} · entry ${num(trade.entry_price) ?? '—'} · ${trade.status ?? 'status not stated'}`,
            kind: 'trade',
            measured: true,
            fields: [
              f('side', 'side', trade.side ?? null),
              f('size', 'size', trade.size ?? null, { mono: true }),
              f('entry', 'entry', num(trade.entry_price), { mono: true }),
              f('exit', 'exit', num(trade.exit_price), { mono: true }),
              f('pnl', 'pnl', num(trade.pnl, 2), { mono: true }),
              f('status', 'status', trade.status ?? null),
              f('opened', 'opened', trade.opened_at ?? null, { mono: true }),
              f('closed', 'closed', trade.closed_at ?? null, { mono: true }),
            ],
            children: [payloadTree('as recorded', trade, `${id}:trade:${trade.trade_id ?? index}/raw`)],
            leafReason: 'A practice trade inside the replay. It never reached a broker.',
          })),
          leafReason: trades.length
            ? undefined
            : 'No practice trade has been recorded in this session. That is a fact of the engine, not an empty table.',
        },
        // Arrays are elided here and *labelled as elided*: a session can hold hundreds of bars, and
        // a level list of them is not a record, it is a wall. The Bars and Trades records above hold
        // the real entries and the exact payload slices.
        payloadTree('payload — arrays elided', { ...session, bars: `${bars.length} bars`, trades: `${trades.length} trades` }, `${id}:raw`),
      ],
      leafReason: undefined,
      actions: [
        { id: 'step', label: 'Step 1 bar', run: () => actions.step(session.session_id) },
        { id: 'run', label: 'Run 10 bars', run: () => actions.run(session.session_id) },
        { id: 'play', label: 'Play', run: () => actions.play(session.session_id) },
        { id: 'pause', label: 'Pause', run: () => actions.pause(session.session_id) },
        { id: 'delete', label: 'Delete', run: () => actions.delete(session.session_id) },
      ],
    };
  };

  return {
    id: 'replay',
    title: 'Replay',
    subtitle: `${sessions.length} session${sessions.length === 1 ? '' : 's'} · ${tradeCount} practice trade${tradeCount === 1 ? '' : 's'}`,
    kind: 'replay',
    measured: true,
    fields: [
      f('sessions', 'sessions', sessions.length, { mono: true }),
      f('idle', 'idle', counts.idle, { mono: true }),
      f('playing', 'playing', counts.playing, { mono: true }),
      f('paused', 'paused', counts.paused, { mono: true }),
      f('finished', 'finished', counts.finished, { mono: true }),
      f('trades', 'practice trades', tradeCount, { mono: true }),
      f('edges', 'relations drawn', 0, {
        mono: true,
        source: 'sessions do not delegate to one another, so the board draws no edge between them',
      }),
    ],
    children: (['playing', 'paused', 'idle', 'finished'] as const).flatMap((status): DrillNode[] => {
      const members = sessions.filter((session) => sideOf(session) === status);
      if (members.length === 0) return [];
      const title = status.charAt(0).toUpperCase() + status.slice(1);
      return [{
        id: `replay:group:${status}`,
        title,
        subtitle: `${members.length} session${members.length === 1 ? '' : 's'}`,
        kind: 'group',
        measured: status !== 'idle',
        fields: [f('count', 'sessions', members.length, { mono: true }), f('status', 'status', status)],
        children: members.map(sessionNode),
      }];
    }),
    leafReason: sessions.length
      ? undefined
      : 'No replay session exists yet. Create one with the form below; this record will open it in place.',
  };
}

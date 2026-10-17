/**
 * Replay page — historical market replay with step-by-step bar-by-bar playback.
 *
 * Wires to:
 *   GET  /api/replay/sessions           — list replay sessions
 *   POST /api/replay/sessions           — create session
 *   POST /api/replay/sessions/{id}/step — advance one bar
 *   POST /api/replay/sessions/{id}/run  — run N bars
 *   GET  /api/replay/sessions/{id}      — session state
 *   DELETE /api/replay/sessions/{id}    — delete session
 *   POST /api/replay/sessions/{id}/play · pause · resume · stop
 *   POST /api/replay/sessions/{id}/speed
 *   POST /api/replay/sessions/{id}/orders — a practice order
 *
 * Two kinds of playback, and the screen names them apart:
 *
 *   * **this browser's stepping** — `Step` and `Run N bars` call `/step` and
 *     `/run`, and the "Play" button below is a local interval that keeps calling
 *     `/step`. Nothing moves while the tab is closed;
 *   * **the engine's transport** — `play`/`pause`/`resume`/`stop`/`speed` drive
 *     the session's own server-side loop, which is why they are a separate block
 *     with a separate status line.
 *
 * The session's states come from `replay.models.ReplayState`:
 * `idle | playing | paused | finished`. This file used to describe them as
 * `created | running | paused | completed`, and guarded every finished-session
 * check on `'completed'` — a string the server never sends, so the guards never
 * fired and the "session finished" notice never rendered. The vocabulary here is
 * the server's.
 *
 * And a stop is not a protection this engine can offer: `/orders` accepts
 * `stop_loss` / `take_profit`, records them on the trade and returns
 * `stops_enforced: false`, because the replay engine fills practice orders at a
 * bar's close and runs no trigger loop. The ticket says so.
 *
 * Requires: enterprise plan
 */

import React, { useState, useCallback, useMemo, useRef, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { replayApi } from '../hooks/useApi';
import { useTradeableSymbols } from '../hooks/useTradeableSymbols';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { ActionBanner } from '../components/ActionBanner';
import { ReplayWorkspace } from '../components/system/ReplayWorkspace';
import {
  AlertTriangle, BarChart3, Bot, Check, Gauge, NotebookPen, Pause, Play, Rewind, SkipForward, Square,
  TrendingUp, X,
} from 'lucide-react';
// Playback speed options (ms between auto-step ticks)
/** 1× — the speed used if an index somehow falls outside SPEED_OPTIONS. */
const DEFAULT_SPEED_MS = 500;

/** The practice-ticket fields: the same shape as the create form's. */
const ticketField: React.CSSProperties = {
  display: 'block', marginTop: 4, background: 'var(--raised)', border: '1px solid var(--border-strong)',
  borderRadius: 6, padding: '6px 8px', color: 'var(--text)', fontSize: 'var(--fs-body)', fontFamily: 'inherit',
};

/** Interval for a speed index. The callers all clamp their index, but the
    compiler cannot see that under noUncheckedIndexedAccess (audit #38). */
const speedMs = (i: number): number => SPEED_OPTIONS[i]?.ms ?? DEFAULT_SPEED_MS;

const SPEED_OPTIONS: { label: string; ms: number }[] = [
  { label: '0.25×', ms: 2000 },
  { label: '0.5×',  ms: 1000 },
  { label: '1×',    ms: 500  },
  { label: '2×',    ms: 250  },
  { label: '4×',    ms: 125  },
  { label: '8×',    ms: 60   },
];

// ── Types ─────────────────────────────────────────────────────────────────────

interface ReplaySession {
  session_id: string;
  symbol: string;
  timeframe: string;
  start_date: string;
  end_date: string;
  current_bar: number;
  total_bars: number;
  status: 'idle' | 'playing' | 'paused' | 'finished';
  current_price: number;
  equity: number;
  pnl: number;
  trades: ReplayTrade[];
  bars: OHLCBar[];
  created_at: string;
}

interface OHLCBar {
  time: number;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
}

interface ReplayTrade {
  trade_id: string;
  side: 'buy' | 'sell';
  entry_price: number;
  exit_price: number | null;
  size: number;
  pnl: number | null;
  bar_opened: number;
  bar_closed: number | null;
}

// replayApi is imported from hooks/useApi

// ── Mini OHLC chart ───────────────────────────────────────────────────────────

function MiniChart({ bars, currentBar }: { bars: OHLCBar[]; currentBar: number }) {
  if (!bars.length) return (
    <div style={{ height: 200, display: 'flex', alignItems: 'center', justifyContent: 'center',
      color: 'var(--text-faint)', fontSize: 'var(--fs-body)'}}>No bars loaded</div>
  );

  const visible = bars.slice(Math.max(0, currentBar - 60), currentBar + 1);
  if (visible.length < 2) return null;

  const W = 700; const H = 180;
  const highs  = visible.map(b => b.high);
  const lows   = visible.map(b => b.low);
  const maxH   = Math.max(...highs);
  const minL   = Math.min(...lows);
  const range  = maxH - minL || 1;
  const barW   = W / visible.length;

  const scaleY = (v: number) => H - ((v - minL) / range) * H;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 200, background: 'var(--bg)', borderRadius: 8 }}>
      {visible.map((b, i) => {
        const x    = i * barW + barW * 0.1;
        const bw   = barW * 0.8;
        const bull = b.close >= b.open;
        const col  = bull ? 'var(--gain)' : 'var(--loss)';
        const oY   = scaleY(b.open);
        const cY   = scaleY(b.close);
        const hY   = scaleY(b.high);
        const lY   = scaleY(b.low);
        const bodyTop = Math.min(oY, cY);
        const bodyH   = Math.max(Math.abs(cY - oY), 1);
        return (
          <g key={i}>
            <line x1={x + bw / 2} y1={hY} x2={x + bw / 2} y2={lY} stroke={col} strokeWidth={1} />
            <rect x={x} y={bodyTop} width={bw} height={bodyH} fill={col} />
          </g>
        );
      })}
      {/* Current bar marker */}
      <line x1={W - barW / 2} y1={0} x2={W - barW / 2} y2={H}
        stroke="var(--warn)" strokeWidth={1} strokeDasharray="3,3" />
    </svg>
  );
}

// ── Session card ──────────────────────────────────────────────────────────────

function SessionCard({ session, selected, onClick }: {
  session: ReplaySession; selected: boolean; onClick: () => void;
}) {
  const pct = session.total_bars > 0 ? (session.current_bar / session.total_bars) * 100 : 0;
  // The list payload is a summary: it carries the cursor and the counts but not the session window.
  // The card called `.slice` on those fields and took the whole page down once the list could
  // actually render (F-245). State the absence instead — the player, fed by the detail payload,
  // shows the window when the session is opened.
  const start = typeof session.start_date === 'string' ? session.start_date.slice(0, 10) : null;
  const end = typeof session.end_date === 'string' ? session.end_date.slice(0, 10) : null;
  const pnl = typeof session.pnl === 'number' && Number.isFinite(session.pnl) ? session.pnl : null;
  return (
    <div onClick={onClick} style={{
      background: selected ? '#1a2744' : 'var(--raised)',
      border: `1px solid ${selected ? 'var(--link)' : 'var(--border-strong)'}`,
      borderRadius: 10, padding: '14px 16px', cursor: 'pointer',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 6 }}>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>
          {session.symbol} · {session.timeframe}
        </span>
        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
          {session.current_bar}/{session.total_bars} bars
        </span>
      </div>
      <div style={{ height: 4, background: 'var(--surface-hover)', borderRadius: 2, marginBottom: 8 }}>
        <div style={{ height: '100%', width: `${pct}%`, background: 'var(--link)', borderRadius: 2 }} />
      </div>
      <div style={{ display: 'flex', gap: 12, fontSize: 'var(--fs-label)'}}>
        <span style={{ color: pnl === null ? 'var(--text-muted)' : pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>
          P&L: {pnl === null ? '—' : `${pnl >= 0 ? '+' : ''}${pnl.toFixed(2)}`}
        </span>
        <span style={{ color: 'var(--text-muted)' }}>
          {start && end ? `${start} → ${end}` : 'window not in list payload'}
        </span>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

const TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'];

const ReplayPage: React.FC = () => {
  const qc = useQueryClient();
  // Sessions can be created for any traded symbol, so the picker is the server
  // catalogue rather than a seven-symbol literal.
  const st = useTradeableSymbols();
  const [selected, setSelected]   = useState<ReplaySession | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [symbol, setSymbol]         = useState('XAUUSD');
  const [timeframe, setTimeframe]   = useState('H1');
  const [startDate, setStartDate]   = useState('2024-01-01');
  const [endDate, setEndDate]       = useState('2024-06-30');
  const [runBars, setRunBars]       = useState(10);
  const autoRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const [autoPlay, setAutoPlay]     = useState(false);
  const [speedIdx, setSpeedIdx]     = useState(2); // default 1×
  // The engine's transport, the ticket, and the one banner this screen shows:
  // every result and every refusal is displayed in the platform's own words,
  // where it used to go to `console.error` and nowhere else.
  const [banner, setBanner]         = useState<{ message: string; ok: boolean } | null>(null);
  const [engineState, setEngineState] = useState<string | null>(null);
  const [orderSide, setOrderSide]   = useState<'BUY' | 'SELL'>('BUY');
  const [orderType, setOrderType]   = useState<'MARKET' | 'LIMIT'>('MARKET');
  const [orderSize, setOrderSize]   = useState('0.10');
  const [orderPrice, setOrderPrice] = useState('');
  const [stopLoss, setStopLoss]     = useState('');
  const [takeProfit, setTakeProfit] = useState('');
  const [lastTrade, setLastTrade]   = useState<Record<string, unknown> | null>(null);
  const selectedRef = useRef<ReplaySession | null>(null);
  selectedRef.current = selected;

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['replay-sessions'],
    // The endpoint answers with a bare array; this page read `.sessions` off it and concluded there
    // were none, so every existing session was invisible behind a false empty state (F-245). Accept
    // both shapes: the array the server sends, and the wrapper a proxy may add.
    queryFn: async () => {
      const raw = (await replayApi.listSessions()).data as ReplaySession[] | { sessions?: ReplaySession[] };
      return { sessions: Array.isArray(raw) ? raw : raw?.sessions ?? [] };
    },
  });

  const createMut = useMutation({
    mutationFn: () => replayApi.createSession({ symbol, timeframe, start_date: startDate, end_date: endDate }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
      setSelected(res.data as ReplaySession);
      setShowCreate(false);
    },
  });

  const stepMut = useMutation({
    mutationFn: (id: string) => replayApi.stepSession(id),
    onMutate: () => setBanner(null),
    onSuccess: (res) => {
      setSelected(res.data as ReplaySession);
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
    },
    onError: (err: unknown) => {
      setBanner({ message: extractApiError(err, 'Failed to advance replay'), ok: false });
    },
  });

  const runMut = useMutation({
    mutationFn: ({ id, bars }: { id: string; bars: number }) => replayApi.runSession(id, bars),
    onMutate: () => setBanner(null),
    onSuccess: (res) => {
      setSelected(res.data as ReplaySession);
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
    },
    onError: (err: unknown) => {
      setBanner({ message: extractApiError(err, 'Failed to run replay'), ok: false });
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => replayApi.deleteSession(id),
    onMutate: () => setBanner(null),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['replay-sessions'] }); setSelected(null); },
    onError: (err: unknown) => {
      setBanner({ message: extractApiError(err, 'Failed to delete replay'), ok: false });
    },
  });

  /** One engine transport call, with its result or refusal shown. */
  const transportMut = useMutation({
    mutationFn: async ({ id, action }: { id: string; action: 'play' | 'pause' | 'resume' | 'stop' }) =>
      (await replayApi[action](id)).data as { session_id: string; status: string },
    onSuccess: (data) => {
      setEngineState(data.status);
      setBanner({ message: `the session's own transport: ${data.status}`, ok: true });
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
    },
    onError: (err: unknown) =>
      setBanner({ message: extractApiError(err, 'the transport call was refused'), ok: false }),
  });

  const speedMut = useMutation({
    mutationFn: async ({ id, speed }: { id: string; speed: number }) =>
      (await replayApi.setSpeed(id, speed)).data as { session_id: string; speed: number },
    onSuccess: (data) => setBanner({ message: `replay speed set to ${data.speed}×`, ok: true }),
    onError: (err: unknown) =>
      setBanner({ message: extractApiError(err, 'the speed was refused'), ok: false }),
  });

  const orderMut = useMutation({
    mutationFn: async (id: string) => {
      const price = orderType === 'LIMIT' ? Number(orderPrice) : null;
      const sl = stopLoss.trim() === '' ? null : Number(stopLoss);
      const tp = takeProfit.trim() === '' ? null : Number(takeProfit);
      return (await replayApi.placeOrder(id, {
        side: orderSide, size: Number(orderSize), order_type: orderType, price, stop_loss: sl, take_profit: tp,
      })).data as Record<string, unknown>;
    },
    onSuccess: (data) => {
      setLastTrade(data);
      const stops = data.stop_loss != null || data.take_profit != null;
      setBanner({
        message: `practice order ${String(data.trade_id)} ${data.status === 'FILLED' ? 'filled' : String(data.status)} `
          + `at ${Number(data.price).toFixed(5)}${stops ? ' — its stops are recorded and not enforced' : ''}`,
        ok: true,
      });
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
    },
    onError: (err: unknown) =>
      setBanner({ message: extractApiError(err, 'the practice order was refused'), ok: false }),
  });

  const stopAutoPlay = useCallback(() => {
    if (autoRef.current) { clearInterval(autoRef.current); autoRef.current = null; }
    setAutoPlay(false);
  }, []);

  const startAutoPlay = useCallback((ms: number) => {
    if (autoRef.current) clearInterval(autoRef.current);
    setAutoPlay(true);
    autoRef.current = setInterval(() => {
      const s = selectedRef.current;
      if (!s || s.status === 'finished') { stopAutoPlay(); return; }
      stepMut.mutate(s.session_id);
    }, ms);
  }, [stepMut, stopAutoPlay]);

  const toggleAutoPlay = useCallback(() => {
    if (!selected) return;
    if (autoPlay) { stopAutoPlay(); }
    else { startAutoPlay(speedMs(speedIdx)); }
  }, [autoPlay, selected, speedIdx, startAutoPlay, stopAutoPlay]);

  // When speed changes mid-play, restart interval at new speed
  const handleSpeedChange = useCallback((idx: number) => {
    setSpeedIdx(idx);
    if (autoPlay) { startAutoPlay(speedMs(idx)); }
  }, [autoPlay, startAutoPlay]);

  // Keyboard navigation: Space=play/pause, →=step, ←=nothing (no rewind), Esc=close
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement).tagName;
      if (tag === 'INPUT' || tag === 'SELECT' || tag === 'TEXTAREA') return;
      if (e.key === ' ' || e.key === 'Space') {
        e.preventDefault();
        toggleAutoPlay();
      } else if (e.key === 'ArrowRight') {
        e.preventDefault();
        const s = selectedRef.current;
        if (s && s.status !== 'finished') stepMut.mutate(s.session_id);
      } else if (e.key === 'Escape') {
        stopAutoPlay();
        setSelected(null);
      } else if (e.key === '+' || e.key === '=') {
        setSpeedIdx(i => { const n = Math.min(i + 1, SPEED_OPTIONS.length - 1); if (autoPlay) startAutoPlay(speedMs(n)); return n; });
      } else if (e.key === '-') {
        setSpeedIdx(i => { const n = Math.max(i - 1, 0); if (autoPlay) startAutoPlay(speedMs(n)); return n; });
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [toggleAutoPlay, stepMut, stopAutoPlay, autoPlay, startAutoPlay]);

  const sessions = data?.sessions ?? [];
  // The board must show the same session the player shows, including the moment right after a step
  // (the mutation returns the fresh session before the list refetch lands).
  const boardSessions = selected && !sessions.some((s) => s.session_id === selected.session_id)
    ? [selected, ...sessions]
    : sessions.map((s) => (s.session_id === selected?.session_id ? selected : s));
  const replayActions = useMemo(() => ({
    step: (id: string) => stepMut.mutate(id),
    run: (id: string) => runMut.mutate({ id, bars: runBars }),
    play: (id: string) => transportMut.mutate({ id, action: 'play' as const }),
    pause: (id: string) => transportMut.mutate({ id, action: 'pause' as const }),
    delete: (id: string) => deleteMut.mutate(id),
  }), [stepMut, runMut, transportMut, deleteMut, runBars]);

  return (
    <PageShell width="wide"
        title="Market Replay"
        icon={Rewind}
        subtitle="Bar-by-bar historical replay with live strategy testing — enterprise tier"
        breadcrumbs={[
          { label: 'Dashboard', href: '/dashboard' },
          { label: 'Analytics', href: '/performance' },
          { label: 'Market Replay' },
        ]}
        actions={
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <Link to="/ai-chart"
              style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--info) 12%, var(--surface))', color: 'var(--link)', border: '1px solid rgb(var(--info-rgb) / 0.35)', borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, textDecoration: 'none' }}>
              <TrendingUp size="1em" aria-hidden /> AI Charts
            </Link>
            <Link to="/walk-forward"
              style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', color: 'var(--ai-model)', border: '1px solid rgb(var(--ai-model-rgb) / 0.12)', borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, textDecoration: 'none' }}>
              <BarChart3 size="1em" aria-hidden /> Walk-Forward
            </Link>
            <Link to="/ai-strategy"
              style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--gain) 12%, var(--surface))', color: 'var(--gain)', border: '1px solid rgb(var(--gain-rgb) / 0.35)', borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, textDecoration: 'none' }}>
              <Bot size="1em" aria-hidden /> AI Strategy
            </Link>
            <button onClick={() => setShowCreate((s: boolean) => !s)}
              style={{ padding: '7px 16px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
                borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer', fontFamily: 'inherit' }}>
              + New Session
            </button>
          </div>
        }
    >

      {/* The sessions as records, above the cards: each opens in place and can be advanced. */}
      <div style={{ marginBottom: 16 }}>
        <ReplayWorkspace
          sessions={boardSessions}
          selectedId={selected?.session_id ?? null}
          onSelect={(id) => {
            const next = sessions.find((s) => s.session_id === id);
            if (next) setSelected(next);
          }}
          actions={replayActions}
        />
      </div>

      {/* Create form */}
      {showCreate && (
        <div style={{ background: 'var(--raised)', border: '1px solid rgb(var(--info-rgb) / 0.27)', borderRadius: 12,
          padding: 20, marginBottom: 20 }}>
          <h3 style={{ margin: '0 0 14px', fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>New Replay Session</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 12, marginBottom: 12 }}>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Symbol
              <select value={symbol} onChange={e => setSymbol(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
                {st.symbols.map((r) => <option key={r.symbol} value={r.symbol}>{r.label}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Timeframe
              <select value={timeframe} onChange={e => setTimeframe(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
                {TIMEFRAMES.map(tf => <option key={tf} value={tf}>{tf}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span id="replay-start-date-label">Start Date</span>
              <input type="date" aria-labelledby="replay-start-date-label" value={startDate} onChange={e => setStartDate(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span id="replay-end-date-label">End Date</span>
              <input type="date" aria-labelledby="replay-end-date-label" value={endDate} onChange={e => setEndDate(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 4, background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
            </label>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <button onClick={() => createMut.mutate()} disabled={createMut.isPending}
              style={{ padding: '8px 16px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
                borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                opacity: createMut.isPending ? 0.5 : 1 }}>
              {createMut.isPending ? 'Creating…' : 'Create Session'}
            </button>
            <button onClick={() => setShowCreate(false)}
              style={{ padding: '8px 14px', background: 'var(--surface-hover)', color: 'var(--text-dim)', border: 'none',
                borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer' }}>Cancel</button>
            {createMut.isError && (
              <span role="alert" style={{ fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>
                <AlertTriangle size="1em" aria-hidden /> {extractApiError(createMut.error, 'Failed to create session')}
              </span>
            )}
          </div>
        </div>
      )}

      {banner && <ActionBanner message={banner.message} ok={banner.ok} onDismiss={() => setBanner(null)} />}

      <div style={{ display: 'grid', gridTemplateColumns: selected ? '280px 1fr' : '1fr', gap: 20 }}>
        {/* Session list */}
        <div>
          {isLoading && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: 20, textAlign: 'center' }}>Loading…</div>}
          {isError && (
            <div>
              <ActionBanner message={extractApiError(error, 'Failed to load replay sessions')} ok={false} />
              <button type="button" onClick={() => { void refetch(); }}
                style={{ padding: '8px 14px', background: 'var(--raised)', color: 'var(--text)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, cursor: 'pointer' }}>
                Retry loading sessions
              </button>
            </div>
          )}
          {!isLoading && !isError && sessions.length === 0 && (
            <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
              padding: 40, textAlign: 'center' }}>
              <div style={{ fontSize: 32, marginBottom: 12 }}><TrendingUp size="1em" aria-hidden /></div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 8 }}>No replay sessions</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 16 }}>Create a session to replay historical market data</div>
              <button type="button" onClick={() => setShowCreate(true)}
                style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--info) 15%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.4)', borderRadius: 8, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
                <Rewind size="1em" aria-hidden /> Create the first session
              </button>
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {sessions.map(s => (
              <SessionCard key={s.session_id} session={s}
                selected={selected?.session_id === s.session_id}
                onClick={() => setSelected(s)} />
            ))}
          </div>
        </div>

        {/* Replay player */}
        {selected && (
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 24 }}>
            {/* Header */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 16 }}>
              <div>
                <h2 style={{ margin: '0 0 2px', fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text)' }}>
                  {selected.symbol} · {selected.timeframe}
                </h2>
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
                  Bar {selected.current_bar} / {selected.total_bars}
                  {' · '}
                  Price: <span style={{ color: 'var(--text)', fontWeight: 600 }}>{Number.isFinite(selected.current_price) ? selected.current_price.toFixed(5) : '—'}</span>
                </div>
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                {/* P&L */}
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700,
                  color: selected.pnl >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                  {Number.isFinite(selected.pnl) ? `${selected.pnl >= 0 ? '+' : ''}${selected.pnl.toFixed(2)}` : '—'}
                </div>
                <button onClick={() => deleteMut.mutate(selected.session_id)}
                  style={{ padding: '6px 10px', background: 'color-mix(in srgb, var(--loss) 11%, var(--surface))', color: 'var(--loss)',
                    border: '1px solid rgb(var(--loss-rgb) / 0.27)', borderRadius: 6, fontSize: 'var(--fs-label)', cursor: 'pointer' }}>
                  Delete
                </button>
                <button onClick={() => setSelected(null)}
                  style={{ padding: '6px 10px', background: 'var(--surface-hover)', color: 'var(--text-dim)',
                    border: 'none', borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer' }}><X size="1em" aria-hidden /></button>
              </div>
            </div>

            {/* Progress bar */}
            <div style={{ height: 4, background: 'var(--surface-hover)', borderRadius: 2, marginBottom: 16 }}>
              <div style={{
                height: '100%', borderRadius: 2, background: 'var(--link)',
                width: `${selected.total_bars > 0 ? (selected.current_bar / selected.total_bars) * 100 : 0}%`,
                transition: 'width 0.2s',
              }} />
            </div>

            {/* Chart */}
            <div style={{ marginBottom: 16 }}>
              <MiniChart bars={selected.bars ?? []} currentBar={selected.current_bar} />
            </div>

            {/* The engine's own transport */}
            <div style={{ background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 10,
              padding: 14, marginBottom: 14 }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                gap: 10, flexWrap: 'wrap', marginBottom: 8 }}>
                <h3 style={{ margin: 0, fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text)' }}>
                  <Gauge size="1em" aria-hidden /> Engine transport — this session&rsquo;s own server-side playback
                </h3>
                <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }} data-engine-state={selected.status}>
                  server state: {engineState ?? selected.status} · speed from the engine, not this browser
                </span>
              </div>
              <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                <button type="button" data-transport="play"
                  onClick={() => transportMut.mutate({ id: selected.session_id, action: 'play' })}
                  disabled={transportMut.isPending || selected.status === 'playing' || selected.status === 'finished'}
                  title={selected.status === 'playing' ? 'The session is already playing'
                    : selected.status === 'finished' ? 'A finished session cannot be restarted' : 'Start the session server-side'}
                  style={{ padding: '7px 14px', background: 'var(--gain)', color: 'var(--on-gain)', border: 'none', borderRadius: 6,
                    fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                    opacity: (selected.status === 'playing' || selected.status === 'finished') ? 0.5 : 1 }}>
                  <Play size="1em" aria-hidden /> Play
                </button>
                <button type="button" data-transport="pause"
                  onClick={() => transportMut.mutate({ id: selected.session_id, action: 'pause' })}
                  disabled={transportMut.isPending || selected.status !== 'playing'}
                  title={selected.status === 'playing' ? 'Hold the session where it is' : 'Only a playing session can be paused'}
                  style={{ padding: '7px 14px', background: 'var(--surface-hover)', color: 'var(--text)',
                    border: '1px solid var(--border-strong)', borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600,
                    cursor: 'pointer', opacity: selected.status === 'playing' ? 1 : 0.5 }}>
                  <Pause size="1em" aria-hidden /> Pause
                </button>
                <button type="button" data-transport="resume"
                  onClick={() => transportMut.mutate({ id: selected.session_id, action: 'resume' })}
                  disabled={transportMut.isPending || selected.status !== 'paused'}
                  title={selected.status === 'paused' ? 'Carry on from the held bar' : 'Only a paused session can be resumed'}
                  style={{ padding: '7px 14px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
                    borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                    opacity: selected.status === 'paused' ? 1 : 0.5 }}>
                  <SkipForward size="1em" aria-hidden /> Resume
                </button>
                <button type="button" data-transport="stop"
                  onClick={() => transportMut.mutate({ id: selected.session_id, action: 'stop' })}
                  disabled={transportMut.isPending || selected.status === 'idle' || selected.status === 'finished'}
                  title="Stop and finish the session — it does not rewind, and a finished session cannot be restarted"
                  style={{ padding: '7px 14px', background: 'var(--loss-wash)', color: 'var(--loss)',
                    border: '1px solid var(--loss-edge)', borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600,
                    cursor: 'pointer',
                    opacity: (selected.status === 'idle' || selected.status === 'finished') ? 0.5 : 1 }}>
                  <Square size="1em" aria-hidden /> Stop
                </button>
                <div style={{ display: 'flex', alignItems: 'center', gap: 4, background: 'var(--raised)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '2px 4px' }}>
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', padding: '0 4px' }}>speed</span>
                  {[1, 2, 5, 10, 50, 100].map((value) => (
                    <button key={value} type="button" data-engine-speed={value}
                      onClick={() => speedMut.mutate({ id: selected.session_id, speed: value })}
                      disabled={speedMut.isPending}
                      style={{ padding: '4px 8px', borderRadius: 4, border: 'none', fontSize: 'var(--fs-label)',
                        fontWeight: 600, cursor: 'pointer', background: 'transparent', color: 'var(--text)' }}>
                      {value}×
                    </button>
                  ))}
                </div>
              </div>
              <p style={{ margin: '8px 0 0', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                These call the session&rsquo;s own loop. <strong>Stop finishes a session</strong> — it does not rewind,
                and a finished session cannot be restarted; there is no seek control on this surface.
              </p>
            </div>

            {/* Controls — this browser */}
            <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12, flexWrap: 'wrap' }}>
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginRight: 4 }}>
                from this browser:
              </span>
              <button onClick={() => stepMut.mutate(selected.session_id)}
                disabled={stepMut.isPending || selected.status === 'finished'}
                title="Step one bar (→)"
                style={{ padding: '8px 16px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
                  borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                  opacity: (stepMut.isPending || selected.status === 'finished') ? 0.5 : 1 }}>
                <SkipForward size="1em" aria-hidden /> Step
              </button>
              <button onClick={toggleAutoPlay}
                disabled={selected.status === 'finished'}
                title="Play/Pause (Space)"
                style={{ padding: '8px 16px',
                  background: autoPlay ? 'var(--loss)' : 'var(--gain)',
                  color: 'var(--text)', border: 'none', borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                  opacity: selected.status === 'finished' ? 0.5 : 1 }}>
                {autoPlay ? <><Pause size="1em" aria-hidden="true" /> Pause</> : '▶ Play'}
              </button>

              {/* Speed selector */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 4, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '2px 4px' }}>
                {SPEED_OPTIONS.map((opt, i) => (
                  <button key={opt.label} onClick={() => handleSpeedChange(i)}
                    style={{
                      padding: '4px 8px', borderRadius: 4, border: 'none', fontSize: 'var(--fs-label)', fontWeight: 600, cursor: 'pointer',
                      background: speedIdx === i ? 'var(--link)' : 'transparent',
                      color: speedIdx === i ? '#fff' : 'var(--text-muted)',
                    }}>
                    {opt.label}
                  </button>
                ))}
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                <input type="number" value={runBars} onChange={e => setRunBars(Number(e.target.value))}
                  aria-label="Bars to advance" min={1} max={500} style={{ width: 60, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                    borderRadius: 6, padding: '7px 8px', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
                <button onClick={() => runMut.mutate({ id: selected.session_id, bars: runBars })}
                  disabled={runMut.isPending || selected.status === 'finished'}
                  style={{ padding: '8px 14px', background: 'var(--warn)', color: 'var(--on-warn)', border: 'none',
                    borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                    opacity: (runMut.isPending || selected.status === 'finished') ? 0.5 : 1 }}>
                  Run {runBars}
                </button>
              </div>
              <div data-block="practice-ticket" style={{ background: 'var(--surface)',
                border: '1px solid var(--border-strong)', borderRadius: 10, padding: 14, marginTop: 4 }}>
                <h3 style={{ margin: '0 0 4px', fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text)' }}>
                  <NotebookPen size="1em" aria-hidden /> Practice order in this replay
                </h3>
                <p style={{ margin: '0 0 10px', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                  Nothing here reaches a broker or an exchange. A MARKET order fills at the replay bar&rsquo;s close;
                  a LIMIT order fills at the price you give it. A stop-loss or take-profit is recorded on the trade and
                  reported as <strong>not enforced</strong> — this engine replays bars and runs no trigger loop.
                </p>
                <div style={{ display: 'flex', gap: 8, alignItems: 'flex-end', flexWrap: 'wrap' }}>
                  <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    Side
                    <select value={orderSide} onChange={(e) => setOrderSide(e.target.value as 'BUY' | 'SELL')}
                      aria-label="practice side" style={ticketField}>
                      <option value="BUY">BUY</option>
                      <option value="SELL">SELL</option>
                    </select>
                  </label>
                  <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    Size
                    <input value={orderSize} onChange={(e) => setOrderSize(e.target.value)} aria-label="practice size"
                      inputMode="decimal" style={ticketField} />
                  </label>
                  <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    Type
                    <select value={orderType} onChange={(e) => setOrderType(e.target.value as 'MARKET' | 'LIMIT')}
                      aria-label="practice order type" style={ticketField}>
                      <option value="MARKET">MARKET</option>
                      <option value="LIMIT">LIMIT</option>
                    </select>
                  </label>
                  <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    Limit price
                    <input value={orderPrice} onChange={(e) => setOrderPrice(e.target.value)} inputMode="decimal"
                      aria-label="practice limit price" disabled={orderType !== 'LIMIT'}
                      placeholder={orderType === 'LIMIT' ? 'required' : 'not used by a MARKET order'}
                      style={{ ...ticketField, opacity: orderType === 'LIMIT' ? 1 : 0.55 }} />
                  </label>
                  <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    Stop loss <span style={{ color: 'var(--text-muted)' }}>(recorded, not enforced)</span>
                    <input value={stopLoss} onChange={(e) => setStopLoss(e.target.value)} inputMode="decimal"
                      aria-label="practice stop loss" style={ticketField} />
                  </label>
                  <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
                    Take profit <span style={{ color: 'var(--text-muted)' }}>(recorded, not enforced)</span>
                    <input value={takeProfit} onChange={(e) => setTakeProfit(e.target.value)} inputMode="decimal"
                      aria-label="practice take profit" style={ticketField} />
                  </label>
                  <button type="button" data-action="place-practice-order"
                    onClick={() => orderMut.mutate(selected.session_id)}
                    disabled={orderMut.isPending || !(Number(orderSize) > 0)
                      || (orderType === 'LIMIT' && !(Number(orderPrice) > 0))
                      || selected.status === 'finished'}
                    title={selected.status === 'finished' ? 'A finished session takes no more practice orders'
                      : Number(orderSize) > 0 ? 'Place the practice order' : 'A size greater than zero is required'}
                    style={{ padding: '8px 16px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
                      borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                      opacity: orderMut.isPending || !(Number(orderSize) > 0) ? 0.5 : 1 }}>
                    Place practice order
                  </button>
                </div>
                {lastTrade && (
                  <div data-block="last-practice-trade" style={{ marginTop: 10, fontFamily: 'var(--font-mono, monospace)', fontSize: 'var(--fs-label)', color: 'var(--text)' }}>
                    {String(lastTrade.trade_id)} · {String(lastTrade.side)} {String(lastTrade.size)} @ {Number(lastTrade.price).toFixed(5)}
                    {' · '}{String(lastTrade.order_type)} · {String(lastTrade.status)}
                    {lastTrade.stop_loss != null && <> · SL {Number(lastTrade.stop_loss).toFixed(5)}</>}
                    {lastTrade.take_profit != null && <> · TP {Number(lastTrade.take_profit).toFixed(5)}</>}
                    {(lastTrade.stop_loss != null || lastTrade.take_profit != null) && (
                      <> · <span style={{ color: 'var(--warn)' }}>stops recorded, not enforced</span></>
                    )}
                  </div>
                )}
              </div>

              {selected.status === 'finished' && (
                <span style={{ fontSize: 'var(--fs-body)', color: 'var(--gain)', fontWeight: 600 }}><Check size="1em" aria-hidden /> Completed</span>
              )}
            </div>
            {/* Keyboard hint */}
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginBottom: 16 }}>
              Keyboard: <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)' }}>Space</kbd> play/pause ·
              <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)', marginLeft: 4 }}>→</kbd> step ·
              <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)', marginLeft: 4 }}>+/-</kbd> speed ·
              <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)', marginLeft: 4 }}>Esc</kbd> close
            </div>

            {/* Trade log */}
            {(selected.trades ?? []).length > 0 && (
              <div>
                <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', marginBottom: 8,
                  textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  Trades ({selected.trades.length})
                </div>
                <div style={{ maxHeight: 200, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 4 }}>
                  {selected.trades.map(t => (
                    <div key={t.trade_id} style={{
                      display: 'flex', gap: 12, alignItems: 'center',
                      background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 6, padding: '8px 12px',
                      fontSize: 'var(--fs-body)',
                    }}>
                      <span style={{ color: t.side === 'buy' ? 'var(--gain)' : 'var(--loss)', fontWeight: 600,
                        textTransform: 'uppercase', width: 30 }}>{t.side}</span>
                      <span style={{ color: 'var(--text-dim)' }}>@ {Number.isFinite(t.entry_price) ? t.entry_price.toFixed(5) : '—'}</span>
                      {Number.isFinite(t.exit_price) && <span style={{ color: 'var(--text-muted)' }}>→ {t.exit_price!.toFixed(5)}</span>}
                      {Number.isFinite(t.pnl) && (
                        <span style={{ marginLeft: 'auto', fontWeight: 700,
                          color: t.pnl! >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                          {t.pnl! >= 0 ? '+' : ''}{t.pnl!.toFixed(2)}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Cross-links */}
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', padding: '16px 0', borderTop: '1px solid var(--border)', marginTop: 8 }}>
        <Link to="/ai-chart" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 4 }}><TrendingUp size="1em" aria-hidden /> AI Charts</Link>
        <Link to="/ai-strategy" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 4 }}><Bot size="1em" aria-hidden /> AI Strategy</Link>
        <Link to="/walk-forward" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 4 }}><BarChart3 size="1em" aria-hidden /> Walk-Forward</Link>
        <Link to="/journal" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 4 }}><NotebookPen size="1em" aria-hidden /> Trade Journal</Link>
      </div>
    </PageShell>
  );
};

export default ReplayPage;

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
 *
 * Requires: enterprise plan
 */

import type { AxiosResponse } from 'axios';
import React, { useState, useCallback, useRef, useEffect } from 'react';
import { Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { replayApi } from '../hooks/useApi';
import { extractApiError } from '../lib/utils';
import { PageShell } from '../components/system/PageShell';
import { AlertTriangle, BarChart3, Bot, Check, NotebookPen, Pause, Rewind, SkipForward, Square, TrendingUp, X } from 'lucide-react';
// Playback speed options (ms between auto-step ticks)
/** 1× — the speed used if an index somehow falls outside SPEED_OPTIONS. */
const DEFAULT_SPEED_MS = 500;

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
  /** The engine's own state vocabulary (replay/models.py ReplayState): idle | playing | paused | finished.
   *  'created'/'running'/'completed' are legacy browser-era spellings kept so old cached sessions still render. */
  status: 'idle' | 'playing' | 'paused' | 'finished' | 'created' | 'running' | 'completed';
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
  return (
    <div onClick={onClick} style={{
      background: selected ? '#1a2744' : 'var(--raised)',
      border: `1px solid ${selected ? 'var(--link)' : 'var(--border-strong)'}`,
      borderRadius: 10, padding: '14px 16px', cursor: 'pointer',
    }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-6)' }}>
        <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>
          {session.symbol} · {session.timeframe}
        </span>
        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
          {session.current_bar}/{session.total_bars} bars
        </span>
      </div>
      <div style={{ height: 4, background: 'var(--surface-hover)', borderRadius: 2, marginBottom: 'var(--space-8)' }}>
        <div style={{ height: '100%', width: `${pct}%`, background: 'var(--link)', borderRadius: 2 }} />
      </div>
      <div style={{ display: 'flex', gap: 'var(--space-12)', fontSize: 'var(--fs-label)'}}>
        <span style={{ color: session.pnl >= 0 ? 'var(--gain)' : 'var(--loss)', fontWeight: 600 }}>
          P&L: {Number.isFinite(session.pnl) ? `${session.pnl >= 0 ? '+' : ''}${session.pnl.toFixed(2)}` : '—'}
        </span>
        <span style={{ color: 'var(--text-muted)' }}>
          {session.start_date.slice(0, 10)} → {session.end_date.slice(0, 10)}
        </span>
      </div>
    </div>
  );
}

// ── Main page ─────────────────────────────────────────────────────────────────

const SYMBOLS    = ['XAUUSD', 'EURUSD', 'GBPUSD', 'USDJPY', 'BTCUSD', 'US30', 'NAS100'];
const TIMEFRAMES = ['M1', 'M5', 'M15', 'M30', 'H1', 'H4', 'D1'];

/** The engine's own speed values (replay/models.py ReplaySpeed, minus PAUSED). */
const ENGINE_SPEEDS = [1, 2, 5, 10, 50, 100];

/** Terminal spellings: the engine says 'finished'; old cached sessions say 'completed'. */
const isFinishedSession = (s: ReplaySession): boolean => s.status === 'finished' || s.status === 'completed';

/**
 * The engine transport: play / pause / resume / stop / speed drive the SESSION's
 * server-side loop (`/replay/sessions/{id}/play|pause|resume|stop|speed`), not
 * this browser's interval. The buttons follow the server's state vocabulary and
 * a refusal is displayed (role=alert) instead of being sent to console.error —
 * that silence is exactly how a refused replay looked like a working one.
 */
function EngineTransport({ session, onSession }: {
  session: ReplaySession;
  onSession: (s: ReplaySession) => void;
}) {
  const qc = useQueryClient();
  const [note, setNote] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const mut = useMutation({
    mutationFn: async ({ action, speed }: { action: 'play' | 'pause' | 'resume' | 'stop' | 'speed'; speed?: number }): Promise<AxiosResponse> => {
      const id = session.session_id;
      if (action === 'play') return replayApi.play(id);
      if (action === 'pause') return replayApi.pause(id);
      if (action === 'resume') return replayApi.resume(id);
      if (action === 'stop') return replayApi.stop(id);
      return replayApi.setSpeed(id, speed!);
    },
    onSuccess: (res, vars) => {
      setRefusal(null);
      const data = res.data as { session_id?: string; status?: string; speed?: number };
      if (vars.action === 'speed') setNote(`Engine accepted — replay speed set to ${data.speed ?? vars.speed}×.`);
      else setNote(`Engine accepted — the session's own transport: ${data.status ?? vars.action}.`);
      if (data?.session_id) onSession(data as unknown as ReplaySession);
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
    },
    onError: (err: unknown) => {
      setNote(null);
      setRefusal(extractApiError(err, 'The engine refused the transport call.'));
    },
  });
  const finished = isFinishedSession(session);
  const playing = session.status === 'playing';
  const paused = session.status === 'paused';
  const idle = session.status === 'idle' || session.status === 'created' || session.status === 'running';
  const btnStyle = (enabled: boolean): React.CSSProperties => ({
    padding: '8px 14px', border: '1px solid var(--border-strong)', borderRadius: 6,
    background: enabled ? 'var(--surface)' : 'transparent',
    color: enabled ? 'var(--text)' : 'var(--text-faint)',
    fontSize: 'var(--fs-body)', fontWeight: 600, cursor: enabled ? 'pointer' : 'not-allowed',
    opacity: enabled ? 1 : 0.55,
  });
  return (
    <div data-block="engine-transport" style={{ borderTop: '1px solid var(--border)', marginTop: 'var(--space-12)', paddingTop: 'var(--space-12)' }}>
      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-8)' }}>
        Engine transport
      </div>
      <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', flexWrap: 'wrap' }}>
        <button type="button" data-transport="play" disabled={!(idle)} title={playing ? 'The engine is already playing' : finished ? 'A finished session cannot be restarted' : paused ? 'The session is held — resume it' : 'Start the session\u2019s own loop'}
          onClick={() => mut.mutate({ action: 'play' })} style={btnStyle(idle)}>▶ Play</button>
        <button type="button" data-transport="pause" disabled={!playing} title={playing ? 'Hold the engine between bars' : 'Only a playing session can be paused'}
          onClick={() => mut.mutate({ action: 'pause' })} style={btnStyle(playing)}><Pause size={12} aria-hidden /> Pause</button>
        <button type="button" data-transport="resume" disabled={!paused} title={paused ? 'Resume the held engine' : 'Only a held session can resume'}
          onClick={() => mut.mutate({ action: 'resume' })} style={btnStyle(paused)}>Resume</button>
        <button type="button" data-transport="stop" disabled={!(playing || paused)} title={playing || paused ? 'Stop the engine and close the session out' : 'Only a live session can be stopped'}
          onClick={() => mut.mutate({ action: 'stop' })} style={btnStyle(playing || paused)}><Square size={12} aria-hidden /> Stop</button>
        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-4)', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '2px 4px' }}
          role="group" aria-label="Engine speed">
          {ENGINE_SPEEDS.map((sp) => (
            <button key={sp} type="button" data-engine-speed={sp} title={`Set the engine speed to ${sp}×`}
              onClick={() => mut.mutate({ action: 'speed', speed: sp })}
              style={{ padding: '4px 8px', borderRadius: 4, border: 'none', fontSize: 'var(--fs-label)', fontWeight: 600, cursor: 'pointer', background: 'transparent', color: 'var(--text-muted)' }}>
              {sp}×
            </button>
          ))}
        </div>
      </div>
      {refusal && <div role="alert" style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>{refusal}</div>}
      {note && <div role="status" style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--gain)' }}>{note}</div>}
    </div>
  );
}

/**
 * The practice ticket: an order inside the replay. It says what it is, it will
 * not submit without a size (or a LIMIT without a price), and a stop it records
 * is labelled NOT ENFORCED — the engine has no trigger loop, so a protective
 * label would be a lie (the router's half is test_replay_transport_controls.py).
 */
function PracticeTicket({ session }: { session: ReplaySession }) {
  const qc = useQueryClient();
  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY');
  const [size, setSize] = useState('0.1');
  const [orderType, setOrderType] = useState<'MARKET' | 'LIMIT'>('MARKET');
  const [limitPrice, setLimitPrice] = useState('');
  const [stopLoss, setStopLoss] = useState('');
  const [takeProfit, setTakeProfit] = useState('');
  const [note, setNote] = useState<string | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [filled, setFilled] = useState<null | {
    side: string; size: number; price: number; order_type: string; status: string;
    stops_enforced?: boolean; stop_loss?: number | null; take_profit?: number | null;
  }>(null);
  const sizeNum = Number(size);
  const canPlace = Number.isFinite(sizeNum) && sizeNum > 0
    && (orderType === 'MARKET' || (limitPrice.trim() !== '' && Number.isFinite(Number(limitPrice))));
  const mut = useMutation({
    mutationFn: () => replayApi.placeOrder(session.session_id, {
      side,
      size: sizeNum,
      order_type: orderType,
      price: orderType === 'LIMIT' ? Number(limitPrice) : null,
      stop_loss: stopLoss.trim() !== '' ? Number(stopLoss) : null,
      take_profit: takeProfit.trim() !== '' ? Number(takeProfit) : null,
    }),
    onSuccess: (res) => {
      const t = res.data as { stops_enforced?: boolean; stop_loss?: number | null; take_profit?: number | null };
      setRefusal(null);
      setFilled(res.data as NonNullable<typeof filled>);
      setNote(t.stops_enforced === false && (t.stop_loss != null || t.take_profit != null)
        ? 'Practice order filled — stops are recorded and not enforced; this engine runs no trigger loop.'
        : 'Practice order filled. Nothing here reached a broker or an exchange.');
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
    },
    onError: (err: unknown) => {
      setNote(null);
      setFilled(null);
      setRefusal(extractApiError(err, 'The practice order was refused by the router.'));
    },
  });
  const field = (label: string, value: string, onChange: (v: string) => void, type = 'number', step?: string): React.ReactNode => (
    <label style={{ display: 'flex', flexDirection: 'column', gap: 2, fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
      {label}
      <input type={type} {...(step ? { step } : {})} value={value} onChange={(e) => onChange(e.target.value)}
        aria-label={label}
        style={{ width: 110, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '7px 8px', color: 'var(--text)', fontSize: 'var(--fs-body)' }} />
    </label>
  );
  return (
    <div data-block="practice-ticket" style={{ borderTop: '1px solid var(--border)', marginTop: 'var(--space-12)', paddingTop: 'var(--space-12)' }}>
      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em', marginBottom: 'var(--space-8)' }}>
        Practice ticket
      </div>
      <p style={{ margin: '0 0 var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
        Nothing here reaches a broker or an exchange. A stop-loss or take-profit is
        recorded against the fill and reported as not enforced — this engine runs no
        trigger loop.
      </p>
      <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-end', flexWrap: 'wrap' }}>
        <div role="group" aria-label="Practice side" style={{ display: 'flex', gap: 2, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: 2 }}>
          {(['BUY', 'SELL'] as const).map((sd) => (
            <button key={sd} type="button" onClick={() => setSide(sd)} aria-pressed={side === sd}
              style={{ padding: '6px 10px', borderRadius: 4, border: 'none', fontSize: 'var(--fs-label)', fontWeight: 700, cursor: 'pointer',
                background: side === sd ? (sd === 'BUY' ? 'var(--gain)' : 'var(--loss)') : 'transparent',
                color: side === sd ? '#fff' : 'var(--text-muted)' }}>
              {sd}
            </button>
          ))}
        </div>
        {field('practice size', size, setSize, 'number', 'any')}
        <label style={{ display: 'flex', flexDirection: 'column', gap: 2, fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
          practice order type
          <select value={orderType} onChange={(e) => setOrderType(e.target.value as 'MARKET' | 'LIMIT')} aria-label="practice order type"
            style={{ width: 110, background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '7px 8px', color: 'var(--text)', fontSize: 'var(--fs-body)' }}>
            <option value="MARKET">MARKET</option>
            <option value="LIMIT">LIMIT</option>
          </select>
        </label>
        {orderType === 'LIMIT' && field('practice limit price', limitPrice, setLimitPrice, 'number', 'any')}
        {field('practice stop loss', stopLoss, setStopLoss, 'number', 'any')}
        {field('practice take profit', takeProfit, setTakeProfit, 'number', 'any')}
        <button type="button" data-action="place-practice-order" disabled={!canPlace || mut.isPending}
          onClick={() => mut.mutate()}
          style={{ padding: '8px 16px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none', borderRadius: 6,
            fontSize: 'var(--fs-body)', fontWeight: 600, cursor: canPlace && !mut.isPending ? 'pointer' : 'not-allowed',
            opacity: canPlace && !mut.isPending ? 1 : 0.5 }}>
          {mut.isPending ? 'Placing…' : 'Place practice order'}
        </button>
      </div>
      {note && <div role="status" style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--gain)' }}>{note}</div>}
      {refusal && <div role="alert" style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-body)', color: 'var(--loss)' }}>{refusal}</div>}
      {filled && (
        <div data-block="last-practice-trade" style={{ marginTop: 'var(--space-8)', background: 'var(--surface)', border: '1px solid var(--border)', borderRadius: 6, padding: '8px 12px', fontSize: 'var(--fs-body)', display: 'flex', gap: 'var(--space-12)', alignItems: 'center', flexWrap: 'wrap' }}>
          <strong style={{ color: filled.side === 'BUY' ? 'var(--gain)' : 'var(--loss)', textTransform: 'uppercase' }}>{filled.side}</strong>
          <span style={{ color: 'var(--text-dim)' }}>{filled.size} @ {Number.isFinite(filled.price) ? filled.price : '—'}</span>
          <span style={{ color: 'var(--text-muted)' }}>{filled.order_type} · {filled.status}</span>
          <span style={{ color: 'var(--warn)', fontWeight: 600 }}>stops recorded, not enforced</span>
        </div>
      )}
    </div>
  );
}

const ReplayPage: React.FC = () => {
  const qc = useQueryClient();
  const [selected, setSelected]   = useState<ReplaySession | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [symbol, setSymbol]         = useState('XAUUSD');
  const [timeframe, setTimeframe]   = useState('H1');
  const [startDate, setStartDate]   = useState('2024-01-01');
  const [endDate, setEndDate]       = useState('2024-06-30');
  const [runBars, setRunBars]       = useState(10);
  const autoRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const [autoPlay, setAutoPlay]     = useState(false);
  const [speedIdx, setSpeedIdx]     = useState(2); // default 1×
  const selectedRef = useRef<ReplaySession | null>(null);
  selectedRef.current = selected;

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['replay-sessions'],
    queryFn: () => replayApi.listSessions().then(r => r.data as { sessions: ReplaySession[] }),
  });

  const createMut = useMutation({
    mutationFn: () => replayApi.createSession({ symbol, timeframe, start_date: startDate, end_date: endDate }),
    onSuccess: (res) => {
      setActionError(null);
      qc.invalidateQueries({ queryKey: ['replay-sessions'] });
      setSelected(res.data as ReplaySession);
      setShowCreate(false);
    },
    onError: () => {
      // The form keeps its values open and renders createMut.error in place.
    },
  });

  const stepMut = useMutation({
    mutationFn: (id: string) => replayApi.stepSession(id),
    onMutate: () => setActionError(null),
    onSuccess: (res) => setSelected(res.data as ReplaySession),
    onError: (err: unknown) => {
      setActionError(extractApiError(err, 'Failed to advance replay'));
    },
  });

  const runMut = useMutation({
    mutationFn: ({ id, bars }: { id: string; bars: number }) => replayApi.runSession(id, bars),
    onMutate: () => setActionError(null),
    onSuccess: (res) => setSelected(res.data as ReplaySession),
    onError: (err: unknown) => {
      setActionError(extractApiError(err, 'Failed to run replay'));
    },
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => replayApi.deleteSession(id),
    onMutate: () => setActionError(null),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['replay-sessions'] }); setSelected(null); },
    onError: (err: unknown) => {
      setActionError(extractApiError(err, 'Failed to delete replay'));
    },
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
      if (!s || isFinishedSession(s)) { stopAutoPlay(); return; }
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
        if (s && !isFinishedSession(s)) stepMut.mutate(s.session_id);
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
          <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
            <Link to="/ai-chart"
              style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--link) 12%, var(--surface))', color: 'var(--link)', border: '1px solid rgb(var(--link-rgb) / 0.35)', borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, textDecoration: 'none' }}>
              <TrendingUp size="1em" aria-hidden /> AI Charts
            </Link>
            <Link to="/walk-forward"
              style={{ padding: '7px 14px', background: 'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', color: 'var(--ai-model)', border: '1px solid rgb(var(--ai-model-rgb) / 0.35)', borderRadius: 8, fontSize: 'var(--fs-body)', fontWeight: 600, textDecoration: 'none' }}>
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

      {/* Create form */}
      {showCreate && (
        <div style={{ background: 'var(--raised)', border: '1px solid rgb(var(--info-rgb) / 0.27)', borderRadius: 12,
          padding: 'var(--space-20)', marginBottom: 'var(--space-20)' }}>
          <h3 style={{ margin: '0 0 14px', fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text)' }}>New Replay Session</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(150px,1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-12)' }}>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Symbol
              <select value={symbol} onChange={e => setSymbol(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 'var(--space-4)', background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
                {SYMBOLS.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              Timeframe
              <select value={timeframe} onChange={e => setTimeframe(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 'var(--space-4)', background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}}>
                {TIMEFRAMES.map(tf => <option key={tf} value={tf}>{tf}</option>)}
              </select>
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span id="replay-start-date-label">Start Date</span>
              <input type="date" aria-labelledby="replay-start-date-label" value={startDate} onChange={e => setStartDate(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 'var(--space-4)', background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
            </label>
            <label style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)' }}>
              <span id="replay-end-date-label">End Date</span>
              <input type="date" aria-labelledby="replay-end-date-label" value={endDate} onChange={e => setEndDate(e.target.value)}
                style={{ display: 'block', width: '100%', marginTop: 'var(--space-4)', background: 'var(--surface)',
                  border: '1px solid var(--border-strong)', borderRadius: 6, padding: '8px 10px', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
            </label>
          </div>
          <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', flexWrap: 'wrap' }}>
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

      {actionError && <div role="alert" style={{ color: 'var(--loss)', background: 'var(--raised)', border: '1px solid var(--loss)', borderRadius: 8, padding: 'var(--space-12)', marginBottom: 'var(--space-12)' }}>{actionError}</div>}

      <div style={{ display: 'grid', gridTemplateColumns: selected ? '280px 1fr' : '1fr', gap: 'var(--space-20)' }}>
        {/* Session list */}
        <div>
          {isLoading && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: 'var(--space-20)', textAlign: 'center' }}>Loading…</div>}
          {isError && (
            <div style={{ textAlign: 'center', padding: 'var(--space-24)' }}>
              <div role="alert" style={{ color: 'var(--accent-ink)', marginBottom: 'var(--space-12)' }}>{extractApiError(error, 'Failed to load replay sessions')}</div>
              <button type="button" onClick={() => { void refetch(); }} style={{ padding: '8px 14px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none', borderRadius: 6, cursor: 'pointer' }}>Retry loading sessions</button>
            </div>
          )}
          {!isLoading && !isError && sessions.length === 0 && (
            <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12,
              padding: 'var(--space-40)', textAlign: 'center' }}>
              <div style={{ marginBottom: 'var(--space-12)' }}><TrendingUp size={32} aria-hidden /></div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-dim)', marginBottom: 'var(--space-8)' }}>No replay sessions</div>
              <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginBottom: 'var(--space-16)' }}>Create a session to replay historical market data</div>
              <button onClick={() => setShowCreate(true)}
                style={{ padding: '7px 18px', background: 'color-mix(in srgb, var(--link) 15%, var(--surface))', border: '1px solid rgb(var(--link-rgb) / 0.4)', borderRadius: 8, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer' }}>
                <BarChart3 size="1em" aria-hidden /> New replay session
              </button>
            </div>
          )}
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
            {sessions.map(s => (
              <SessionCard key={s.session_id} session={s}
                selected={selected?.session_id === s.session_id}
                onClick={() => setSelected(s)} />
            ))}
          </div>
        </div>

        {/* Replay player */}
        {selected && (
          <div style={{ background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 12, padding: 'var(--space-24)' }}>
            {/* Header */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-16)' }}>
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
              <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center' }}>
                {/* P&L */}
                <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700,
                  color: selected.pnl >= 0 ? 'var(--gain)' : 'var(--loss)' }}>
                  {Number.isFinite(selected.pnl) ? `${selected.pnl >= 0 ? '+' : ''}${selected.pnl.toFixed(2)}` : '—'}
                </div>
                <button onClick={() => deleteMut.mutate(selected.session_id)}
                  style={{ padding: '6px 10px', background: 'color-mix(in srgb, var(--loss) 10%, var(--surface))', color: 'var(--loss)',
                    border: '1px solid rgb(var(--loss-rgb) / 0.27)', borderRadius: 6, fontSize: 'var(--fs-label)', cursor: 'pointer' }}>
                  Delete
                </button>
                <button onClick={() => setSelected(null)}
                  style={{ padding: '6px 10px', background: 'var(--surface-hover)', color: 'var(--text-dim)',
                    border: 'none', borderRadius: 6, fontSize: 'var(--fs-body)', cursor: 'pointer' }}><X size="1em" aria-hidden /></button>
              </div>
            </div>

            {/* Progress bar */}
            <div style={{ height: 4, background: 'var(--surface-hover)', borderRadius: 2, marginBottom: 'var(--space-16)' }}>
              <div style={{
                height: '100%', borderRadius: 2, background: 'var(--link)',
                width: `${selected.total_bars > 0 ? (selected.current_bar / selected.total_bars) * 100 : 0}%`,
                transition: 'width 0.2s',
              }} />
            </div>

            {/* Chart */}
            <div style={{ marginBottom: 'var(--space-16)' }}>
              <MiniChart bars={selected.bars ?? []} currentBar={selected.current_bar} />
            </div>

            {/* Controls */}
            <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', marginBottom: 'var(--space-12)', flexWrap: 'wrap' }}>
              <button onClick={() => stepMut.mutate(selected.session_id)}
                disabled={stepMut.isPending || isFinishedSession(selected)}
                title="Step one bar (→)"
                style={{ padding: '8px 16px', background: 'var(--link)', color: 'var(--accent-ink)', border: 'none',
                  borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                  opacity: (stepMut.isPending || isFinishedSession(selected)) ? 0.5 : 1 }}>
                <SkipForward size="1em" aria-hidden /> Step
              </button>
              <button onClick={toggleAutoPlay}
                disabled={isFinishedSession(selected)}
                title="Play/Pause (Space)"
                style={{ padding: '8px 16px',
                  background: autoPlay ? 'var(--loss)' : 'var(--gain)',
                  color: 'var(--text)', border: 'none', borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                  opacity: isFinishedSession(selected) ? 0.5 : 1 }}>
                {autoPlay ? <><Pause size="1em" aria-hidden="true" /> Pause</> : '▶ Play'}
              </button>

              {/* Speed selector */}
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-4)', background: 'var(--surface)', border: '1px solid var(--border-strong)', borderRadius: 6, padding: '2px 4px' }}>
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

              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)' }}>
                <input type="number" value={runBars} onChange={e => setRunBars(Number(e.target.value))}
                  aria-label="Bars to advance" min={1} max={500} style={{ width: 60, background: 'var(--surface)', border: '1px solid var(--border-strong)',
                    borderRadius: 6, padding: '7px 8px', color: 'var(--text)', fontSize: 'var(--fs-body)'}} />
                <button onClick={() => runMut.mutate({ id: selected.session_id, bars: runBars })}
                  disabled={runMut.isPending || isFinishedSession(selected)}
                  style={{ padding: '8px 14px', background: 'var(--warn)', color: 'var(--on-warn)', border: 'none',
                    borderRadius: 6, fontSize: 'var(--fs-body)', fontWeight: 600, cursor: 'pointer',
                    opacity: (runMut.isPending || isFinishedSession(selected)) ? 0.5 : 1 }}>
                  Run {runBars}
                </button>
              </div>
              {isFinishedSession(selected) && (
                <span style={{ fontSize: 'var(--fs-body)', color: 'var(--gain)', fontWeight: 600 }}><Check size="1em" aria-hidden /> Completed</span>
              )}
            </div>
            {/* The session's own server-side transport, and the practice ticket */}
            <EngineTransport session={selected} onSession={setSelected} />
            <PracticeTicket session={selected} />

            {/* Keyboard hint */}
            <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginBottom: 'var(--space-16)' }}>
              Keyboard: <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)' }}>Space</kbd> play/pause ·
              <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)', marginLeft: 'var(--space-4)' }}>→</kbd> step ·
              <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)', marginLeft: 'var(--space-4)' }}>+/-</kbd> speed ·
              <kbd style={{ background: 'var(--raised)', padding: '1px 5px', borderRadius: 3, color: 'var(--text-muted)', marginLeft: 'var(--space-4)' }}>Esc</kbd> close
            </div>

            {/* Trade log */}
            {(selected.trades ?? []).length > 0 && (
              <div>
                <div style={{ fontSize: 'var(--fs-label)', fontWeight: 600, color: 'var(--text-muted)', marginBottom: 'var(--space-8)',
                  textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  Trades ({selected.trades.length})
                </div>
                <div style={{ maxHeight: 200, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
                  {selected.trades.map(t => (
                    <div key={t.trade_id} style={{
                      display: 'flex', gap: 'var(--space-12)', alignItems: 'center',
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
      <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap', padding: '16px 0', borderTop: '1px solid var(--border)', marginTop: 'var(--space-8)' }}>
        <Link to="/ai-chart" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)' }}><TrendingUp size="1em" aria-hidden /> AI Charts</Link>
        <Link to="/ai-strategy" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)' }}><Bot size="1em" aria-hidden /> AI Strategy</Link>
        <Link to="/walk-forward" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)' }}><BarChart3 size="1em" aria-hidden /> Walk-Forward</Link>
        <Link to="/journal" style={{ padding: '5px 12px', background: 'transparent', border: '1px solid var(--border)', borderRadius: 6, color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: 'var(--space-4)' }}><NotebookPen size="1em" aria-hidden /> Trade Journal</Link>
      </div>
    </PageShell>
  );
};

export default ReplayPage;

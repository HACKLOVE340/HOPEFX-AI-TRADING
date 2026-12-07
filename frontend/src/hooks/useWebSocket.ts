/**
 * hooks/useWebSocket.ts
 * Persistent WebSocket connection to /ws/live with:
 * - JWT auth handshake
 * - Auto-reconnect with exponential back-off (max 30s)
 * - Heartbeat / ping-pong (30s interval)
 * - Full message routing → Zustand store
 */

import { PRESENCE_SIGNALS_EVENT } from '../hub/presenceSignals';
import { useEffect, useRef, useCallback } from 'react';
import { AI_NOTICE_EVENT } from '../components/ai/proactiveNotices';
import { useStore } from '../store';
import { tradingApi, refreshSessionOnce } from './useApi';
import { getWsBase, toSlashSymbol } from '../lib/utils';
import { mergeRiskFrame } from '../lib/riskSnapshot';
import type { PriceTick, Position, Signal, AccountMetrics, MicrostructureSnapshot } from '../types';
import type { EquitySnapshot, RiskSnapshot, VolumeDeltaBar, WsNewsItem, SystemAlert, AiJobUpdate } from '../store';

// Module-level map: symbol → last known mid price, used to compute change_pct
// when the server sends 0 or omits the field.
// Capped at MAX_TRACKED_SYMBOLS entries to prevent unbounded growth when the
// server sends unexpected or malformed symbol strings. Oldest entry is evicted
// when the cap is reached (insertion-order eviction via Map iteration).
const MAX_TRACKED_SYMBOLS = 100;
const _lastMid = new Map<string, number>();

function _setLastMid(symbol: string, mid: number): void {
  if (!_lastMid.has(symbol) && _lastMid.size >= MAX_TRACKED_SYMBOLS) {
    // Evict the oldest entry (first key in Map insertion order)
    const oldest = _lastMid.keys().next().value;
    if (oldest !== undefined) _lastMid.delete(oldest);
  }
  _lastMid.set(symbol, mid);
}

// Test-only exports — not part of the public API.
// Imported by websocket_messages.test.ts to inspect and reset internal state.
export const _setLastMid_testOnly = _setLastMid;
export const _lastMid_testOnly    = _lastMid;

// VITE_WS_URL is an origin, not a complete socket URL — `.env.example`
// documents it as `wss://api.YOUR_DOMAIN`. Using it verbatim (the previous
// `_envWsUrl ?? ...`) dropped the `/ws/live` path whenever it was set, and
// resolved an empty value to '' rather than falling back. Both via getWsBase.
const WS_URL: string = `${getWsBase()}/ws/live`;

const HEARTBEAT_INTERVAL_MS  = 30_000;
const INITIAL_RECONNECT_MS   = 1_000;
const MAX_RECONNECT_MS       = 30_000;
// Cap auto-reconnect so a permanently-dead server doesn't retry forever. With
// exponential backoff capped at 30s, 15 attempts ≈ several minutes of trying.
// After the cap we fall back to REST polling and re-arm on a browser 'online'
// event (or a page refresh), so a transient outage still recovers.
const MAX_RECONNECT_ATTEMPTS = 15;
/**
 * Close codes that are the server's verdict on the credentials (api/ws_live.py
 * closes refused auth with 4001, refused access with 4003, a foreign origin
 * with 4403). Reconnecting with the same token gets the same answer, so the
 * hook waits for the token to change instead (T-11).
 */
const AUTH_REFUSED_CODES = new Set([4001, 4003, 4403]);
/** A socket must stay up this long before its success resets the backoff. */
const STABLE_CONNECTION_MS = 5_000;
// Poll REST prices when WS is not connected so the UI shows live-ish data.
const REST_POLL_INTERVAL_MS  = 5_000;
// How long without ANY server message before the feed is treated as stale.
// The socket can stay OPEN while the server sends nothing — a stalled
// broadcast loop, a frozen upstream — in which case wsStatus remains
// 'connected' and onclose never fires. Without this the UI rendered the last
// price it received indefinitely under a green indicator, with no age shown
// anywhere. Two missed heartbeats is the threshold.
// See docs/HARDENING_BACKLOG.md S9-01 / S10-05.
const FEED_STALE_AFTER_MS    = HEARTBEAT_INTERVAL_MS * 2;
// How often to re-evaluate that condition.
const FEED_STALE_CHECK_MS    = 5_000;

interface WsMessage {
  type:
    // Connection lifecycle
    | 'connected'
    | 'auth_ok'
    | 'heartbeat'
    | 'pong'
    | 'subscribed'
    | 'unsubscribed'
    | 'no_live_feed'
    | 'error'
    // Market data
    | 'price_tick'
    | 'microstructure'
    | 'volume_delta'
    | 'equity_update'
    // Trading
    | 'position_update'
    | 'position_close'
    | 'signal'
    | 'alert_triggered'
    | 'account_update'
    // Intelligence
    | 'sentiment_update'
    | 'risk_update'
    | 'news_item'
    // System events (nuclear halt, circuit breaker)
    | 'system_event'
    | 'nuclear_halt'
    // AI generations, pushed while they run (private `ai_jobs` channel)
    | 'ai_job_update'
    // The assistant speaking first about risk (private `alerts` channel)
    | 'ai_notice'
    | 'presence_signals_changed';
  data?:          unknown;
  auth_required?: boolean;
  code?:          string;
  message?:       string;
  channels?:      string[];
  user_id?:       string;
  role?:          string;
}

export function useWebSocket(enabled = true) {
  const wsRef          = useRef<WebSocket | null>(null);
  const reconnectDelay = useRef(INITIAL_RECONNECT_MS);
  const reconnectAttempts = useRef(0);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const heartbeatTimer = useRef<ReturnType<typeof setInterval> | null>(null);
  const staleTimer     = useRef<ReturnType<typeof setInterval> | null>(null);
  const restPollTimer  = useRef<ReturnType<typeof setInterval> | null>(null);
  const unmounted      = useRef(false);
  const authedRef      = useRef(false);
  // Stable ref to the latest connect function so onclose setTimeout always
  // calls the current version rather than a stale closure captured at the
  // time the WebSocket was created.
  const connectRef     = useRef<() => void>(() => {});
  // The token a socket was refused with. While the store still holds it, no
  // reconnect is attempted; a new token (login, refresh) re-arms the socket.
  const refusedTokenRef = useRef<string | null | undefined>(undefined);

  // Stable ref to useStore.getState — never changes, so it's safe in
  // useCallback deps without causing reconnect loops on every render.
  const getState = useStore.getState;

  const handleMessage = useCallback((raw: string) => {
    let msg: WsMessage;
    try { msg = JSON.parse(raw) as WsMessage; }
    catch { return; }

    const {
      setWsStatus, setHeartbeat, setPrice,
      upsertPosition, removePosition, addSignal, setAccount,
      setMicrostructure, setVolumeDelta, setSentiment,
      setRiskSnapshot, setEquitySnapshot, addNewsItem, setSystemAlert,
      setNoLiveFeed, markDataReceived, upsertAiJob,
    } = getState();

    // Any parsed server message is evidence the feed is alive. Recorded before
    // the switch so it covers every message type, including ones added later.
    markDataReceived();

    switch (msg.type) {
      case 'connected':
        if (msg.auth_required) {
          // Async: refresh token if it's null (happens after page reload because
          // the JWT lives in memory only and isn't persisted to localStorage).
          const sendAuth = async () => {
            let token = getState().token;
            if (!token) {
              try {
                // Goes through the shared single-flight refresh. A second
                // rotation from this socket would spend the same refresh token
                // a concurrent request already spent, and the server would end
                // the session.
                const outcome = await refreshSessionOnce();
                if (outcome.token) token = outcome.token;
              } catch { /* refresh failed — WS will retry */ }
            }
            if (token && wsRef.current?.readyState === WebSocket.OPEN) {
              wsRef.current.send(JSON.stringify({ type: 'auth', token: `Bearer ${token}` }));
            }
          };
          void sendAuth();
        } else {
          authedRef.current = true;
          setWsStatus('connected');
          wsRef.current?.send(JSON.stringify({
            type: 'subscribe',
            channels: ['prices', 'positions', 'signals', 'account', 'alerts',
                       'microstructure', 'volume_delta', 'sentiment', 'risk', 'equity', 'news', 'system',
                       // `ai_jobs` is a PRIVATE channel: the server refuses to
                       // deliver it on the implicit "no subscription = all
                       // channels" path, so it has to be asked for by name here
                       // or nothing arrives and the workbench polls forever.
                       'ai_jobs'],
          }));
        }
        break;

      case 'auth_ok':
        authedRef.current = true;
        setWsStatus('connected');
        // Clear stale no-live-feed banner on successful reconnect.
        setNoLiveFeed(false);
        // Include 'system' channel so nuclear_halt / circuit_breaker events
        // are received after auth-required reconnects (was missing here but
        // present in the non-auth 'connected' path).
        wsRef.current?.send(JSON.stringify({
          type: 'subscribe',
          channels: ['prices', 'positions', 'signals', 'account', 'alerts',
                     'microstructure', 'volume_delta', 'sentiment', 'risk', 'equity', 'news', 'system',
                     // Private channel — see the note on the other subscribe.
                     'ai_jobs'],
        }));
        break;

      case 'price_tick': {
        const raw = msg.data as PriceTick;
        // Compute change_pct from previous mid if server sends 0 or omits it.
        // _lastMid is a module-level map so it persists across reconnects.
        const mid = raw.mid ?? ((raw.bid + raw.ask) / 2);
        const prev = _lastMid.get(raw.symbol);
        const computed_change_pct = raw.change_pct
          ? raw.change_pct
          : prev != null && prev !== 0
            ? ((mid - prev) / prev) * 100
            : 0;
        _setLastMid(raw.symbol, mid);
        const tick: PriceTick = { ...raw, change_pct: computed_change_pct };
        setPrice(tick);
        // Clear the no-live-feed banner once real ticks arrive.
        if (tick.paper_only || tick.source === 'paper_reference' || tick.source === 'simulated') {
          setNoLiveFeed(true, 'Paper/testing reference — not a live market quote. Configure a spot provider for live XAUUSD.');
        } else if (tick.symbol === 'XAU/USD' && getState().noLiveFeed) setNoLiveFeed(false);
        break;
      }

      case 'position_update': {
        const raw = msg.data as Record<string, unknown>;
        const pos: Position = {
          ...raw,
          size: (raw.size as number) ?? (raw.quantity as number) ?? 0,
          realized_pnl: (raw.realized_pnl as number) ?? 0,
        } as Position;
        upsertPosition(pos);
        break;
      }

      case 'position_close':
        removePosition((msg.data as { id: string }).id);
        break;

      case 'signal':
        addSignal(msg.data as Signal);
        break;

      case 'alert_triggered':
        getState().addTriggeredAlert(msg.data as import('../store').TriggeredAlert);
        break;

      case 'account_update':
        setAccount(msg.data as AccountMetrics);
        break;

      case 'heartbeat':
        setHeartbeat(Date.now());
        if (wsRef.current?.readyState === WebSocket.OPEN) {
          wsRef.current.send(JSON.stringify({ type: 'ping' }));
        }
        break;

      // ── chart-bot channel ─────────────────────────────────────────────────

      case 'microstructure':
        setMicrostructure(msg.data as MicrostructureSnapshot);
        break;

      case 'volume_delta':
        setVolumeDelta(msg.data as VolumeDeltaBar);
        break;

      case 'sentiment_update': {
        // Server sends { signal: SentimentSignal, recent_articles: NewsArticle[] }
        const rawSentiment = msg.data as { signal: unknown; recent_articles: unknown[] };
        setSentiment({
          signal: rawSentiment?.signal as import('../types').SentimentSignal,
          recent_articles: (rawSentiment?.recent_articles ?? []) as import('../types').NewsArticle[],
        });
        break;
      }

      case 'risk_update':
        // Merge, never replace: a frame often carries only some fields, and
        // replacing erased the REST-measured zeros (audit R-01).
        setRiskSnapshot(mergeRiskFrame(useStore.getState().riskSnapshot, msg.data as Partial<RiskSnapshot>));
        break;

      case 'equity_update':
        setEquitySnapshot(msg.data as EquitySnapshot);
        break;

      case 'news_item':
        addNewsItem(msg.data as WsNewsItem);
        break;

      case 'system_event':
      case 'nuclear_halt': {
        const alert = msg.data as SystemAlert;
        setSystemAlert(alert);
        break;
      }

      case 'ai_notice':
        // The assistant raised something unprompted (a risk threshold). Any
        // open chat listens for this and refetches its notices; the socket
        // hook does not hold chat state.
        window.dispatchEvent(new CustomEvent(AI_NOTICE_EVENT, { detail: msg.data }));
        break;

      case 'presence_signals_changed':
        // Content-free by design (api/ai_presence_signals.py): the presence
        // re-reads its authenticated route rather than trusting the socket.
        window.dispatchEvent(new CustomEvent(PRESENCE_SIGNALS_EVENT));
        break;

      case 'ai_job_update': {
        // A generation said something while it was running. The workbench also
        // polls, so this is an improvement in latency rather than the only way
        // the panel ever learns anything — which is why a malformed frame is
        // dropped silently instead of surfaced.
        const job = msg.data as AiJobUpdate | undefined;
        if (job && typeof job.id === 'string') upsertAiJob(job);
        break;
      }

      // ── server acknowledgements ───────────────────────────────────────────

      case 'subscribed':
        // Server confirmed channel subscription — no state change needed.
        break;

      case 'unsubscribed':
        // Server confirmed channel unsubscription — no state change needed.
        break;

      case 'pong':
        // Server pong in response to our ping — liveness confirmed.
        setHeartbeat(Date.now());
        break;

      case 'no_live_feed':
        getState().setNoLiveFeed(true, msg.message ?? 'No live broker feed — prices may be delayed.');
        break;

      case 'error':
        console.warn('[WS] Server error:', msg.code, msg.message);
        if (msg.code === 'AUTH_FAILED' || msg.code === 'AUTH_REQUIRED') {
          setWsStatus('error');
        }
        break;

      default:
        break;
    }
  }, [getState]);

  const startHeartbeat = useCallback((ws: WebSocket) => {
    if (heartbeatTimer.current) clearInterval(heartbeatTimer.current);
    heartbeatTimer.current = setInterval(() => {
      if (ws.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'ping' }));
      }
    }, HEARTBEAT_INTERVAL_MS);
  }, []);

  /**
   * Watchdog: flip `feedStale` when nothing has arrived for
   * FEED_STALE_AFTER_MS.
   *
   * This is the consumer that was missing. `lastHeartbeat` was written to the
   * store on every heartbeat and read nowhere outside test files — no
   * component, selector or interval ever compared it against `Date.now()`. The
   * `noLiveFeed` banner is not a substitute: it only fires when the *server*
   * volunteers that condition, which a stalled server cannot do.
   * See docs/HARDENING_BACKLOG.md S9-01.
   */
  const startFeedWatchdog = useCallback(() => {
    if (staleTimer.current) clearInterval(staleTimer.current);
    staleTimer.current = setInterval(() => {
      const { lastDataAt, feedStale, setFeedStale, wsStatus } = getState();
      if (wsStatus !== 'connected') return;   // disconnection is already surfaced
      if (lastDataAt == null) return;         // nothing received yet
      const stale = Date.now() - lastDataAt > FEED_STALE_AFTER_MS;
      if (stale !== feedStale) setFeedStale(stale);
    }, FEED_STALE_CHECK_MS);
  }, [getState]);

  /**
   * Normalise a symbol key from the REST /trading/prices response to the
   * slash format used by the WebSocket price_tick messages (e.g. "XAU/USD").
   *
   * The REST endpoint may return:
   *   "XAUUSD"   (broker path — no separator, 6 chars)
   *   "XAU/USD"  (price-engine path — already correct)
   *   "XAU_USD"  (legacy — underscore)
   *   "BTCUSDT"  (7-char crypto: BTC/USDT)
   *   "BTCUSD"   (6-char crypto: BTC/USD)
   *
   * We convert all forms to "BASE/QUOTE" so store keys are consistent.
   * Standard FX and metals use 3-char codes on each side (6 total).
   * Crypto pairs with USDT/BUSD quote use 3+4 = 7 chars.
   */
  const normaliseSymbol = useCallback((raw: string): string => {
    // Underscore separator → slash (legacy form)
    if (raw.includes('_')) return raw.replace('_', '/');
    // 7-char: 3-char base + 4-char quote (e.g. BTCUSDT → BTC/USDT)
    if (raw.length === 7) return `${raw.slice(0, 3)}/${raw.slice(3)}`;
    // Everything else delegates to the one shared slash rule: six LETTERS
    // split 3/3, any other shape (USOIL, US30, NAS100, already-slash) passes
    // through unchanged. Slicing a six-char index used to yield NAS/100 —
    // a key no broadcast, gate or order matches (ADR 0048).
    return toSlashSymbol(raw);
  }, []);

  /** Poll REST prices when WS is unavailable so the UI shows recent data. */
  const pollRestPrices = useCallback(async () => {
    const token = getState().token;
    if (!token) return; // not authenticated — skip silently
    try {
      const res = await tradingApi.prices();
      const { setPrice } = getState();
      const now = Date.now();
      for (const [rawSymbol, raw] of Object.entries(res.data)) {
        const symbol = normaliseSymbol(rawSymbol);
        const mid    = (raw.bid + raw.ask) / 2;
        const prev   = _lastMid.get(symbol);
        const rawAny = raw as Record<string, unknown>;
        const change_pct = prev != null && prev !== 0
          ? ((mid - prev) / prev) * 100
          : (typeof rawAny['change_pct'] === 'number' ? (rawAny['change_pct'] as number) : 0);
        _setLastMid(symbol, mid);
        setPrice({
          symbol,
          bid:        raw.bid,
          ask:        raw.ask,
          mid,
          spread:     raw.ask - raw.bid,
          timestamp:  raw.timestamp ? raw.timestamp * 1000 : now,
          change_pct,
          source: typeof rawAny['source'] === 'string' ? rawAny['source'] : undefined,
          paper_only: rawAny['paper_only'] === true,
          market_live: rawAny['market_live'] === true,
          stale: rawAny['stale'] === true,
        });
        if (symbol === 'XAU/USD' && rawAny['paper_only'] === true) {
          getState().setNoLiveFeed(true, 'Paper reference — not live spot XAUUSD.');
        }
      }
    } catch {
      // Non-fatal — WS reconnect will restore live data
    }
  }, [getState, normaliseSymbol]);

  const startRestPoll = useCallback(() => {
    if (restPollTimer.current) return; // already running
    void pollRestPrices(); // immediate fetch
    restPollTimer.current = setInterval(pollRestPrices, REST_POLL_INTERVAL_MS);
  }, [pollRestPrices]);

  const stopRestPoll = useCallback(() => {
    if (restPollTimer.current) {
      clearInterval(restPollTimer.current);
      restPollTimer.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    if (unmounted.current) return;
    if (wsRef.current?.readyState === WebSocket.OPEN) return;

    getState().setWsStatus('connecting');
    authedRef.current = false;

    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;

    let openedAt = 0;
    ws.onopen = () => {
      if (unmounted.current) { ws.close(); return; }
      // The backoff is NOT reset here. A server that accepts the TCP/upgrade
      // and then closes (refused auth, overload) used to reset it on every
      // attempt, so the hook opened a new socket every second for ever (T-11:
      // 60 sockets a minute, measured). It is reset in onclose only when the
      // socket stayed up for STABLE_CONNECTION_MS.
      openedAt = Date.now();
      stopRestPoll(); // WS is up — stop REST polling
      startHeartbeat(ws);
      startFeedWatchdog();
    };

    ws.onmessage = (event) => handleMessage(event.data as string);
    ws.onerror = () => {
      // Only update status here. Do NOT start the REST poll — onclose always
      // fires after onerror, so starting the poll here creates a race where
      // both WS (still in CLOSING state) and REST poll run simultaneously,
      // producing duplicate price updates until onopen fires on reconnect.
      getState().setWsStatus('error');
    };

    ws.onclose = (event?: CloseEvent) => {
      if (heartbeatTimer.current) clearInterval(heartbeatTimer.current);
      if (staleTimer.current) clearInterval(staleTimer.current);
      if (unmounted.current) return;
      getState().setWsStatus('disconnected');
      authedRef.current = false;
      if (openedAt && Date.now() - openedAt >= STABLE_CONNECTION_MS) {
        reconnectDelay.current = INITIAL_RECONNECT_MS;
        reconnectAttempts.current = 0;
      }
      if (event && AUTH_REFUSED_CODES.has(event.code)) {
        // Refused credentials: REST polling carries the page; the token
        // subscription below reconnects when the session gets a new token.
        refusedTokenRef.current = getState().token ?? null;
        startRestPoll();
        return;
      }
      // Start REST fallback only here — onclose is the definitive signal that
      // the connection is gone (fires after onerror when there is an error,
      // and directly when the server closes cleanly).
      startRestPoll();
      // Stop retrying after the cap — REST polling stays as the live-data
      // fallback. The 'online' listener (below) re-arms on network recovery.
      if (reconnectAttempts.current >= MAX_RECONNECT_ATTEMPTS) {
        return;
      }
      reconnectAttempts.current += 1;
      const delay = reconnectDelay.current;
      // Add ±10% jitter to prevent thundering herd when many clients reconnect
      const jitter = delay * (0.9 + Math.random() * 0.2);
      reconnectDelay.current = Math.min(delay * 2, MAX_RECONNECT_MS);
      // Use connectRef so the timeout always calls the latest connect function
      // rather than the stale closure captured when this WebSocket was created.
      reconnectTimer.current = setTimeout(() => connectRef.current(), jitter);
    };
  }, [handleMessage, getState, startHeartbeat, startFeedWatchdog, startRestPoll, stopRestPoll]);

  // Keep connectRef current so onclose setTimeout always calls the latest version.
  useEffect(() => {
    connectRef.current = connect;
  });

  useEffect(() => {
    if (!enabled) return;
    unmounted.current = false;
    connect();

    // Re-arm reconnect when the browser regains connectivity, so a long outage
    // that exhausted MAX_RECONNECT_ATTEMPTS recovers without a page refresh.
    const onOnline = () => {
      if (unmounted.current) return;
      if (wsRef.current?.readyState === WebSocket.OPEN) return;
      reconnectAttempts.current = 0;
      reconnectDelay.current = INITIAL_RECONNECT_MS;
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      connectRef.current();
    };
    window.addEventListener('online', onOnline);

    // A socket refused for its credentials waits for new ones (T-11).
    const unsubToken = useStore.subscribe((state, prev) => {
      if (state.token === prev.token) return;
      if (refusedTokenRef.current === undefined) return;
      if (state.token === refusedTokenRef.current) return;
      refusedTokenRef.current = undefined;
      reconnectAttempts.current = 0;
      reconnectDelay.current = INITIAL_RECONNECT_MS;
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      connectRef.current();
    });

    return () => {
      unmounted.current = true;
      window.removeEventListener('online', onOnline);
      unsubToken();
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      if (heartbeatTimer.current) clearInterval(heartbeatTimer.current);
      if (staleTimer.current) clearInterval(staleTimer.current);
      stopRestPoll();
      wsRef.current?.close();
    };
  }, [enabled, connect, stopRestPoll]);

  const send = useCallback((msg: object) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(msg));
    }
  }, []);

  return { send };
}

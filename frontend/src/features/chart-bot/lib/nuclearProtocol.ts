/**
 * What `/ws/nuclear` actually sends, read for what it is.
 *
 * This file exists because the page was measured, not guessed. On the running deployment `/nuclear` reported
 * **`NUCLEAR WS: LIVE`** while its chart, price and nuclear panels were empty — and the reason was a contract
 * mismatch that failed *silently*:
 *
 *   server  →  {"type": "nuclear_chart_update", "data": {severity, nuclear_level, action, …}}
 *   client  →  const m = msg as NuclearChartState; if (m.nuclear != null) setChartState(m)
 *
 * `data` was never unwrapped, so `m.nuclear` was always `undefined`, so **every** snapshot was dropped — no
 * `else`, no counter, no log, nothing on screen. The socket was genuinely open, which is why the page could
 * truthfully say LIVE and still be showing nothing at all. A status snapshot (severity, level, action) was
 * arriving every two seconds and being thrown away.
 *
 * The rule here is the platform's own (`components/figureAnswerRows.ts`, `lib/timeframeState.ts`): **a page
 * may not claim a state it cannot show, and a message it cannot use must be reported rather than swallowed.**
 * So the reader classifies a message by *what it carries*, never by trusting the `type` string alone —
 * the envelope is exactly what lied — and it returns the list of fields the message did not bring, so the
 * page can name what is missing instead of quietly drawing an empty box.
 *
 * Pure, so all of it is testable without a socket.
 */

export type SnapshotKind =
  /** Carries what the chart draws from: price and/or bars per timeframe. */
  | 'chart_state'
  /** Supervisor status only — severity, level, action, explanation. The shape the endpoint actually sends. */
  | 'status_snapshot'
  | 'alert'
  | 'control'
  | 'malformed';

export interface ReadMessage {
  readonly kind: SnapshotKind;
  /**
   * The type the envelope declared (`''` when it declared none).
   *
   * Kept because the payload is unwrapped: a `nuclear_resume` frame carries `{ts}` inside `data`, so the
   * frame's *name* is the only thing that says what it means. The name is data for lifecycle frames, never
   * for `nuclear_chart_update` — that is the one type measured lying about its own shape.
   */
  readonly messageType: string;
  /** The payload with any `data` envelope removed; `null` when nothing could be read. */
  readonly payload: Record<string, unknown> | null;
  /** Fields the payload did carry, from the list this kind needs. */
  readonly present: readonly string[];
  /** Fields this kind needs and the payload did not carry. Never empty just to look tidy. */
  readonly missing: readonly string[];
  /**
   * What the **chart** needs and this message did not bring, whatever kind it turned out to be.
   *
   * Separate from `missing` on purpose: a status snapshot is complete for what it is (severity, level,
   * action) and still useless to the chart. Saying "status only: no bars" is the honest sentence; saying
   * "this status snapshot is missing severity" would be a different, wrong one.
   */
  readonly chartFieldsMissing: readonly string[];
  /** One line an operator can act on, or `null` when the message is unremarkable. */
  readonly diagnosis: string | null;
}

/** What the chart needs before it can draw a candle. */
const CHART_FIELDS = ['ts', 'price', 'bars'] as const;
/** What the nuclear panels need before they can speak. */
const STATUS_FIELDS = ['severity', 'nuclear_level', 'action', 'trading_paused'] as const;

const isRecord = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v);

/** A field counts as present when it is there and not null/undefined — an empty array is a real answer. */
const has = (o: Record<string, unknown>, key: string): boolean => o[key] !== undefined && o[key] !== null;

const partition = (
  payload: Record<string, unknown>,
  fields: readonly string[],
): { present: string[]; missing: string[] } => ({
  present: fields.filter((f) => has(payload, f)),
  missing: fields.filter((f) => !has(payload, f)),
});

/**
 * Read one inbound websocket frame.
 *
 * Accepts the frame the way it arrives (string), never a pre-cast object: casting is what let the envelope
 * mismatch through in the first place.
 */
export function readMessage(raw: unknown): ReadMessage {
  if (typeof raw !== 'string') {
    return {
      kind: 'malformed',
      messageType: '',
      payload: null,
      present: [],
      missing: [...CHART_FIELDS],
      chartFieldsMissing: [...CHART_FIELDS],
      diagnosis: 'A frame arrived that was not text and could not be read.',
    };
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return {
      kind: 'malformed',
      messageType: '',
      payload: null,
      present: [],
      missing: [...CHART_FIELDS],
      chartFieldsMissing: [...CHART_FIELDS],
      diagnosis: `A frame arrived that is not JSON (${raw.slice(0, 40)}…).`,
    };
  }
  if (!isRecord(parsed)) {
    return {
      kind: 'malformed',
      messageType: '',
      payload: null,
      present: [],
      missing: [...CHART_FIELDS],
      chartFieldsMissing: [...CHART_FIELDS],
      diagnosis: 'A frame arrived that is JSON but not an object.',
    };
  }

  // The envelope is unwrapped, not trusted: the server puts status snapshots under `data`, while the chart
  // engine's own snapshot is flat. Both are legal; the *content* decides which one this is.
  const payload = isRecord(parsed.data) ? parsed.data : parsed;
  const type = typeof parsed.type === 'string' ? parsed.type : '';

  // Lifecycle frames keep their own meaning: `nuclear_alert` and `nuclear_resume` carry a `ts`/`severity` in
  // their payload, so letting content decide for them would read an alert as a chart update. Their name is
  // the semantic. `nuclear_chart_update` is the exception, and the reason this file exists: it was measured
  // announcing a status payload, so for it — and for any unknown type — content decides.
  if (type === 'nuclear_alert') {
    return { kind: 'alert', messageType: type, payload, present: [], missing: [], chartFieldsMissing: [], diagnosis: null };
  }
  if (['heartbeat', 'pong', 'connected', 'auth_ok', 'error', 'nuclear_resume', 'nuclear_unavailable'].includes(type)) {
    return { kind: 'control', messageType: type, payload, present: [], missing: [], chartFieldsMissing: [], diagnosis: null };
  }

  const chart = partition(payload, CHART_FIELDS);
  const status = partition(payload, STATUS_FIELDS);
  const looksLikeChart = chart.present.length > 0;
  const looksLikeStatus = status.present.length > 0;

  if (looksLikeChart) {
    return {
      kind: 'chart_state',
      messageType: type,
      payload,
      present: chart.present,
      missing: chart.missing,
      chartFieldsMissing: chart.missing,
      // Partial is useful and must be labelled: bars without a price is a chart with no header.
      diagnosis: chart.missing.length
        ? `The chart snapshot arrived without ${chart.missing.join(', ')}.`
        : null,
    };
  }

  if (looksLikeStatus) {
    return {
      kind: 'status_snapshot',
      messageType: type,
      payload,
      present: status.present,
      missing: status.missing,
      chartFieldsMissing: chart.missing,
      // Named, not implied. A status snapshot is a legitimate thing to receive — it is simply not a chart.
      diagnosis: `Status only: no ${CHART_FIELDS.filter((f) => !has(payload, f)).join(', ')} in this snapshot, so it cannot feed the chart.`,
    };
  }

  // Something arrived and it matched nothing this page can use. That is a defect to report, not to drop.
  return {
    kind: 'malformed',
    messageType: type,
    payload,
    present: [],
    missing: [...CHART_FIELDS, ...STATUS_FIELDS],
    chartFieldsMissing: [...CHART_FIELDS],
    diagnosis: `An unrecognised message arrived (type "${type || 'none'}", ${Object.keys(payload).length} field(s)) and was not used.`,
  };
}

export interface FeedState {
  readonly wsStatus: string;
  /** Messages read since the page opened. */
  readonly received: number;
  /** Messages whose content reached the store. */
  readonly applied: number;
  /** Messages that could not be used, with the reason for the newest one. */
  readonly dropped: number;
  readonly lastDiagnosis: string | null;
  /** Whether any price or candles have ever arrived on this channel. */
  readonly chartReady: boolean;
  readonly connectedSince: number | null;
  readonly lastMessageAt: number | null;
  readonly now: number;
}

/** Seconds, whole, never rendered as a fake precision. */
const seconds = (ms: number): string => `${Math.max(0, Math.round(ms / 1000))}s`;

/**
 * The transport's own label. Derived from the data as well as the socket, because a socket that is up and
 * sending nothing must not read `LIVE` — that is the label this page had while its chart was blank.
 */
export function transportLabel(feed: FeedState): { label: string; tone: 'live' | 'idle' | 'down' | 'warn' } {
  if (feed.wsStatus === 'connected' && feed.chartReady) return { label: 'LIVE', tone: 'live' };
  if (feed.wsStatus === 'connected') return { label: 'WS UP · NO DATA', tone: 'warn' };
  if (feed.wsStatus === 'connecting') return { label: 'CONNECTING…', tone: 'idle' };
  if (feed.wsStatus === 'error') return { label: 'ERROR', tone: 'down' };
  if (feed.wsStatus === 'unavailable') return { label: 'UNAVAILABLE', tone: 'down' };
  return { label: 'OFFLINE', tone: 'down' };
}

/**
 * One line under the chart saying what the feed is doing — `null` when there is nothing to add.
 *
 * Concise on purpose: the standard is a useful sentence, not a paragraph. It states the transport, whether
 * anything has arrived, and what that means for what is drawn.
 */
export function feedLine(feed: FeedState): string | null {
  if (feed.dropped > 0) {
    const why = feed.lastDiagnosis ? ` ${feed.lastDiagnosis}` : '';
    return `${feed.dropped} of ${feed.received} messages from the nuclear feed could not be used.${why}`;
  }

  if (feed.wsStatus === 'connected') {
    // Nothing is wrong with an empty chart as long as the page says why it is empty.
    if (!feed.chartReady) {
      const age = feed.connectedSince !== null ? ` for ${seconds(feed.now - feed.connectedSince)}` : '';
      const status = feed.applied
        ? `${feed.applied} status snapshot${feed.applied === 1 ? '' : 's'} (severity, level, action)`
        : 'nothing';
      return `Connected${age}, and the feed has sent ${status} but no price or candles. The chart stays empty rather than drawing another source's figures.`;
    }
    return null;
  }

  if (feed.wsStatus === 'connecting') return 'Connecting to the nuclear feed…';
  if (feed.wsStatus === 'unavailable') {
    return 'The nuclear engine did not load on the server, so this page cannot be live. The server said so and this page has stopped reconnecting.';
  }
  if (feed.wsStatus === 'error') return 'The nuclear feed reported an error. Nothing on this page is live.';
  const age = feed.lastMessageAt !== null ? ` Last message ${seconds(feed.now - feed.lastMessageAt)} ago.` : '';
  return `The nuclear feed is not connected, so nothing on this page is live.${age}`;
}

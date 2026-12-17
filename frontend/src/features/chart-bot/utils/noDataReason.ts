/**
 * Why the chart has no data — the reason, not a guess about the reader.
 *
 * Measured 2026-10-16 in Chromium on /ai-chart against the running stack: with no
 * market-data provider configured, every instrument answers `503 ohlcv_unavailable`
 * ("No real OHLCV data available for XAGUSD"), including the three that were always
 * permitted. The chart's empty state said:
 *
 *     "No market data for XAG/USD 1h yet — fetching from the live price layer.
 *      If this persists, check your internet connection."
 *
 * Both halves are wrong in that case. There is nothing to fetch — no source is
 * configured — and the reader's connection is fine; the request arrived and the
 * server answered it. Sending someone to check their wifi for a server-side absence
 * of data is the same class of untruth as F-208's "empty" screen for an unreadable
 * store, and it hides the operator action that would actually fix it.
 *
 * The classifications below are mutually exclusive on purpose: telling them apart is
 * the whole job. A timeout, a 5xx and a refused permission must not share one message,
 * and only a *transport* failure is allowed to mention connectivity.
 */

/** The server's own body shape for an unavailable feed (api/trading.py `_ohlcv_unavailable_detail`). */
export interface ServerErrorBody {
  error?: string;
  message?: string;
  detail?: string;
}

/** The parts of an axios error this needs — kept structural so a test double need not be an axios object. */
export interface OhlcvErrorLike {
  /** `unknown` on purpose: the shape is whatever the service sent, and it must be narrowed, not assumed. */
  response?: { status?: number; data?: unknown } | null;
  code?: string;
  message?: string;
}

export interface NoDataReason {
  /** One line for the reader. */
  text: string;
  /**
   * Who can act on it — deliberately explicit, because the previous copy assigned the
   * fault to the reader for a condition only an operator can change.
   */
  fault: 'server' | 'session' | 'transport' | 'unknown';
}

const bodyOf = (err: OhlcvErrorLike): ServerErrorBody => {
  const data = err.response?.data;
  if (!data || typeof data !== 'object') return typeof data === 'string' ? { detail: data } : {};
  // FastAPI wraps a structured refusal under `detail`. Captured live 2026-10-16 from
  // `GET /api/trading/ohlcv/XAG%2FUSD`:
  //
  //   {"detail":{"error":"ohlcv_unavailable","message":"No real OHLCV data available for
  //    XAGUSD 1h. The price engine and all fallback feeds are currently unavailable.
  //    Configure a live data feed (GOLDAPI_IO_KEY, OANDA_API_KEY, etc.).","symbol":"XAGUSD",
  //    "timeframe":"1h","available_timeframes":[]}}
  //
  // The message lives INSIDE that object. Reading the top level as if it were the flat
  // shape printed `"[object Object]"` into the chart's empty state the first time this
  // ran against the real service — a fixture typed from the same misunderstanding as the
  // parser cannot catch that, which is why the test below uses this exact body.
  const nested = (data as { detail?: unknown }).detail;
  if (nested && typeof nested === 'object') return nested as ServerErrorBody;
  return data as ServerErrorBody;
};

/**
 * The sentence to show in the chart's empty state.
 *
 * `symbol` is what the reader chose (e.g. `XAG/USD`) and is quoted as-is; the server's
 * own explanation is appended when it has one, so the operator sees the same words the
 * API used rather than a paraphrase.
 */
export function noDataReason(
  error: OhlcvErrorLike | null | undefined,
  symbol: string,
  timeframe: string,
): NoDataReason {
  const status = error?.response?.status;
  const body = error ? bodyOf(error) : {};
  const serverSaid = body.message ?? body.detail ?? '';

  // ── the platform answered, and the answer is "there is no feed" ───────────────
  if (status === 503 || body.error === 'ohlcv_unavailable') {
    return {
      fault: 'server',
      text:
        `No market-data source is configured for ${symbol} ${timeframe} on this deployment.` +
        (serverSaid ? ` The market-data service said: “${serverSaid}”` : '') +
        ' This is a deployment setting, not a problem with your connection.',
    };
  }

  // ── the platform answered, and the answer is "not for you" ───────────────────
  if (status === 401 || status === 403) {
    return {
      fault: 'session',
      text:
        `The platform refused this session's request for ${symbol} ${timeframe}` +
        ` (HTTP ${status}). Sign in again, or ask an administrator for market-data access.`,
    };
  }

  // ── the platform answered with an error of its own ───────────────────────────
  if (typeof status === 'number' && status >= 500) {
    return {
      fault: 'server',
      text:
        `The market-data service failed to answer for ${symbol} ${timeframe}` +
        ` (HTTP ${status}).` +
        (serverSaid ? ` It said: “${serverSaid}”` : ' This is a server-side failure.'),
    };
  }
  if (typeof status === 'number') {
    return {
      fault: 'server',
      text:
        `The market-data request for ${symbol} ${timeframe} was refused` +
        ` (HTTP ${status}).` +
        (serverSaid ? ` The service said: “${serverSaid}”` : ''),
    };
  }

  // ── nothing came back: this is the only case where connectivity is the story ──
  if (error) {
    return {
      fault: 'transport',
      text:
        `Could not reach the market-data service for ${symbol} ${timeframe}.` +
        ' The request did not complete — check your connection, then retry.',
    };
  }

  // ── no error and no bars: the store is genuinely empty, not broken ────────────
  return {
    fault: 'unknown',
    text:
      `No market data has been recorded for ${symbol} ${timeframe} yet.` +
      ' Nothing failed; there is simply nothing to draw for this instrument and timeframe.',
  };
}

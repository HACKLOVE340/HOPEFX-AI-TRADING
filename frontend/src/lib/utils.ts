/**
 * lib/utils.ts — shared utility functions for the trading UI.
 */

import { clsx, type ClassValue } from 'clsx';
import { twMerge } from 'tailwind-merge';

// ── Tailwind class merger ─────────────────────────────────────────────────────

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

// ── Symbol normalisation ──────────────────────────────────────────────────────
// The UI shows instruments as "XAU/USD" but the backend validates every order
// to canonical MT5 form ("XAUUSD"), and the WS/price feeds sometimes use
// "XAU_USD". Comparing these with === silently fails: a position stored as
// "XAUUSD" never matches a panel filtering on "XAU/USD", so the user's own
// open trades and signals disappear from symbol-scoped views. Always compare
// through these helpers, never with raw ===.

/** Canonical, comparison-safe form of a symbol: uppercase, no separators. */
export function canonicalSymbol(s: string | null | undefined): string {
  if (!s) return '';
  return s.replace(/[/_\-\s]/g, '').toUpperCase();
}

/** True when two symbols refer to the same instrument regardless of formatting. */
export function sameSymbol(a: string | null | undefined, b: string | null | undefined): boolean {
  return canonicalSymbol(a) === canonicalSymbol(b);
}
/**
 * Normalise a position's direction to 'long' | 'short' | null.
 *
 * The API is inconsistent: some endpoints return `side`, others `direction`, and
 * either may be absent — which is why `pos.direction.toLowerCase()` crashed
 * PnLDashboard (audit #37/#40) while three other call sites each wrote their own
 * slightly different comparison. `null` means "not reported", which callers must
 * render as unknown rather than defaulting to short.
 */
export function positionSide(
  pos: { side?: string | null; direction?: string | null } | null | undefined,
): 'long' | 'short' | null {
  const raw = (pos?.side ?? pos?.direction ?? '').toString().trim().toLowerCase();
  if (!raw) return null;
  if (raw === 'long' || raw === 'buy' || raw === 'b') return 'long';
  if (raw === 'short' || raw === 'sell' || raw === 's') return 'short';
  return null;
}

/**
 * Convert a compact pair symbol to the slash form the price feed keys on:
 * `XAUUSD` → `XAU/USD`. Already-slashed input is returned unchanged.
 *
 * Watchlist previously did this with a hardcoded chain of five .replace() calls
 * while offering ten symbols, so ETHUSD, USDCAD, AUDUSD, USDCHF and NZDUSD never
 * matched a feed key and showed no live price at all. Three other sites did it
 * with `sym.slice(0,3) + '/' + sym.slice(3)`, which is the same rule written a
 * fourth time and silently wrong for anything that is not six characters.
 */
export function toSlashSymbol(symbol: string): string {
  if (!symbol || symbol.includes('/')) return symbol;
  // Six LETTERS split 3/3. Six characters that are not letters — NAS100 — or
  // any other length — USOIL, US30 — pass through unchanged: slicing them
  // yields a nonsense pair (NAS/100) that no price key or order gate matches.
  // This is the same rule the trade strip's derivation uses (ADR 0048), and
  // the one rule for the whole client.
  // The underscore form (XAU_USD) is a real spelling here too: the settings,
  // data-layer and ML layers use it, and api/ws_live.py::_to_slash folds it.
  if (/^[a-zA-Z]{3}_[a-zA-Z]{3}$/.test(symbol)) return symbol.replace('_', '/');
  if (!/^[a-zA-Z]{6}$/.test(symbol)) return symbol;
  return `${symbol.slice(0, 3)}/${symbol.slice(3)}`;
}


// ── Safe redirect validation ──────────────────────────────────────────────────
/**
 * True only for a same-origin, root-relative path safe to pass to navigate().
 *
 * The login page reads its post-auth destination from a user-controlled `?next=`
 * param. Without this guard, `?next=//evil.com` (protocol-relative) or the
 * backslash variants `/\evil.com` / `\\evil.com` are an open redirect — and the
 * installed react-router has an unpatched advisory (GHSA open-redirect via
 * backslash, CVE-2025-68470 bypass) that its own internal check does not stop.
 * Validating here closes it regardless of the router version.
 */
export function isSafeRedirectPath(path: string | null | undefined): boolean {
  if (!path || typeof path !== 'string') return false;
  if (!path.startsWith('/')) return false;          // must be root-relative
  if (path.startsWith('//')) return false;          // protocol-relative → external
  if (path.includes('\\')) return false;            // backslash bypass tricks
  if (/^\/[a-z][a-z0-9+.-]*:/i.test(path)) return false; // /javascript:, /data:, …
  return true;
}

// ── Number formatting ─────────────────────────────────────────────────────────

/** Format a price with fixed decimal places, e.g. 2345.67 → "2,345.67" */
export function fmtPrice(value: number | null | undefined, decimals = 2): string {
  if (value == null || !isFinite(value)) return '—';
  return value.toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

/** Format a percentage, e.g. 0.0523 → "+5.23%" */
export function fmtPct(value: number | null | undefined, decimals = 2): string {
  if (value == null || !isFinite(value)) return '—';
  const sign = value >= 0 ? '+' : '';
  return `${sign}${(value * 100).toFixed(decimals)}%`;
}

/** Format a raw percentage number, e.g. 5.23 → "+5.23%" */
export function fmtPctRaw(value: number | null | undefined, decimals = 2): string {
  if (value == null || !isFinite(value)) return '—';
  const sign = value >= 0 ? '+' : '';
  return `${sign}${value.toFixed(decimals)}%`;
}

/**
 * Format P&L with sign and currency symbol, e.g. 50 → "+$50.00", -50 → "-$50.00".
 *
 * The sign is placed before the currency symbol, which is why the magnitude is
 * formatted separately. The negative branch previously produced an empty sign
 * while still taking Math.abs, so every loss rendered as a positive number —
 * a -$500 position read as "$500.00" in the positions table, the portfolio
 * summary and the performance page. Colour usually carried the meaning; the
 * number did not.
 */
export function fmtPnl(value: number | null | undefined, decimals = 2): string {
  if (value == null || !isFinite(value)) return '—';
  const sign = value < 0 ? '-' : '+';
  return `${sign}$${Math.abs(value).toLocaleString('en-US', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

/** Format a large number with K/M/B suffix */
export function fmtCompact(value: number | null | undefined): string {
  if (value == null || !isFinite(value)) return '—';
  if (Math.abs(value) >= 1e9) return `${(value / 1e9).toFixed(2)}B`;
  if (Math.abs(value) >= 1e6) return `${(value / 1e6).toFixed(2)}M`;
  if (Math.abs(value) >= 1e3) return `${(value / 1e3).toFixed(1)}K`;
  return value.toFixed(2);
}

/** Format spread in pips (for gold: 1 pip = $0.01) */
/**
 * Absolute bid/ask spread, in points.
 *
 * The single renderer for this quantity. It had four, and the deployed app
 * showed two of them at once:
 *
 *   LivePriceTicker      fmtSpread(tick.spread)          "30.0 pts"
 *   Dashboard risk card  `$${micro.spread.toFixed(2)}`   "$0.88"
 *   CoreChart            (spread * 100).toFixed(1)+' pts'  — this body, inlined
 *   NuclearCandleChart   fmtPrice(price.spread)          "0.30" — a spread
 *                                                        formatted as a price
 *
 * A trader looking at the terminal and the dashboard together saw "30.0 pts"
 * and "$0.88" for the same instrument and had no way to reconcile them: not
 * only different units, but different sources — the first from the WebSocket
 * quote, the second from the microstructure snapshot. The unit difference hid
 * the source difference, which is the one that mattered.
 *
 * Percentage spread (`spread_pct`) is a different quantity and keeps its own
 * formatting; this is only for the absolute figure.
 */
export function fmtSpread(spread: number | null | undefined): string {
  if (spread == null || !isFinite(spread)) return '—';
  return `${(spread * 100).toFixed(1)} pts`;
}

/** Format a ratio (Sharpe, Sortino) */
export function fmtRatio(value: number | null | undefined): string {
  if (value == null || !isFinite(value)) return '—';
  return value.toFixed(2);
}

/**
 * Margin level = equity / margin_used * 100.
 *
 * Three cases the raw number handles badly:
 *   - No margin in use. The ratio is undefined (division by zero). Backends
 *     report this as either 0.0 (api/trading.py) or the 9999.0 sentinel
 *     (api/ws_live.py, which chose it precisely because the UI read 0.0 as a
 *     margin call). Both mean "nothing at risk".
 *   - Negligible margin in use. $0.81 against $10,000 equity is a true
 *     1234568%, which is arithmetically correct and completely unreadable.
 *   - Genuinely low margin level, which is the only case worth a number.
 *
 * Anything at or above MARGIN_LEVEL_SAFE is reported as ">999%": accurate,
 * bounded, and unambiguous. Only the actionable range gets a precise figure.
 */
export const MARGIN_LEVEL_SAFE = 1000;

/** The "no margin in use" sentinel from core/account_metrics.NO_MARGIN_LEVEL. */
export const NO_MARGIN_LEVEL = 9999;

export function fmtMarginLevel(
  value: number | null | undefined,
  /** Margin actually in use, when the caller knows it. Zero means no exposure,
   *  which is a different statement from "a very high ratio". */
  marginUsed?: number | null,
): string {
  if (value == null || !isFinite(value)) return '—';
  if (value <= 0) return '—';
  // Both halves of "nothing at risk" now render the same way.
  //
  // api/trading.py reports no-margin-in-use as 0.0 and api/ws_live.py as the
  // 9999.0 sentinel; this function turned the first into "—" and the second
  // into ">999%". The dashboard showed `MARGIN >999%` directly above
  // `Used: $0`, which reads as a computed ratio rather than as no exposure —
  // and the two panels disagreed purely on which endpoint had answered.
  //
  // ">999%" is still right for genuine tiny exposure ($0.81 against $10,000 is
  // a true 1,234,568%, arithmetically correct and unreadable). The distinction
  // is whether any margin is in use at all, which is why marginUsed is read
  // when the caller has it.
  if (marginUsed != null && marginUsed <= 0) return '—';
  if (value === NO_MARGIN_LEVEL) return '—';
  if (value >= MARGIN_LEVEL_SAFE) return '>999%';
  return `${value.toFixed(0)}%`;
}

/** True when the margin level represents a healthy account (or no exposure). */
export function marginLevelIsSafe(value: number | null | undefined): boolean {
  if (value == null || !isFinite(value)) return true;
  return value <= 0 || value >= MARGIN_LEVEL_SAFE;
}

// ── Color helpers ─────────────────────────────────────────────────────────────

/** Returns Tailwind text class for a P&L value */
export function pnlColor(value: number | null | undefined): string {
  if (value == null) return 'text-slate-400';
  if (value > 0) return 'text-bull';
  if (value < 0) return 'text-bear';
  return 'text-slate-400';
}

/** Returns Tailwind text class for a directional value */
export function dirColor(dir: 'long' | 'short' | 'neutral' | string): string {
  if (dir === 'long')  return 'text-bull';
  if (dir === 'short') return 'text-bear';
  return 'text-slate-400';
}

/** Returns hex color for confidence level */
export function confColor(confidence: number): string {
  if (confidence >= 0.75) return 'var(--bull)';
  if (confidence >= 0.55) return 'var(--warn)';
  return 'var(--warn)';
}

/** Returns hex color for macro impact */
export function impactColor(impact: string): string {
  if (impact === 'high')   return 'var(--loss)';
  if (impact === 'medium') return 'var(--warn)';
  if (impact === 'low')    return 'var(--q-mine)';
  return 'var(--text-dim)';
}

/** Returns hex color for sentiment score (-1 to +1) */
export function sentimentColor(score: number): string {
  if (score > 0.2)  return 'var(--bull)';
  if (score < -0.2) return 'var(--bear)';
  return 'var(--warn)';
}

// ── Time formatting ───────────────────────────────────────────────────────────

/** Format ISO timestamp to HH:MM:SS */
export function fmtTime(iso: string | number | null | undefined): string {
  if (iso == null) return '—';
  const d = typeof iso === 'number' ? new Date(iso) : new Date(iso);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleTimeString('en-US', {
    hour:   '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  });
}

/** Format ISO timestamp to date + time */
export function fmtDateTime(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (isNaN(d.getTime())) return '—';
  return d.toLocaleString('en-US', {
    month:  'short',
    day:    'numeric',
    hour:   '2-digit',
    minute: '2-digit',
    hour12: false,
  });
}

/** Relative time, e.g. "2m ago" */
export function fmtRelative(iso: string | number | null | undefined): string {
  if (iso == null) return '—';
  const d = typeof iso === 'number' ? new Date(iso) : new Date(iso);
  // `null` was the only guard, so the empty string the API used to send for a
  // position's open time produced `new Date('')` → NaN and the UI printed
  // "opened NaNd ago". An unparseable timestamp is absent, and absent reads as
  // a dash — never as a number. (Measured 2026-10-13, WP-07.)
  if (isNaN(d.getTime())) return '—';
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60)   return `${Math.floor(diff)}s ago`;
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

// ── Base URLs ─────────────────────────────────────────────────────────────────
//
// One resolver per base URL, because there were four and they disagreed.
//
// `.env.example` ships `VITE_API_URL=` and `VITE_WS_URL=` — present but empty.
// An empty string is not nullish, so `import.meta.env.VITE_API_URL ?? '/api'`
// evaluates to `''`, not `'/api'`, and axios with `baseURL: ''` resolves every
// request against the page origin: `/positions` instead of `/api/positions`.
// Three of the four call sites used `??`; one used a truthy check. Empty must
// mean "not configured", so the check has to be truthy everywhere.
//
// The second disagreement was what the value *is*. `.env.example` documents
// `VITE_WS_URL=wss://api.YOUR_DOMAIN` — an origin with no path — and
// `getWsBase()` treats it that way, with callers appending `/ws/live`. But
// useWebSocket.ts and orchestrator-ws.ts used it as the complete socket URL, so
// setting it connected to the origin with no endpoint path at all. Both now go
// through this function.

/**
 * Returns the HTTP API base URL for the current environment.
 *
 * Priority:
 *   1. VITE_API_URL, when set to a non-empty value (separate API domain)
 *   2. `/api` — same-origin, which is how the bundled deployment serves it.
 */
export function getApiBase(): string {
  const envUrl = import.meta.env.VITE_API_URL as string | undefined;
  return envUrl || '/api';
}

/**
 * Returns the WebSocket base URL — an origin, with no trailing path.
 *
 * Priority:
 *   1. VITE_WS_URL env var, when set to a non-empty value
 *   2. Derived from window.location — wss:// on HTTPS, ws:// on HTTP.
 *      This avoids mixed-content errors on production HTTPS deployments
 *      where a hardcoded ws:// fallback would be blocked by the browser.
 *
 * Callers append the endpoint path. For an *authenticated* socket use
 * `openAuthenticatedWebSocket` from `./ws` instead of building the URL here:
 * it carries the token in the `hopefx.auth.bearer` subprotocol, which travels
 * in a header. A token in the query string reaches access logs, browser
 * history and `Referer`.
 *
 *   import { openAuthenticatedWebSocket } from './ws';
 *   const ws = openAuthenticatedWebSocket('/ws/notifications', token);
 */
export function getWsBase(): string {
  const envUrl = import.meta.env.VITE_WS_URL as string | undefined;
  if (envUrl) return envUrl.replace(/\/+$/, '');
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}`;
}

// ── API response coercion ──────────────────────────────────────────────────────

/**
 * Coerce an API response into an array, tolerating the common shapes a FastAPI
 * endpoint may return: `{ <key>: [...] }`, a bare `[...]`, or anything else
 * (error envelope, partial object) → `[]`.
 *
 * This prevents the frequent "X.map is not a function" / "X.filter is not a
 * function" render crash when a section does `setState(res.data.items ?? res.data)`
 * and the response is a non-array object. Always returns a real array.
 *
 * Usage: `setEvents(asArray(res.data, 'events'))`
 */
export function asArray<T = unknown>(data: unknown, key?: string): T[] {
  if (key && data && typeof data === 'object' && !Array.isArray(data)) {
    const v = (data as Record<string, unknown>)[key];
    if (Array.isArray(v)) return v as T[];
  }
  return Array.isArray(data) ? (data as T[]) : [];
}

// ── Misc ──────────────────────────────────────────────────────────────────────

/** Clamp a value between min and max */
export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

/** Linear interpolation */
export function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

/** Compute drawdown series from equity curve */
export function computeDrawdown(equity: number[]): number[] {
  let peak = equity[0] ?? 0;
  return equity.map((e) => {
    if (e > peak) peak = e;
    return peak > 0 ? (e - peak) / peak : 0;
  });
}

/**
 * Extract a human-readable error message from an Axios error.
 *
 * FastAPI can return `detail` as either a string or an object
 * ({msg, loc, type} on 422/503). This function handles both shapes
 * so callers never render [object Object].
 *
 * Priority: response.data.detail → response.data.message → err.message → fallback
 *
 * A request timeout / network failure has NO response at all (err.response is
 * undefined), so it falls through to err.message — which for Axios is the raw
 * string "timeout of 30000ms exceeded". That was leaking to users verbatim
 * across every call site that renders this function's result. Detected and
 * replaced with a friendly, actionable message instead.
 */
export function extractApiError(err: unknown, fallback = 'An error occurred'): string {
  if (err == null) return fallback;
  const response = (err as { response?: { status?: number; data?: { detail?: unknown; message?: unknown } } })?.response;
  const data = response?.data;
  const raw = data?.detail ?? data?.message;
  if (typeof raw === 'string' && raw.length > 0) return raw;
  if (raw && typeof raw === 'object') {
    const d = raw as { msg?: string; message?: string };
    const s = d.msg ?? d.message;
    if (typeof s === 'string' && s.length > 0) return s;
    return JSON.stringify(raw);
  }
  // For 404 with no body, return the fallback rather than the raw Axios message
  // ("Request failed with status code 404") which is not user-friendly.
  if (response?.status === 404) return fallback;
  // Timeout / network error: no HTTP response was ever received. Never show
  // the raw "timeout of Nms exceeded" string — show something the user can
  // act on (retry), which is also the accurate explanation (nothing came back
  // at all, as opposed to the server actively returning an error).
  const code = (err as { code?: unknown })?.code;
  const msg = (err as { message?: unknown })?.message;
  const isTimeoutOrNetwork =
    !response &&
    (code === 'ECONNABORTED' ||
      code === 'ERR_NETWORK' ||
      (typeof msg === 'string' && /timeout of \d+ms exceeded/i.test(msg)));
  if (isTimeoutOrNetwork) return 'Connection is slow or unavailable — please try again.';
  if (typeof msg === 'string' && msg.length > 0) return msg;
  return fallback;
}

/**
 * Whether a failed request that *commits capital* actually failed (F2-01).
 *
 * `extractApiError` answers "what went wrong". For a GET that is enough. For an
 * order it is not, because there are two failures with opposite consequences:
 *
 *   the server answered  → the order was refused. Nothing is open. Retry freely.
 *   nothing came back    → unknown. The broker may have filled it. Do NOT retry.
 *
 * The axios instance carries `timeout: 30_000` (useApi.ts:15), so the second
 * case is reachable in ordinary use: a slow broker produces an error with no
 * `response`, the catch falls through to its generic branch, and the trader is
 * told the order **failed**. The natural response to that is to place it again
 * — and now they hold double the position they intended, with one stop covering
 * half of it.
 *
 * The distinction already exists in this codebase, reasoned out in these exact
 * terms, for logging in:
 *
 *     True only for a DEFINITIVE auth rejection … as opposed to a
 *     timeout/network/5xx, which says nothing about whether the session is
 *     actually valid.                                     — useApi.ts:198
 *
 * It was written once, correctly, and the path that moves money never got it.
 *
 * Note `extractApiError`'s timeout copy — "please try again" — is right for a
 * read and wrong here, which is why this is a separate function rather than a
 * flag on that one.
 *
 * @param what what was being committed, in the user's words: 'order', 'close'.
 */
export function describeSubmitFailure(
  err: unknown,
  what = 'request',
): { message: string; outcomeKnown: boolean } {
  const e = err as { response?: unknown; request?: unknown } | null | undefined;

  // The server answered: it refused. Definitive.
  if (e?.response) {
    return { message: extractApiError(err, `The ${what} was rejected.`), outcomeKnown: true };
  }
  // A request was sent and nothing came back. This is the dangerous one.
  if (e?.request) {
    return {
      message:
        `We never heard back about your ${what}. It may have gone through — ` +
        `check your open positions before doing anything else.`,
      outcomeKnown: false,
    };
  }
  // Never became a request at all (bad config, thrown before dispatch), so
  // nothing reached the broker.
  return { message: extractApiError(err, `The ${what} could not be sent.`), outcomeKnown: true };
}

/** Describe only fills measured by the broker, never the requested quantity. */
export function describeOrderAcknowledgement(
  value: unknown,
  request: { symbol: string; side: string; quantity: number },
): {
  status: 'filled' | 'partial' | 'pending' | 'uncertain' | 'rejected';
  severity: 'success' | 'info' | 'warning';
  message: string;
  fillPrice: number | null;
  filledQuantity: number | null;
  /**
   * Whether the BOOKS recorded the fill, reported separately from the broker's
   * outcome. `undefined` means the server did not say — which is not the same as
   * "posted", and must not be read as success.
   */
  accountingState?: 'posted' | 'unconfirmed' | 'not_required' | 'unknown';
  accountingError?: string | null;
  /**
   * Whether the platform recorded the POSITION. A second, independent failure.
   * 'closed' is a broker-proven close the position manager reflected.
   */
  positionState?: 'recorded' | 'closed' | 'unresolved';
} {
  const ack = (value ?? {}) as {
    order_id?: string; status?: string; filled_quantity?: unknown; filled_price?: unknown;
    fill_price?: unknown; stop_loss_placed?: boolean | null;
    accounting_state?: unknown; accounting_error?: unknown;
    position_state?: unknown; position_error?: unknown;
  };
  const status = String(ack.status ?? '').toLowerCase();
  const label = `${request.side.toUpperCase()} ${request.symbol}`;
  if (ack.order_id && ['pending', 'open', 'accepted', 'new', 'submitted'].includes(status)
      && (ack.filled_quantity == null || ack.filled_quantity === 0)) {
    return {
      status: 'pending', severity: 'info', fillPrice: null, filledQuantity: 0,
      message: `${label} order ${status}; awaiting a confirmed fill. Check orders before submitting again.`,
    };
  }
  if (['rejected', 'error', 'cancelled'].includes(status)) {
    return { status: 'rejected', severity: 'warning', fillPrice: null, filledQuantity: null,
      message: `${label} order ${status}.` };
  }
  const quantity = ack.filled_quantity;
  const price = ack.filled_price ?? ack.fill_price;
  if (!ack.order_id || !['success', 'filled', 'partial', 'partially_filled', 'partial_fill'].includes(status)
      || typeof quantity !== 'number' || !Number.isFinite(quantity) || quantity <= 0
      || quantity > request.quantity
      || typeof price !== 'number' || !Number.isFinite(price) || price <= 0) {
    return { status: 'uncertain', severity: 'warning', fillPrice: null, filledQuantity: null,
      message: `${label} order outcome is unverified. Check your orders and positions before submitting again.` };
  }
  const partial = !['success', 'filled'].includes(status) || quantity < request.quantity;
  let message = partial
    ? `${request.side.toUpperCase()} ${quantity} of ${request.quantity} ${request.symbol} filled at ${fmtPrice(price)}; remaining quantity is not confirmed.`
    : `${request.side.toUpperCase()} ${quantity} ${request.symbol} filled at ${fmtPrice(price)}.`;
  const unprotected = ack.stop_loss_placed === false;
  if (unprotected) {
    message += ' STOP LOSS was NOT placed. This position is UNPROTECTED; close it or set a stop manually.';
  }

  // The broker executing an order and the platform accounting for it are two
  // facts. This function only ever reported the first, so a fill the ledger
  // rejected was presented as an unqualified success — the trader had no way to
  // know the books disagreed with the venue.
  const rawAccounting = String(ack.accounting_state ?? '').toLowerCase();
  const accountingState = rawAccounting === 'posted' || rawAccounting === 'unconfirmed'
    || rawAccounting === 'not_required' || rawAccounting === 'unknown'
    ? (rawAccounting as 'posted' | 'unconfirmed' | 'not_required' | 'unknown')
    : undefined;
  const rawPosition = String(ack.position_state ?? '').toLowerCase();
  const positionState = rawPosition === 'unresolved' || rawPosition === 'recorded' || rawPosition === 'closed'
    ? (rawPosition as 'recorded' | 'closed' | 'unresolved')
    : undefined;
  const bookNotWritten = accountingState === 'unconfirmed' || accountingState === 'unknown';
  if (bookNotWritten) {
    message += ' The trade was executed but has NOT been confirmed in the ledger'
      + (typeof ack.accounting_error === 'string' && ack.accounting_error ? ` (${ack.accounting_error})` : '')
      + '. Reconciliation will chase it; do not treat the books as settled.';
  }
  if (positionState === 'unresolved') {
    message += ' The position was NOT recorded by the platform: it may have no stop and may be missing'
      + ' from exposure and the positions list. Check with your broker.'
      + (typeof ack.position_error === 'string' && ack.position_error ? ` (${ack.position_error})` : '');
  }

  return { status: partial ? 'partial' : 'filled',
    severity: partial || unprotected || bookNotWritten || positionState === 'unresolved' ? 'warning' : 'success',
    fillPrice: price, filledQuantity: quantity, message,
    accountingState, accountingError: typeof ack.accounting_error === 'string' ? ack.accounting_error : null,
    positionState };
}

/**
 * One-line summary of what closing *all* positions actually does (S10-03).
 *
 * There were two close-all confirmations with different wording and different
 * information: `Trade.tsx` said "this will market-close every open position
 * immediately" — a category, not a quantity — and `PositionsTable` gave a count
 * and nothing else. Neither told the trader the number that matters: the P&L
 * they are about to realise. Closing three winners and closing three losers
 * read identically.
 *
 * Both call sites now use this, so the two cannot drift apart again — the
 * duplication failure mode from S13-01.
 */
export function describeCloseAll(
  positions: ReadonlyArray<{ symbol?: string | null; unrealized_pnl?: number | null }>,
): string {
  const list = positions ?? [];
  if (list.length === 0) return 'There are no open positions to close.';

  // Sum only the P&L we actually have. A missing value must not become 0 and
  // silently understate the total, and must never surface as NaN.
  const known = list.map((p) => p.unrealized_pnl).filter((v): v is number => typeof v === 'number' && isFinite(v));
  const net = known.reduce((a, b) => a + b, 0);
  const partial = known.length !== list.length;

  const symbols = list.map((p) => p.symbol).filter((s): s is string => !!s);
  const unique = Array.from(new Set(symbols));
  const named = unique.length > 0 && unique.length <= 4 ? ` (${unique.join(', ')})` : '';

  const outcome =
    known.length === 0
      ? 'P&L unavailable'
      : `realising a ${net < 0 ? 'loss' : 'profit'} of ${fmtPnl(net)}`;

  const caveat = partial ? ' P&L is missing for some positions, so the total may be understated.' : '';

  return (
    `Market-close ${list.length} open position${list.length === 1 ? '' : 's'}${named}, ` +
    `${outcome}. This cannot be undone.${caveat}`
  );
}

/** Default staleness threshold for on-screen data-age indicators (S10-05). */
export const DATA_STALE_AFTER_MS = 30_000;

/**
 * Human age of a piece of data, in the words a trader reads at a glance.
 *
 * There was no latency or data-age indicator anywhere in the app (S10-05), so a
 * frozen price and a live one were visually identical.
 *
 * A negative age (client/server clock skew) reads as "just now" rather than
 * "-5s ago" — the alternative invites the reader to distrust the whole widget.
 */
export function formatAge(ageMs: number | null | undefined): string {
  if (ageMs == null || !isFinite(ageMs)) return 'unknown';
  const ms = Math.max(0, ageMs);
  if (ms < 1_000) return 'just now';
  const s = Math.floor(ms / 1_000);
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  return `${Math.floor(m / 60)}h ago`;
}

/**
 * Whether a quality/confidence reading still describes reality (S9-02).
 *
 * `LivePriceTicker` renders the orchestrator's quality score as a percentage.
 * That score is assigned when a tick is ingested and never re-evaluated as the
 * tick ages, so a tick graded GOOD at 14:00 still reported 94% at 15:00 — the
 * one visible freshness cue reinforcing the stalled-feed illusion instead of
 * correcting it.
 *
 * A missing timestamp returns false: never assume fresh.
 */
export function qualityIsMeaningful(
  lastDataAt: number | null | undefined,
  staleAfterMs: number = DATA_STALE_AFTER_MS,
): boolean {
  if (lastDataAt == null || !isFinite(lastDataAt)) return false;
  return Date.now() - lastDataAt < staleAfterMs;
}

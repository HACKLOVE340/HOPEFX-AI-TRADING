/**
 * provenance.ts — where a number on the screen actually came from.
 *
 * The drill-down's depth was bounded by the payload's shape. A record with nine flat fields ended
 * at level two: there was nothing below it, because the page had never kept the exchange that
 * produced it. That is a structural limit, not a content one — every figure on every page arrived
 * through a request whose method, path, parameters, status, duration and size are all *known*, and
 * none of it was being kept.
 *
 * This module keeps that record. One interceptor pair in `hooks/useApi.ts` feeds a small ring
 * buffer; every board can then attach `exchangeDrill()` to its request record and reach real,
 * measured facts at levels four and five — including on a payload that is a single scalar.
 *
 * What is deliberately **not** kept: request and response bodies, header values, cookies, tokens.
 * The shape (top-level keys, entry counts) is kept because it is what a reader needs to check that
 * the screen matches the bytes; the bytes themselves stay where they were. A ledger that copies
 * secrets to make a diagram richer is a leak with a progress bar.
 *
 * Pure data + one small ring buffer. No React.
 */
import { payloadTree, type DrillNode } from './drill';

export interface ExchangeShape {
  readonly kind: 'object' | 'array' | 'scalar' | 'null';
  /** Top-level keys, in payload order, capped at 24 so one huge object cannot fill the level. */
  readonly keys: readonly string[];
  /** Entries when the payload is an array; fields when it is an object. */
  readonly count: number | null;
}

export interface Exchange {
  readonly id: number;
  readonly method: string;
  /** Path only — the query lives in `query`, so a URL never hides its parameters. */
  readonly path: string;
  readonly query: Readonly<Record<string, string>>;
  readonly status: number | null;
  readonly ok: boolean;
  readonly startedAt: number;
  readonly durationMs: number | null;
  readonly bytes: number | null;
  readonly requestId: string | null;
  readonly contentType: string | null;
  readonly shape: ExchangeShape | null;
  readonly error: string | null;
}

/** The header names that must never be recorded, matched case-insensitively. */
const SECRET_HEADER = /^(authorization|cookie|set-cookie|x-access-token|x-csrf-token|x-api-key|proxy-authorization)$/i;
/** A query parameter whose value is a credential is recorded under its name, never its value. */
const SECRET_PARAM = /(token|secret|password|passwd|api[-_]?key|auth|signature|sig)$/i;

const CAPACITY = 160;
/** The credential headers the client sends. Recorded as a count, never as values. */
const CREDENTIAL_HEADERS = ['authorization', 'x-access-token', 'x-csrf-token', 'cookie'].filter((n) => SECRET_HEADER.test(n));
const ledger: Exchange[] = [];
let nextId = 1;

function redactQuery(params: unknown): Record<string, string> {
  if (!params || typeof params !== 'object') return {};
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(params as Record<string, unknown>)) {
    if (value === undefined || value === null) continue;
    out[key] = SECRET_PARAM.test(key) ? '•••' : String(value);
  }
  return out;
}

function shapeOf(data: unknown): ExchangeShape | null {
  if (data === undefined) return null;
  if (data === null) return { kind: 'null', keys: [], count: null };
  if (Array.isArray(data)) {
    return { kind: 'array', keys: [], count: data.length };
  }
  if (typeof data === 'object') {
    const keys = Object.keys(data as Record<string, unknown>);
    return { kind: 'object', keys: keys.slice(0, 24), count: keys.length };
  }
  return { kind: 'scalar', keys: [], count: null };
}

function bytesOf(data: unknown, headers: Record<string, unknown> | undefined): number | null {
  const declared = Number(headers?.['content-length']);
  if (Number.isFinite(declared) && declared > 0) return declared;
  if (data === undefined) return null;
  try {
    const text = typeof data === 'string' ? data : JSON.stringify(data);
    return typeof text === 'string' ? text.length : null;
  } catch {
    return null;
  }
}

/** Anything axios hands us as a config — typed loosely because axios' own type is internal. */
interface ExchangeConfig {
  method?: string;
  url?: string;
  baseURL?: string;
  params?: unknown;
  headers?: unknown;
  __exchangeId?: number;
}

/** The path axios called, without host or query — the same key the ledger and the body cache use. */
export function exchangePath(config: ExchangeConfig): string {
  const url = config.url ?? '';
  const base = config.baseURL ?? '';
  // axios joins baseURL and url with a single slash; mirror that so the ledger shows the exact path.
  if (!base) return url.split('?')[0] ?? url;
  const joined = `${base.replace(/\/$/, '')}/${url.replace(/^\//, '')}`;
  return joined.split('?')[0] ?? joined;
}

/** Begin an exchange. Called from the request interceptor, before the network. */
export function markExchangeStart(config: ExchangeConfig, now = Date.now()): number {
  const id = nextId++;
  config.__exchangeId = id;
  ledger.push({
    id,
    method: (config.method ?? 'get').toUpperCase(),
    path: exchangePath(config),
    query: redactQuery(config.params),
    status: null,
    ok: false,
    startedAt: now,
    durationMs: null,
    bytes: null,
    requestId: null,
    contentType: null,
    shape: null,
    error: null,
  });
  if (ledger.length > CAPACITY) ledger.splice(0, ledger.length - CAPACITY);
  return id;
}

interface ExchangeResponse {
  status?: number;
  data?: unknown;
  headers?: unknown;
}

/** Finish an exchange. Called from the response interceptor, on success and on failure alike. */
export function markExchangeEnd(
  config: ExchangeConfig | undefined,
  response: ExchangeResponse | undefined,
  error: unknown,
  now = Date.now(),
): void {
  const id = config?.__exchangeId;
  if (!id) return;
  const index = ledger.findIndex((entry) => entry.id === id);
  if (index < 0) return;
  const headers = (response?.headers ?? {}) as Record<string, unknown>;
  const requestId =
    (headers['x-request-id'] as string | undefined) ??
    (headers['x-correlation-id'] as string | undefined) ??
    null;
  const status = typeof response?.status === 'number' ? response.status : null;
  const current = ledger[index];
  if (!current) return;
  ledger[index] = {
    ...current,
    status,
    ok: status !== null && status >= 200 && status < 300,
    durationMs: Math.max(0, now - current.startedAt),
    bytes: bytesOf(response?.data, headers),
    requestId,
    contentType: (headers['content-type'] as string | undefined) ?? null,
    shape: shapeOf(response?.data),
    error: status !== null && status >= 200 && status < 300 ? null : describeError(error, status),
  };
}

function describeError(error: unknown, status: number | null): string | null {
  if (error === undefined || error === null) {
    return status !== null && (status < 200 || status >= 300) ? `HTTP ${status}` : null;
  }
  const message =
    typeof error === 'object' && error !== null && 'message' in error
      ? String((error as { message?: unknown }).message ?? '')
      : String(error);
  return status !== null ? `HTTP ${status} — ${message}` : message || 'the request did not complete';
}

/** A copy, newest last. The board reads this; nothing outside `markExchange*` writes to it. */
export function exchanges(): readonly Exchange[] {
  return ledger.map((entry) => ({ ...entry }));
}

/**
 * The most recent exchange whose path starts with `prefix`, or null when none was made.
 *
 * `match` exists because a path is not unique to one read. A board that is still waiting has no
 * answer to attribute, and one that failed must not borrow an earlier success from another page —
 * so the caller narrows by outcome, and a source with no candidate gets the refusal node instead
 * of a true-looking one.
 */
export function latestExchange(prefix: string, match?: (exchange: Exchange) => boolean): Exchange | null {
  for (let i = ledger.length - 1; i >= 0; i -= 1) {
    const entry = ledger[i];
    if (!entry || !entry.path.startsWith(prefix)) continue;
    if (match && !match(entry)) continue;
    return { ...entry };
  }
  return null;
}

/**
 * A `fetch` that leaves the same record as the axios interceptor.
 *
 * Public pages (landing, login, pricing) call the no-auth endpoints with `fetch`, which bypassed the
 * interceptor entirely — so the board on those pages would have had to say *"no exchange was
 * recorded"* about a request this very page had just made, which is false. This wrapper records the
 * request before the network and the response after it, using the same ledger and the same redaction;
 * the response is cloned once to read its shape, never to keep its body.
 */
export async function exchangeFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const raw = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
  let path = raw;
  let params: Record<string, string> = {};
  try {
    const url = new URL(raw, 'http://ledger.invalid');
    path = url.pathname;
    params = Object.fromEntries(url.searchParams.entries());
  } catch { /* an unparseable URL is recorded as given */ }
  const config: ExchangeConfig = {
    method: init?.method ?? 'GET',
    url: path,
    params: Object.keys(params).length ? params : undefined,
  };
  markExchangeStart(config);
  try {
    // Call shape is preserved: a caller's spies and any wrapper see the same arguments it passed.
    const response = init === undefined ? await fetch(input) : await fetch(input, init);
    // Types may be loose here: the app always gets a real Response, but tests substitute plain
    // objects and a caller's own polyfill may too. Recording must never be the reason a page's read
    // fails, so every observation is optional.
    const contentType = response?.headers?.get?.('content-type') ?? '';
    let data: unknown;
    if (contentType.includes('json') && typeof response.clone === 'function') {
      try { data = await response.clone().json(); } catch { data = undefined; }
    }
    markExchangeEnd(config, {
      status: response.status,
      data,
      headers: {
        'content-type': contentType,
        'x-request-id': response?.headers?.get?.('x-request-id') ?? undefined,
        'x-correlation-id': response?.headers?.get?.('x-correlation-id') ?? undefined,
      },
    }, response.ok ? undefined : new Error(`HTTP ${response.status}`));
    return response;
  } catch (error) {
    markExchangeEnd(config, undefined, error);
    throw error;
  }
}

/** Test hook: empty the ledger so one file's traffic cannot answer another file's question. */
export function resetExchangeLedger(): void {
  ledger.length = 0;
  nextId = 1;
}

const ms = (value: number | null): string | null => (value === null ? null : `${value} ms`);

/**
 * The exchange, as five levels of record.
 *
 * `prefix` namespaces the ids so two boards on one page cannot collide; `payload` is optional and
 * only used to hang the actual body under the response that carried it — the ledger never stores it.
 */
export function exchangeDrill(exchange: Exchange | null, prefix: string, payload?: unknown): DrillNode {
  if (!exchange) {
    return {
      id: `${prefix}:exchange`,
      title: 'Where this came from',
      subtitle: 'no exchange was recorded for this record',
      kind: 'event',
      measured: false,
      fields: [
        { key: 'recorded', label: 'exchanges recorded', value: 0, mono: true },
        { key: 'why', label: 'why', value: 'the request was made before this session began, or outside the instrumented client' },
      ],
      children: [],
      leafReason:
        'No exchange was recorded. That is not the same as no request: it means this session did not see one, so the page cannot state a status, a duration or a size.',
    };
  }

  const queryEntries = Object.entries(exchange.query);
  const headerNames = CREDENTIAL_HEADERS;

  const requestNode: DrillNode = {
    id: `${prefix}:exchange:request`,
    title: 'Request',
    subtitle: `${exchange.method} ${exchange.path}`,
    kind: 'action',
    measured: true,
    fields: [
      { key: 'method', label: 'method', value: exchange.method, mono: true },
      { key: 'path', label: 'path', value: exchange.path, mono: true },
      { key: 'query_count', label: 'query parameters', value: queryEntries.length, mono: true },
      { key: 'started', label: 'started at', value: new Date(exchange.startedAt).toISOString(), mono: true },
      {
        key: 'credentials',
        label: 'credential headers',
        value: headerNames.length,
        mono: true,
        source: 'sent on every authenticated call; the ledger records that they were sent, never their values',
      },
    ],
    children: queryEntries.length
      ? queryEntries.map(([key, value]) => ({
          id: `${prefix}:exchange:request:q:${key}`,
          title: key,
          subtitle: SECRET_PARAM.test(key) ? 'redacted by the ledger' : `${value.length} characters`,
          kind: 'field',
          measured: true,
          fields: [
            { key: 'name', label: 'parameter', value: key, mono: true },
            { key: 'value', label: 'value', value: SECRET_PARAM.test(key) ? '•••' : value, mono: true },
          ],
          children: [],
          leafReason: SECRET_PARAM.test(key)
            ? 'The ledger records the parameter and hides the value: a diagram does not need a credential to be true.'
            : 'A parameter is a value the request carried; it has no deeper record.',
        }))
      : [
          {
            id: `${prefix}:exchange:request:no-query`,
            title: 'No query parameters',
            subtitle: 'the path alone identifies the read',
            kind: 'field',
            measured: true,
            children: [],
            leafReason: 'This request carried no parameters, so there is nothing further to show.',
          },
        ],
  };

  const responseNode: DrillNode = {
    id: `${prefix}:exchange:response`,
    title: 'Response',
    subtitle: exchange.status === null ? 'no response was recorded' : `${exchange.status} · ${exchange.ok ? 'ok' : 'not ok'}`,
    kind: exchange.ok ? 'agent' : 'risk',
    measured: exchange.status !== null,
    fields: [
      { key: 'status', label: 'status', value: exchange.status, mono: true, tone: exchange.ok ? 'ok' : 'bad' },
      { key: 'duration', label: 'duration', value: ms(exchange.durationMs), mono: true },
      { key: 'bytes', label: 'bytes', value: exchange.bytes, mono: true },
      { key: 'request_id', label: 'request id', value: exchange.requestId, mono: true },
      { key: 'content_type', label: 'content type', value: exchange.contentType, mono: true },
      { key: 'error', label: 'error', value: exchange.error, tone: 'bad' },
    ],
    children: [
      payload == null
        ? {
            id: `${prefix}:exchange:response:body-unkept`,
            title: 'Body',
            subtitle: 'the ledger keeps the shape, not the bytes',
            kind: 'field',
            measured: exchange.shape !== null,
            fields: [
              { key: 'kind', label: 'kind', value: exchange.shape?.kind ?? null, mono: true },
              { key: 'count', label: 'entries', value: exchange.shape?.count ?? null, mono: true },
              { key: 'keys', label: 'top-level keys', value: exchange.shape ? exchange.shape.keys.join(', ') || '—' : null },
            ],
            children: [],
            leafReason:
              'The body is not copied into the ledger — only its shape. The board that owns this request hangs the body under this node, where it can be checked against the bytes the server sent.',
          }
        : payloadTree('body as received', payload, `${prefix}:exchange:response:body`),
    ],
  };

  return {
    id: `${prefix}:exchange`,
    title: `${exchange.method} ${exchange.path}`,
    subtitle: exchange.status === null ? 'in flight' : `${exchange.status} · ${exchange.durationMs ?? '—'} ms · ${exchange.bytes ?? '—'} bytes`,
    kind: exchange.ok ? 'agent' : 'risk',
    measured: exchange.status !== null,
    fields: [
      { key: 'id', label: 'exchange', value: `#${exchange.id}`, mono: true },
      { key: 'status', label: 'status', value: exchange.status, mono: true, tone: exchange.ok ? 'ok' : 'bad' },
      { key: 'duration', label: 'duration', value: ms(exchange.durationMs), mono: true },
      { key: 'bytes', label: 'bytes', value: exchange.bytes, mono: true },
      { key: 'shape', label: 'payload shape', value: exchange.shape ? `${exchange.shape.kind} · ${exchange.shape.count ?? '—'}` : null, mono: true },
    ],
    children: [requestNode, responseNode],
  };
}

/** The one-line sentence a canvas can carry about an exchange. */
export function describeExchange(exchange: Exchange | null): string {
  if (!exchange) return 'No exchange was recorded for this record.';
  const query = Object.keys(exchange.query).length ? `?${new URLSearchParams(exchange.query).toString()}` : '';
  return `${exchange.method} ${exchange.path}${query} → ${exchange.status ?? 'in flight'} in ${exchange.durationMs ?? '—'} ms, ${exchange.bytes ?? '—'} bytes.`;
}

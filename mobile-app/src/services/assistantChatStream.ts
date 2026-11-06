// HOPEFX-AI-TRADING — AGPL-3.0

export interface AssistantChatRequest {
  message: string;
  session_id: string;
}

export interface AssistantChatDeltaEvent {
  type: 'delta';
  text: string;
}

export interface AssistantChatDoneEvent {
  type: 'done';
  response: string;
  session_id?: string | null;
  provider?: string | null;
  model?: string | null;
  mode?: string;
  grounded?: boolean;
  notice?: string | null;
  images_seen?: boolean | null;
  tools?: unknown[];
  experience_event_id?: string | null;
}

export interface AssistantChatServerErrorEvent {
  type: 'error';
  message: string;
  partial?: boolean;
}

export type AssistantChatStreamEvent =
  | AssistantChatDeltaEvent
  | AssistantChatDoneEvent
  | AssistantChatServerErrorEvent;

export interface AssistantChatStreamHandle {
  promise: Promise<AssistantChatDoneEvent>;
  cancel: () => void;
}

export interface StreamingXhr {
  status: number;
  responseText: string;
  timeout: number;
  onprogress: (() => void) | null;
  onload: (() => void | Promise<void>) | null;
  onerror: (() => void) | null;
  ontimeout: (() => void) | null;
  onabort: (() => void) | null;
  open: (method: string, url: string) => void;
  setRequestHeader: (name: string, value: string) => void;
  send: (body: string) => void;
  abort: () => void;
}

export interface AssistantChatStreamDependencies {
  url: string;
  getAccessToken: () => string | null;
  refreshAuth: () => Promise<unknown>;
  xhrFactory?: () => StreamingXhr;
  timeoutMs?: number;
}

export class AssistantChatStreamError extends Error {
  readonly status: number | null;
  readonly partialText: string;
  readonly cancelled: boolean;
  readonly unauthorized: boolean;

  constructor(
    message: string,
    options: {
      status?: number | null;
      partialText?: string;
      cancelled?: boolean;
      unauthorized?: boolean;
    } = {}
  ) {
    super(message);
    this.name = 'AssistantChatStreamError';
    this.status = options.status ?? null;
    this.partialText = options.partialText ?? '';
    this.cancelled = options.cancelled ?? false;
    this.unauthorized = options.unauthorized ?? false;
  }
}

const MAX_PROMPT_CHARS = 4096;
const MAX_SESSION_ID_CHARS = 128;
const MAX_NDJSON_LINE_CHARS = 128_000;
const MAX_TOTAL_STREAM_CHARS = 512_000;
const MAX_ASSISTANT_TEXT_CHARS = 64_000;
const MAX_TOOL_RESULTS = 32;
const DEFAULT_TIMEOUT_MS = 130_000;

function makeXhr(): StreamingXhr {
  return new XMLHttpRequest() as unknown as StreamingXhr;
}

function statusFromError(error: unknown): number | null {
  if (!error || typeof error !== 'object') return null;
  const response = (error as { response?: { status?: unknown } }).response;
  return typeof response?.status === 'number' ? response.status : null;
}

function httpErrorMessage(status: number): string {
  if (status === 401) return 'Your session expired. Sign in again to continue.';
  if (status === 403) return 'This request is not available for the current account.';
  if (status === 429) return 'Assistant usage is temporarily limited. Try again later.';
  if (status === 413) return 'This assistant request is too large. Shorten it and try again.';
  if (status >= 500) return 'The assistant service is temporarily unavailable. Try again later.';
  if (status >= 400) return 'The assistant could not accept this request. Check it and try again.';
  return `Assistant request failed (HTTP ${status}).`;
}

function optionalString(value: unknown, maxLength: number): string | undefined {
  return typeof value === 'string' ? value.slice(0, maxLength) : undefined;
}

function parseDoneEvent(event: Record<string, unknown>): AssistantChatDoneEvent {
  const response = event.response as string;
  if (response.length > MAX_ASSISTANT_TEXT_CHARS) {
    throw new Error('Assistant response exceeded the mobile safety limit.');
  }
  const sessionId = optionalString(event.session_id, MAX_SESSION_ID_CHARS);
  const provider = optionalString(event.provider, 80);
  const model = optionalString(event.model, 120);
  const notice = event.notice === null ? null : optionalString(event.notice, 512);
  const experienceEventId = optionalString(event.experience_event_id, 128);
  const mode = event.mode === 'model' || event.mode === 'offline' ? event.mode : undefined;
  const imagesSeen = typeof event.images_seen === 'boolean' || event.images_seen === null
    ? event.images_seen
    : undefined;
  return {
    type: 'done',
    response,
    ...(sessionId === undefined ? {} : { session_id: sessionId }),
    ...(provider === undefined ? {} : { provider }),
    ...(model === undefined ? {} : { model }),
    ...(mode === undefined ? {} : { mode }),
    ...(typeof event.grounded === 'boolean' ? { grounded: event.grounded } : {}),
    ...(notice === undefined ? {} : { notice }),
    ...(imagesSeen === undefined ? {} : { images_seen: imagesSeen }),
    ...(Array.isArray(event.tools) ? { tools: event.tools.slice(0, MAX_TOOL_RESULTS) } : {}),
    ...(experienceEventId === undefined ? {} : { experience_event_id: experienceEventId }),
  };
}

function parseEvent(line: string): AssistantChatStreamEvent {
  let value: unknown;
  try {
    value = JSON.parse(line);
  } catch {
    throw new Error('Invalid assistant stream: malformed NDJSON.');
  }
  if (!value || typeof value !== 'object') {
    throw new Error('Invalid assistant stream: event must be an object.');
  }
  const event = value as Record<string, unknown>;
  if (event.type === 'delta' && typeof event.text === 'string') {
    return { type: 'delta', text: event.text };
  }
  if (event.type === 'done' && typeof event.response === 'string') {
    return parseDoneEvent(event);
  }
  if (event.type === 'error' && typeof event.message === 'string') {
    return {
      type: 'error',
      message: 'The assistant stream ended before a complete answer.',
      partial: event.partial === true,
    };
  }
  throw new Error('Invalid assistant stream: unsupported event shape.');
}

export function createAssistantChatStreamClient(
  dependencies: AssistantChatStreamDependencies
): (request: AssistantChatRequest, onEvent: (event: AssistantChatStreamEvent) => void) => AssistantChatStreamHandle {
  return function streamAssistantChat(request, onEvent): AssistantChatStreamHandle {
    const message = request.message.trim();
    if (!message) throw new Error('Enter a message before sending.');
    if (message.length > MAX_PROMPT_CHARS) throw new Error('Messages must be 4,096 characters or fewer.');
    if (!request.session_id.trim() || request.session_id.length > MAX_SESSION_ID_CHARS) {
      throw new Error('A valid assistant session is required.');
    }

    let activeXhr: StreamingXhr | null = null;
    let settled = false;
    let cancelled = false;
    let authRetried = false;
    let offset = 0;
    let pending = '';
    let partialText = '';
    let doneEvent: AssistantChatDoneEvent | null = null;
    let serverError: AssistantChatServerErrorEvent | null = null;
    let resolvePromise!: (event: AssistantChatDoneEvent) => void;
    let rejectPromise!: (error: AssistantChatStreamError) => void;

    const promise = new Promise<AssistantChatDoneEvent>((resolve, reject) => {
      resolvePromise = resolve;
      rejectPromise = reject;
    });

    const reject = (error: AssistantChatStreamError) => {
      if (settled) return;
      settled = true;
      rejectPromise(error);
    };

    const fail = (error: unknown, status: number | null = null) => {
      const messageText = error instanceof Error ? error.message : 'Assistant stream failed.';
      reject(new AssistantChatStreamError(messageText, {
        status,
        partialText,
        cancelled,
        unauthorized: status === 401,
      }));
      if (!cancelled) activeXhr?.abort();
    };

    const consumeLine = (line: string) => {
      const trimmed = line.trim();
      if (!trimmed) return;
      if (serverError) throw new Error('Invalid assistant stream: data arrived after an error event.');
      if (doneEvent) throw new Error('Invalid assistant stream: data arrived after completion.');
      const event = parseEvent(trimmed);
      if (event.type === 'delta') {
        if (partialText.length + event.text.length > MAX_ASSISTANT_TEXT_CHARS) {
          throw new Error('Assistant response exceeded the mobile safety limit.');
        }
        partialText += event.text;
      }
      if (event.type === 'done') doneEvent = event;
      if (event.type === 'error') serverError = event;
      onEvent(event);
    };

    const consumeAvailable = (xhr: StreamingXhr) => {
      const responseText = xhr.responseText ?? '';
      if (responseText.length > MAX_TOTAL_STREAM_CHARS) {
        throw new Error('Assistant response exceeded the mobile safety limit.');
      }
      if (responseText.length < offset) {
        throw new Error('Invalid assistant stream: response cursor moved backwards.');
      }
      const chunk = responseText.slice(offset);
      offset = responseText.length;
      let cursor = 0;
      while (cursor < chunk.length) {
        const newline = chunk.indexOf('\n', cursor);
        if (newline === -1) {
          pending += chunk.slice(cursor);
          if (pending.length > MAX_NDJSON_LINE_CHARS) {
            throw new Error('Invalid assistant stream: event is too large.');
          }
          return;
        }
        pending += chunk.slice(cursor, newline);
        if (pending.length > MAX_NDJSON_LINE_CHARS) {
          throw new Error('Invalid assistant stream: event is too large.');
        }
        consumeLine(pending);
        pending = '';
        cursor = newline + 1;
      }
    };

    const startAttempt = () => {
      if (settled || cancelled) return;
      const xhr = (dependencies.xhrFactory ?? makeXhr)();
      activeXhr = xhr;
      offset = 0;
      pending = '';
      doneEvent = null;
      serverError = null;
      try {
        xhr.open('POST', dependencies.url);
        xhr.timeout = dependencies.timeoutMs ?? DEFAULT_TIMEOUT_MS;
        xhr.setRequestHeader('Content-Type', 'application/json');
        xhr.setRequestHeader('Accept', 'application/x-ndjson');
        const token = dependencies.getAccessToken();
        if (token) xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        xhr.onprogress = () => {
          if (settled || xhr.status < 200 || xhr.status >= 300) return;
          try {
            consumeAvailable(xhr);
          } catch (error) {
            fail(error, xhr.status);
          }
        };
        xhr.onload = async () => {
          if (settled) return;
          const status = xhr.status;
          if (status === 401 && !authRetried && partialText.length === 0) {
            authRetried = true;
            try {
              await dependencies.refreshAuth();
            } catch (error) {
              const refreshStatus = statusFromError(error);
              const unauthorized = refreshStatus === 401 || refreshStatus === 403;
              reject(new AssistantChatStreamError(
                unauthorized
                  ? 'Your session expired. Sign in again to continue.'
                  : 'Could not refresh your session. Check your connection and try again.',
                { status: unauthorized ? 401 : refreshStatus, partialText, unauthorized }
              ));
              return;
            }
            if (!settled && !cancelled) startAttempt();
            return;
          }
          if (status < 200 || status >= 300) {
            const messageText = httpErrorMessage(status);
            reject(new AssistantChatStreamError(messageText, {
              status,
              partialText,
              unauthorized: status === 401,
            }));
            return;
          }
          try {
            consumeAvailable(xhr);
            if (pending.trim()) {
              consumeLine(pending);
              pending = '';
            }
            if (serverError) {
              reject(new AssistantChatStreamError(serverError.message, {
                status,
                partialText,
              }));
              return;
            }
            if (!doneEvent) {
              reject(new AssistantChatStreamError('Assistant stream ended before completion.', {
                status,
                partialText,
              }));
              return;
            }
            resolvePromise(doneEvent);
            settled = true;
          } catch (error) {
            fail(error, status);
          }
        };
        xhr.onerror = () => fail(new Error('Network connection failed. Check your connection and retry.'));
        xhr.ontimeout = () => fail(new Error('Assistant response timed out. You can retry explicitly.'));
        xhr.onabort = () => {
          if (cancelled) {
            reject(new AssistantChatStreamError('Response stopped. This partial text is not a complete answer.', {
              status: xhr.status || null,
              partialText,
              cancelled: true,
            }));
          } else if (!settled) {
            fail(new Error('Assistant request was cancelled.'));
          }
        };
        xhr.send(JSON.stringify({ message, session_id: request.session_id }));
      } catch (error) {
        fail(error);
      }
    };

    startAttempt();

    return {
      promise,
      cancel: () => {
        if (settled || cancelled) return;
        cancelled = true;
        if (activeXhr) {
          activeXhr.abort();
          if (!settled) {
            reject(new AssistantChatStreamError('Response stopped. This partial text is not a complete answer.', {
              status: activeXhr.status || null,
              partialText,
              cancelled: true,
            }));
          }
        } else {
          reject(new AssistantChatStreamError('Response stopped.', { partialText, cancelled: true }));
        }
      },
    };
  };
}

import {
  createAssistantChatStreamClient,
  type AssistantChatStreamEvent,
  type StreamingXhr,
} from './assistantChatStream';

class FakeXhr implements StreamingXhr {
  status = 0;
  responseText = '';
  timeout = 0;
  method = '';
  url = '';
  body = '';
  aborted = false;
  headers: Record<string, string> = {};
  onprogress: (() => void) | null = null;
  onload: (() => void | Promise<void>) | null = null;
  onerror: (() => void) | null = null;
  ontimeout: (() => void) | null = null;
  onabort: (() => void) | null = null;

  open(method: string, url: string) { this.method = method; this.url = url; }
  setRequestHeader(name: string, value: string) { this.headers[name] = value; }
  send(body: string) { this.body = body; }
  abort() { this.aborted = true; this.onabort?.(); }
  emit(chunk: string, status = 200) {
    this.status = status;
    this.responseText += chunk;
    this.onprogress?.();
  }
  async finish(status = 200, body = '') {
    this.status = status;
    this.responseText += body;
    await this.onload?.();
  }
}

function setup(options?: { refreshAuth?: () => Promise<void> }) {
  let token: string | null = 'access-one';
  const xhrs: FakeXhr[] = [];
  const client = createAssistantChatStreamClient({
    url: 'https://api.example.test/api/chat/stream',
    getAccessToken: () => token,
    refreshAuth: options?.refreshAuth ?? (async () => { token = 'access-two'; }),
    xhrFactory: () => {
      const xhr = new FakeXhr();
      xhrs.push(xhr);
      return xhr;
    },
  });
  return { client, xhrs, setToken: (value: string | null) => { token = value; } };
}

const request = { message: 'Summarize my risk.', session_id: 'mobile-session-1' };

const doneEvent: AssistantChatStreamEvent = {
  type: 'done',
  response: 'The account is within its limit.',
  session_id: 'operator:mobile-session-1',
  provider: 'gateway',
  model: 'model-a',
  mode: 'model',
  grounded: true,
  notice: null,
  tools: [{ tool: 'risk_status', ok: true, data: { risk_utilization: 0.2 } }],
};

describe('assistant NDJSON stream transport', () => {
  it('sends the authenticated request and emits split NDJSON deltas before done', async () => {
    const { client, xhrs } = setup();
    const onEvent = jest.fn();
    const handle = client(request, onEvent);
    const xhr = xhrs[0];

    expect(xhr.method).toBe('POST');
    expect(xhr.url).toBe('https://api.example.test/api/chat/stream');
    expect(xhr.headers.Authorization).toBe('Bearer access-one');
    expect(xhr.headers['Content-Type']).toBe('application/json');
    expect(JSON.parse(xhr.body)).toEqual(request);

    xhr.emit('{"type":"delta","text":"The account "}\n');
    expect(onEvent).toHaveBeenCalledWith({ type: 'delta', text: 'The account ' });
    xhr.emit('{"type":"delta","text":"is within its limit."}\n{"type":"done","response":"The account is within its limit.","session_id":"operator:mobile-session-1","provider":"gateway","model":"model-a","mode":"model","grounded":true,"notice":null,"tools":[]}\n');
    await xhr.finish();

    await expect(handle.promise).resolves.toMatchObject({
      type: 'done', response: 'The account is within its limit.', mode: 'model', grounded: true,
    });
    expect(onEvent).toHaveBeenCalledTimes(3);
  });

  it('does not emit an incomplete JSON line until its newline arrives', async () => {
    const { client, xhrs } = setup();
    const onEvent = jest.fn();
    const handle = client(request, onEvent);
    xhrs[0].emit('{"type":"delta","text":"split');
    expect(onEvent).not.toHaveBeenCalled();
    xhrs[0].emit(' line"}\n');
    expect(onEvent).toHaveBeenCalledWith({ type: 'delta', text: 'split line' });
    xhrs[0].emit(`${JSON.stringify(doneEvent)}\n`);
    await xhrs[0].finish();
    await expect(handle.promise).resolves.toMatchObject({ type: 'done' });
  });

  it('preserves partial text when the user cancels and never retries automatically', async () => {
    const { client, xhrs } = setup();
    const refreshAuth = jest.fn(async () => undefined);
    const onEvent = jest.fn();
    const handle = client(request, onEvent);
    xhrs[0].emit('{"type":"delta","text":"Partial answer"}\n');

    handle.cancel();

    await expect(handle.promise).rejects.toMatchObject({
      cancelled: true,
      partialText: 'Partial answer',
    });
    expect(xhrs[0].aborted).toBe(true);
    expect(refreshAuth).not.toHaveBeenCalled();
    expect(xhrs).toHaveLength(1);
  });

  it('refreshes auth once and retries the stream with the refreshed bearer', async () => {
    const { client, xhrs, setToken } = setup({
      refreshAuth: jest.fn(async () => { setToken('access-refreshed'); }),
    });
    const handle = client(request, jest.fn());
    await xhrs[0].finish(401, '{"detail":"expired"}');

    expect(xhrs).toHaveLength(2);
    expect(xhrs[1].headers.Authorization).toBe('Bearer access-refreshed');
    xhrs[1].emit(`${JSON.stringify(doneEvent)}\n`);
    await xhrs[1].finish();
    await expect(handle.promise).resolves.toMatchObject({ type: 'done' });
  });

  it('surfaces a failed refresh as expired auth without hanging', async () => {
    const { client, xhrs } = setup({
      refreshAuth: async () => { throw { response: { status: 401 } }; },
    });
    const handle = client(request, jest.fn());
    await xhrs[0].finish(401, '{"detail":"expired"}');

    await expect(handle.promise).rejects.toMatchObject({ status: 401, unauthorized: true });
    expect(xhrs).toHaveLength(1);
  });

  it('uses stable client-safe messages for HTTP failures without echoing backend detail', async () => {
    const { client, xhrs } = setup();
    const handle = client(request, jest.fn());
    await xhrs[0].finish(429, '{"detail":"Chat quota exhausted. Try again later."}');
    await expect(handle.promise).rejects.toMatchObject({
      status: 429,
      message: 'Assistant usage is temporarily limited. Try again later.',
    });
  });

  it('treats a forbidden account as a permission error, not an expired session', async () => {
    const { client, xhrs } = setup();
    const handle = client(request, jest.fn());
    await xhrs[0].finish(403, '{"detail":"internal tenant diagnostic must not be shown"}');
    await expect(handle.promise).rejects.toMatchObject({
      status: 403,
      unauthorized: false,
      message: 'This request is not available for the current account.',
    });
  });

  it('preserves partial output when the server terminates a failed stream', async () => {
    const { client, xhrs } = setup();
    const handle = client(request, jest.fn());
    xhrs[0].emit('{"type":"delta","text":"partial"}\n');
    xhrs[0].emit('{"type":"error","message":"The model stream stopped before it completed.","partial":true}\n');
    await xhrs[0].finish();
    await expect(handle.promise).rejects.toMatchObject({
      status: 200,
      partialText: 'partial',
      message: 'The assistant stream ended before a complete answer.',
    });
  });

  it('drops malformed optional metadata and bounds valid metadata from the server', async () => {
    const { client, xhrs } = setup();
    const handle = client(request, jest.fn());
    xhrs[0].emit(`${JSON.stringify({
      type: 'done',
      response: 'safe response',
      session_id: { unexpected: true },
      provider: { unexpected: true },
      model: 42,
      mode: 'not-a-supported-mode',
      grounded: 'yes',
      notice: 'n'.repeat(900),
      tools: ['risk_status'],
      experience_event_id: { unexpected: true },
    })}\n`);
    await xhrs[0].finish();

    const done = await handle.promise;
    expect(done.response).toBe('safe response');
    expect(done.session_id).toBeUndefined();
    expect(done.provider).toBeUndefined();
    expect(done.model).toBeUndefined();
    expect(done.mode).toBeUndefined();
    expect(done.grounded).toBeUndefined();
    expect(done.notice).toHaveLength(512);
    expect(done.tools).toEqual(['risk_status']);
    expect(done.experience_event_id).toBeUndefined();
  });

  it('bounds aggregate stream bytes even when every NDJSON line is individually valid', async () => {
    const { client, xhrs } = setup();
    const handle = client(request, jest.fn());
    const observed = handle.promise.then(
      () => { throw new Error('Expected the bounded stream to reject.'); },
      (error: Error) => error
    );
    const paddedLine = `${JSON.stringify({ type: 'delta', text: '' }).padEnd(60_000, ' ')}\n`;
    for (let i = 0; i < 10 && !xhrs[0].aborted; i += 1) xhrs[0].emit(paddedLine);

    await expect(observed).resolves.toMatchObject({
      message: 'Assistant response exceeded the mobile safety limit.',
      partialText: '',
    });
    expect(xhrs[0].aborted).toBe(true);
  });

  it('bounds cumulative assistant text before it can grow unbounded in screen state', async () => {
    const { client, xhrs } = setup();
    const handle = client(request, jest.fn());
    const observed = handle.promise.then(
      () => { throw new Error('Expected oversized assistant text to reject.'); },
      (error: Error) => error
    );
    xhrs[0].emit(`${JSON.stringify({ type: 'delta', text: 'x'.repeat(40_000) })}\n`);
    xhrs[0].emit(`${JSON.stringify({ type: 'delta', text: 'y'.repeat(40_000) })}\n`);

    await expect(observed).resolves.toMatchObject({
      message: 'Assistant response exceeded the mobile safety limit.',
      partialText: 'x'.repeat(40_000),
    });
    expect(xhrs[0].aborted).toBe(true);
  });

  it('rejects malformed lines and successful responses without a terminal done event', async () => {
    const malformed = setup();
    const bad = malformed.client(request, jest.fn());
    const malformedResult = bad.promise.then(
      () => { throw new Error('Expected malformed assistant stream to reject.'); },
      (error: Error) => error
    );
    malformed.xhrs[0].emit('not-json\n');
    await expect(malformedResult).resolves.toThrow('Invalid assistant stream');

    const incomplete = setup();
    const missingDone = incomplete.client(request, jest.fn());
    incomplete.xhrs[0].emit('{"type":"delta","text":"hello"}\n');
    await incomplete.xhrs[0].finish();
    await expect(missingDone.promise).rejects.toThrow('ended before completion');
  });

  it('rejects empty and over-limit prompts before opening a network request', () => {
    const { client, xhrs } = setup();
    expect(() => client({ message: '  ', session_id: 'mobile' }, jest.fn())).toThrow('Enter a message');
    expect(() => client({ message: 'x'.repeat(4097), session_id: 'mobile' }, jest.fn())).toThrow('4,096');
    expect(xhrs).toHaveLength(0);
  });
});

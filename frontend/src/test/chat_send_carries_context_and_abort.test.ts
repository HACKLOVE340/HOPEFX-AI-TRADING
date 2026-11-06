/**
 * The non-streaming chat call must carry BOTH the page context and a
 * cancellation signal — and they must be two separate arguments.
 *
 * Why this test exists (audit F-31, reproduced by the 100-platform research
 * packet's isolated frontend verification): `AIChat` passed its `hubContext` as
 * the SIGNAL argument of `aiAssistantApi.send`, whose fifth parameter is an
 * `AbortSignal`. TypeScript rejected the file (TS2345 at AIChat.tsx:344-345) so
 * `npm run build` failed, and the non-streaming path had no cancellation at all
 * — a 90 s+ CPU-model turn with a stop button that did nothing.
 *
 * The contract asserted here: the context goes in the BODY (`hub_context`, the
 * same key the streaming path sends) and the signal goes in the AXIOS OPTIONS;
 * passing one without the other does not smuggle it into the other's slot.
 *
 * Only axios is mocked, so the real `useApi` module builds the real call — the
 * thing this test is about.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';

// vi.mock factories are hoisted above the imports, so the spy has to be created
// inside vi.hoisted — a plain `const` above it is still in the temporal dead
// zone when the factory runs (that mistake cost two runs of this file).
const { post } = vi.hoisted(() => ({ post: vi.fn(async () => ({ data: {} })) }));

vi.mock('axios', () => {
  const noop = () => vi.fn();
  const create = () => ({
    post,
    get: vi.fn(), put: vi.fn(), patch: vi.fn(), delete: vi.fn(),
    interceptors: { request: { use: noop() }, response: { use: noop() } },
  });
  return { default: { create, post, get: vi.fn(), isAxiosError: () => false }, create };
});

import { aiAssistantApi } from '../hooks/useApi';

/** A context shaped the way the hub produces it — one field is enough. */
const ctx = { page: '/dashboard', surface: 'portfolio' } as never;

describe('aiAssistantApi.send', () => {
  beforeEach(() => post.mockClear());

  it('sends the hub context in the body, not as the signal', async () => {
    await aiAssistantApi.send('hello', 'assistant', undefined, undefined, undefined, ctx);
    expect(post).toHaveBeenCalledTimes(1);
    const [, body, opts] = post.mock.calls[0] as unknown as [string, Record<string, unknown>, Record<string, unknown>];
    expect(body.hub_context).toEqual(ctx);
    expect(opts.signal).toBeUndefined();
  });

  it('hands the caller their own AbortSignal so the turn can be stopped', async () => {
    const controller = new AbortController();
    await aiAssistantApi.send('hello', 'assistant', undefined, undefined, controller.signal, ctx);
    const [, , opts] = post.mock.calls[0] as unknown as [string, unknown, Record<string, unknown>];
    expect(opts.signal).toBe(controller.signal);
    expect(controller.signal.aborted).toBe(false);
    controller.abort();
    expect(controller.signal.aborted).toBe(true);
  });

  it('omits the context key entirely when there is no context', async () => {
    await aiAssistantApi.send('hello', 'assistant', undefined, undefined, undefined);
    const [, body] = post.mock.calls[0] as unknown as [string, Record<string, unknown>];
    expect(body).not.toHaveProperty('hub_context');
  });

  it('keeps generation id and images beside the context', async () => {
    await aiAssistantApi.send(
      'hello', 'assistant', [{ media_type: 'image/png', data_b64: 'x' }] as never, 'gen-1', undefined, ctx,
    );
    const [, body] = post.mock.calls[0] as unknown as [string, Record<string, unknown>];
    expect(body.generation_id).toBe('gen-1');
    expect(Array.isArray(body.images)).toBe(true);
    expect(body.hub_context).toEqual(ctx);
  });
});

/**
 * An AI request must not be abandoned by the browser while the server is
 * still legitimately working on it.
 *
 * `aiStrategyApi.generate` carried the axios default (30 s) while the server
 * runs up to three model calls of up to 120 s each, so a real generation was
 * cut off client-side and shown as a failure. `aiAssistantApi.send` allowed
 * 35 s against a server cap of 25 s — fine for a hosted frontier model, and
 * far too short for a local model on a CPU, which is what the owner runs.
 * And `send` could not carry an image at all.
 */
import { describe, it, expect, vi, afterEach } from 'vitest';
import { api, aiAssistantApi, aiStrategyApi } from '../hooks/useApi';

afterEach(() => vi.restoreAllMocks());

describe('AI request budgets', () => {
  it('strategy generation waits for the whole multi-iteration run', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} } as never);
    await aiStrategyApi.generate({ prompt: 'x' });
    const config = post.mock.calls[0]?.[2] as { timeout?: number } | undefined;
    expect(config?.timeout ?? 0).toBeGreaterThanOrEqual(360_000);
  });

  it('chat waits long enough for a local model, and carries images', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} } as never);
    const images = [{ media_type: 'image/png', data_b64: 'AAAA' }];
    await aiAssistantApi.send('hi', 'assistant', images);
    const [url, body, config] = post.mock.calls[0] as [string, Record<string, unknown>, { timeout?: number }];
    expect(url).toBe('/chat');
    expect(body.images).toEqual(images);
    expect(config?.timeout ?? 0).toBeGreaterThanOrEqual(100_000);
  });

  it('a text-only message sends no images field noise', async () => {
    const post = vi.spyOn(api, 'post').mockResolvedValue({ data: {} } as never);
    await aiAssistantApi.send('hi', 'assistant');
    const body = (post.mock.calls[0]?.[1] ?? {}) as Record<string, unknown>;
    expect(body.images ?? []).toEqual([]);
  });
});

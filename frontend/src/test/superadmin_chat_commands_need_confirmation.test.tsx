/**
 * The master-control "AI SuperAdmin Assistant" chat used to match SUBSTRINGS of
 * the typed message and immediately call the kill switch, pause or resume, then
 * print a hard-coded success sentence whatever the server answered. So the
 * question "what happens if I release kill switch?" RELEASED the kill switch,
 * and a refused release (the route answers HTTP 200 `{ok: false}`) was shown as
 * "Kill switch RELEASED".
 *
 * These tests pin the repaired contract:
 *   - a question or incidental mention is sent to the assistant, never executed;
 *   - an explicit command shows a confirmation card and calls nothing until
 *     Confirm; Cancel calls nothing;
 *   - the result is read from the server's answer: `{ok: false}` and HTTP
 *     errors render as "did NOT happen", never as success.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { aiAssistantApi, superadminApi } from '../hooks/useApi';
import { useStore } from '../store';
import AIAssistantSection from '../pages/superadmin/AIAssistantSection';

function renderChat() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <AIAssistantSection />
    </QueryClientProvider>,
  );
}

let killSwitch: ReturnType<typeof vi.fn>;
let pauseTrading: ReturnType<typeof vi.fn>;
let resumeTrading: ReturnType<typeof vi.fn>;
let stream: ReturnType<typeof vi.fn>;

beforeEach(() => {
  vi.restoreAllMocks();
  useStore.setState({ user: { id: 'owner', role: 'superadmin', email: 'owner@example.test' } } as never);
  killSwitch = vi.spyOn(superadminApi, 'killSwitch').mockResolvedValue({ data: { ok: true, kill_switch_active: false } } as never) as never;
  pauseTrading = vi.spyOn(superadminApi, 'pauseTrading').mockResolvedValue({ data: { ok: true, engine_status: 'paused' } } as never) as never;
  resumeTrading = vi.spyOn(superadminApi, 'resumeTrading').mockResolvedValue({ data: { ok: true, engine_status: 'running' } } as never) as never;
  stream = vi.spyOn(aiAssistantApi, 'stream').mockImplementation((async (
    _text: string, _session: string, _a: unknown, _b: unknown,
    onEvent: (e: { type: string; response?: string }) => Promise<void> | void,
  ) => { await onEvent({ type: 'done', response: 'An assistant answer.' }); }) as never) as never;
});

async function typeAndSend(text: string) {
  const box = screen.getByRole('textbox', { name: /message/i });
  await userEvent.clear(box);
  await userEvent.type(box, text);
  await userEvent.keyboard('{Enter}');
}

function noControlCalled() {
  expect(killSwitch).not.toHaveBeenCalled();
  expect(pauseTrading).not.toHaveBeenCalled();
  expect(resumeTrading).not.toHaveBeenCalled();
}

describe('typed text never executes a trading control', () => {
  it.each([
    'what happens if I release kill switch?',
    'release kill switch?',
    "don't release kill switch",
    'should I pause trading today?',
    'explain when to resume trading',
  ])('"%s" goes to the assistant and calls no control', async (text) => {
    renderChat();
    await typeAndSend(text);
    await waitFor(() => expect(stream).toHaveBeenCalled());
    expect(stream.mock.calls[0]?.[0]).toBe(text);
    noControlCalled();
    expect(screen.queryByRole('button', { name: /confirm/i })).toBeNull();
  });
});

describe('an explicit command asks first', () => {
  it('"release kill switch" shows a confirmation and calls nothing until Confirm', async () => {
    renderChat();
    await typeAndSend('release kill switch');
    const card = await screen.findByRole('group', { name: /confirm command/i });
    expect(card).toHaveTextContent(/release the kill switch/i);
    expect(card).toHaveTextContent(/trading may resume/i);
    noControlCalled();
    expect(stream).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole('button', { name: /confirm: release the kill switch/i }));
    await waitFor(() => expect(killSwitch).toHaveBeenCalledWith(false));
    expect(await screen.findByText(/kill switch released.*server confirms.*inactive/i)).toBeInTheDocument();
  });

  it('Cancel calls nothing', async () => {
    renderChat();
    await typeAndSend('engage kill switch');
    await screen.findByRole('group', { name: /confirm command/i });
    await userEvent.click(screen.getByRole('button', { name: /^cancel/i }));
    noControlCalled();
    expect(screen.queryByRole('group', { name: /confirm command/i })).toBeNull();
    expect(screen.getByText(/cancelled.*nothing was sent/i)).toBeInTheDocument();
  });

  it('typing "yes" while a command is pending confirms nothing', async () => {
    renderChat();
    await typeAndSend('resume trading');
    await screen.findByRole('group', { name: /confirm command/i });
    expect(screen.getByRole('textbox', { name: /message/i })).toBeDisabled();
    noControlCalled();
  });

  it('a slash command is recognised and also asks first', async () => {
    renderChat();
    await typeAndSend('/pause');
    await screen.findByRole('group', { name: /confirm command/i });
    noControlCalled();
    await userEvent.click(screen.getByRole('button', { name: /confirm: pause trading/i }));
    await waitFor(() => expect(pauseTrading).toHaveBeenCalled());
    expect(await screen.findByText(/trading paused.*server confirms/i)).toBeInTheDocument();
  });
});

describe('the result comes from the server, not a constant', () => {
  it('a refused release (HTTP 200 {ok:false}) is reported as NOT done', async () => {
    killSwitch.mockResolvedValue({ data: {
      ok: false, kill_switch_active: true,
      error: 'Kill switch transition failed; trading remains halted or requires operator verification.',
    } } as never);
    renderChat();
    await typeAndSend('release kill switch');
    await screen.findByRole('group', { name: /confirm command/i });
    await userEvent.click(screen.getByRole('button', { name: /confirm: release the kill switch/i }));
    await waitFor(() => expect(killSwitch).toHaveBeenCalled());
    expect(await screen.findAllByText(/did NOT happen/)).not.toHaveLength(0);
    expect(screen.getAllByText(/transition failed/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/kill switch released/i)).toBeNull();
  });

  it('a 403 from the server is reported as NOT done', async () => {
    resumeTrading.mockRejectedValue({ response: { status: 403, data: { detail: '2FA step-up required' } } });
    renderChat();
    await typeAndSend('resume trading');
    await screen.findByRole('group', { name: /confirm command/i });
    await userEvent.click(screen.getByRole('button', { name: /confirm: resume trading/i }));
    expect(await screen.findAllByText(/did NOT happen/)).not.toHaveLength(0);
    expect(screen.getAllByText(/403/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/trading resumed/i)).toBeNull();
  });

  it('no response at all is reported as unconfirmed, never as success', async () => {
    pauseTrading.mockRejectedValue({ request: {} });
    renderChat();
    await typeAndSend('pause trading');
    await screen.findByRole('group', { name: /confirm command/i });
    await userEvent.click(screen.getByRole('button', { name: /confirm: pause trading/i }));
    expect(await screen.findAllByText(/NOT confirmed/)).not.toHaveLength(0);
    expect(screen.queryByText(/trading paused/i)).toBeNull();
  });

  it('ok:true that does not state the requested state is not success', async () => {
    killSwitch.mockResolvedValue({ data: { ok: true } } as never);
    renderChat();
    await typeAndSend('engage kill switch');
    await screen.findByRole('group', { name: /confirm command/i });
    await userEvent.click(screen.getByRole('button', { name: /confirm: engage the kill switch/i }));
    expect(await screen.findAllByText(/NOT confirmed/)).not.toHaveLength(0);
    expect(screen.queryByText(/kill switch engaged/i)).toBeNull();
  });
});

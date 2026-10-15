/**
 * The AI chat box can take a picture, and says who answered.
 *
 * Owner, 2026-10-01: "there's no way to send a picture to the AI on any AI
 * page" — unlike any ordinary chat box. And "you cannot chat there": the box
 * swallowed every failure into one sentence ("I couldn't reach the assistant
 * just now. Please check your connection") whatever actually happened — a
 * quota refusal, an admin gate, a model that was simply slow — so the person
 * could not tell a broken feature from a busy one.
 *
 * <AIChat> backs both the AI Assistant page and the support widget, so these
 * tests pin the shared core:
 *   - an attach control exists, takes an image, previews it, and the image
 *     travels with the message as { media_type, data_b64 };
 *   - paste works too, because that is how people move screenshots;
 *   - a non-image is refused in the browser, before any upload;
 *   - the reply names the model that wrote it, and any notice is shown;
 *   - a server refusal shows the server's reason, not "check your connection".
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import React from 'react';

const send = vi.fn();
const startListening = vi.fn();
const clearHistory = vi.fn().mockResolvedValue({ data: {} });

vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: {
    send: (...a: unknown[]) => send(...a),
    clearHistory: (...a: unknown[]) => clearHistory(...a),
    status: vi.fn().mockResolvedValue({ data: {} }),
  },
}));
vi.mock('../hooks/useVoice', () => ({
  useVoice: () => ({
    sttSupported: true, ttsSupported: false, listening: false, transcript: '',
    speak: vi.fn(), cancelSpeak: vi.fn(), startListening: (...args: unknown[]) => startListening(...args), stopListening: vi.fn(),
  }),
}));
vi.mock('../hub/presenceSummons', () => ({ summonPresence: vi.fn(), dismissPresence: vi.fn() }));

import AIChat from '../components/ai/AIChat';

// jsdom has no layout, so no scrollIntoView; the chat scrolls to its newest turn.
Element.prototype.scrollIntoView = vi.fn();

const PNG_BYTES = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3, 4]);
const pngFile = (name = 'chart.png') => new File([PNG_BYTES], name, { type: 'image/png' });

describe('<AIChat> attachments', () => {
  it('refuses retained microphone callbacks while history clearing is pending', async () => {
    let finish!: (value: unknown) => void;
    clearHistory.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    startListening.mockClear();
    render(<AIChat sessionId="clear-voice" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    await screen.findByText('It is a gold chart.');
    fireEvent.click(screen.getByRole('button', { name: /speak your message/i }));
    const transcript = startListening.mock.calls[0]![0] as (text: string) => void;
    fireEvent.click(screen.getByRole('button', { name: /clear conversation/i }));
    send.mockClear();
    transcript('A late voice message');
    expect(send).not.toHaveBeenCalled();
    finish({ data: {} });
    await waitFor(() => expect(screen.queryByText('It is a gold chart.')).toBeNull());
  });
  it('waits for history clearing before allowing another message', async () => {
    let finish!: (value: unknown) => void;
    clearHistory.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    render(<AIChat sessionId="clear-pending" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    await screen.findByText('It is a gold chart.');
    fireEvent.click(screen.getByRole('button', { name: /clear conversation/i }));
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Next message' } });
    expect(screen.getByRole('button', { name: /^send$/i })).toBeDisabled();
    finish({ data: {} });
    await waitFor(() => expect(screen.getByRole('button', { name: /^send$/i })).toBeEnabled());
    expect(screen.queryByText('It is a gold chart.')).toBeNull();
  });

  it('preserves the visible transcript when history clearing fails', async () => {
    clearHistory.mockRejectedValueOnce({ response: { status: 503, data: { detail: 'History unavailable' } } });
    render(<AIChat sessionId="clear-failed" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Hello' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    await screen.findByText('It is a gold chart.');
    fireEvent.click(screen.getByRole('button', { name: /clear conversation/i }));
    await screen.findByRole('alert');
    expect(screen.getByText('It is a gold chart.')).toBeTruthy();
    expect(screen.getByRole('alert').textContent).toContain('History unavailable');
  });
  it('cannot clear a conversation while a reply is still arriving', async () => {
    let finish!: (value: unknown) => void;
    send.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
    clearHistory.mockClear();
    render(<AIChat sessionId="workbench-pending" generationId="pending" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Explain it' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    const clear = screen.getByRole('button', { name: /clear conversation/i });
    expect(clear).toBeDisabled();
    fireEvent.click(clear);
    expect(clearHistory).not.toHaveBeenCalled();
    finish({ data: { response: 'Finished answer' } });
    await screen.findByText('Finished answer');
    await waitFor(() => expect(clear).toBeEnabled());
    fireEvent.click(clear);
    await waitFor(() => expect(clearHistory).toHaveBeenCalledWith('workbench-pending'));
  });
  it('continues a Workbench job with ordinary messages and the job reference', async () => {
    send.mockResolvedValue({ data: { response: 'A follow-up answer.' } });
    render(<AIChat sessionId="workbench-first" generationId="first" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Explain that result' } });
    fireEvent.keyDown(screen.getByLabelText('Message'), { key: 'Enter' });
    await screen.findByText('A follow-up answer.');
    // WP-01: the non-streaming branch owns an AbortController, so the fifth
    // argument is a live AbortSignal now, not the `undefined` this assertion
    // was written against (the sixth, hub context, is unset in this render).
    expect(send).toHaveBeenCalledWith('Explain that result', 'workbench-first', undefined, 'first', expect.any(AbortSignal), undefined);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'And next?' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => expect(send).toHaveBeenCalledTimes(2));
    expect(send).toHaveBeenLastCalledWith('And next?', 'workbench-first', undefined, 'first', expect.any(AbortSignal), undefined);
  });
  beforeEach(() => {
    send.mockReset();
    send.mockResolvedValue({
      data: { response: 'It is a gold chart.', provider: 'ollama', model: 'llava', mode: 'model', images_seen: true },
    });
  });

  it('uses the latest Hub context after a mounted conversation changes page or focus', async () => {
    const first = { page: { label: 'Trade', area: 'Trading', known: true, inspected: true, reason: '' } };
    const second = { page: { label: 'Portfolio', area: 'Account', known: true, inspected: true, reason: '' } };
    const view = render(<AIChat sessionId="same-session" hubContext={first} />);
    view.rerender(<AIChat sessionId="same-session" hubContext={second} />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Explain this page' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));
    await waitFor(() => expect(send).toHaveBeenCalled());
    expect(send).toHaveBeenLastCalledWith('Explain this page', 'same-session', undefined, undefined, expect.any(AbortSignal), second);
  });

  it('has an accessible attach control', () => {
    render(<AIChat sessionId="assistant" />);
    expect(screen.getByRole('button', { name: /attach image/i })).toBeTruthy();
  });

  it('sends a chosen image with the message and previews it first', async () => {
    const { container } = render(<AIChat sessionId="assistant" />);
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    expect(input).toBeTruthy();
    expect(input.accept).toMatch(/image/);

    fireEvent.change(input, { target: { files: [pngFile()] } });
    expect(await screen.findByRole('img', { name: /chart\.png/i })).toBeTruthy();

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'what is this?' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

    await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
    const [message, session, images] = send.mock.calls[0] ?? [];
    expect(message).toBe('what is this?');
    expect(session).toBe('assistant');
    expect(images).toHaveLength(1);
    expect(images[0].media_type).toBe('image/png');
    expect(images[0].data_b64.length).toBeGreaterThan(0);
    expect(images[0].data_b64.startsWith('data:')).toBe(false);
  });

  it('can send an image with no text', async () => {
    const { container } = render(<AIChat sessionId="assistant" />);
    fireEvent.change(container.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [pngFile()] } });
    await screen.findByRole('img', { name: /chart\.png/i });

    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

    await waitFor(() => expect(send).toHaveBeenCalledTimes(1));
    expect(String(send.mock.calls[0]?.[0] ?? '').length).toBeGreaterThan(0);
  });

  it('accepts a pasted screenshot', async () => {
    render(<AIChat sessionId="assistant" />);
    const file = pngFile('pasted.png');
    fireEvent.paste(screen.getByLabelText('Message'), {
      clipboardData: { items: [{ kind: 'file', type: 'image/png', getAsFile: () => file }], files: [file] },
    });
    expect(await screen.findByRole('img', { name: /pasted\.png/i })).toBeTruthy();
  });

  it('refuses a file that is not an image, before uploading anything', async () => {
    const { container } = render(<AIChat sessionId="assistant" />);
    const pdf = new File([new Uint8Array([1, 2, 3])], 'report.pdf', { type: 'application/pdf' });
    fireEvent.change(container.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [pdf] } });

    expect(await screen.findByText(/only images/i)).toBeTruthy();
    expect(send).not.toHaveBeenCalled();
  });

  it('can remove an attachment before sending', async () => {
    const { container } = render(<AIChat sessionId="assistant" />);
    fireEvent.change(container.querySelector('input[type="file"]') as HTMLInputElement, { target: { files: [pngFile()] } });
    await screen.findByRole('img', { name: /chart\.png/i });

    fireEvent.click(screen.getByRole('button', { name: /remove chart\.png/i }));

    await waitFor(() => expect(screen.queryByRole('img', { name: /chart\.png/i })).toBeNull());
  });
});

describe('<AIChat> says who answered and why it could not', () => {
  // Braces matter: a hook that RETURNS a function has it run as teardown.
  beforeEach(() => { send.mockReset(); });

  it('names the model that wrote the reply', async () => {
    send.mockResolvedValue({ data: { response: 'Hello.', provider: 'ollama', model: 'llama3', mode: 'model' } });
    render(<AIChat sessionId="assistant" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'hi' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

    expect(await screen.findByText(/ollama · llama3/i)).toBeTruthy();
  });

  it('shows a notice the server attached, e.g. an image that could not be read', async () => {
    send.mockResolvedValue({
      data: {
        response: 'I cannot see images here.', mode: 'model', provider: 'ollama', model: 'llama3',
        images_seen: false, notice: 'Your image was not read. No model that can see images is reachable.',
      },
    });
    render(<AIChat sessionId="assistant" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'look' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

    expect(await screen.findByText(/your image was not read/i)).toBeTruthy();
  });

  it("shows the server's reason for a refusal instead of blaming the connection", async () => {
    // An axios error is an Error carrying the server's response.
    const refusal = Object.assign(new Error('Request failed with status code 429'), {
      response: { status: 429, data: { detail: 'Daily AI usage limit reached (200 requests per 24 hours).' } },
    });
    send.mockImplementation(() => Promise.reject(refusal));
    render(<AIChat sessionId="assistant" />);
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'hi' } });
    fireEvent.click(screen.getByRole('button', { name: /^send$/i }));

    expect(await screen.findByText(/daily ai usage limit reached/i)).toBeTruthy();
    expect(screen.queryByText(/check your connection/i)).toBeNull();
  });
});

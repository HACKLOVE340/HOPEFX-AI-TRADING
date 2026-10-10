/**
 * The AI Assistant page names the model it is talking to, from the server's
 * measurement of the gateway chain — and when nothing can answer, says why.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import React from 'react';

const status = vi.fn();
vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: { status: (...a: unknown[]) => status(...a), send: vi.fn(), clearHistory: vi.fn() },
}));

import ModelRouteBadge from '../components/ai/ModelRouteBadge';

const show = () => render(<MemoryRouter><ModelRouteBadge /></MemoryRouter>);

describe('<ModelRouteBadge>', () => {
  beforeEach(() => { status.mockReset(); });

  it('names the chat model and the image model', async () => {
    status.mockResolvedValue({ data: {
      ready: true, backend: 'ollama', model: 'llama3',
      vision: { available: true, provider: 'ollama', model: 'llava' },
    } });
    show();
    expect(await screen.findByText(/answering with ollama · llama3/i)).toBeTruthy();
    expect(screen.getByText(/images: ollama · llava/i)).toBeTruthy();
  });

  it('says when no model can read images', async () => {
    status.mockResolvedValue({ data: { ready: true, backend: 'ollama', model: 'llama3', vision: { available: false } } });
    show();
    expect(await screen.findByText(/no model that can see/i)).toBeTruthy();
  });

  it("explains, in the server's words, why nothing can answer", async () => {
    status.mockResolvedValue({ data: { ready: false, detail: 'Hosted AI vendors are blocked: no saved egress policy.' } });
    show();
    expect(await screen.findByText(/no saved egress policy/i)).toBeTruthy();
    expect(screen.getByRole('link', { name: /ai core/i })).toBeTruthy();
  });
});

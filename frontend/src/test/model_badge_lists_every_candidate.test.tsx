/**
 * GET /api/chat/status lists `candidates`: every model a turn could try, in
 * order, with its measured state and which one is answering (chat backend,
 * 2026-12-07). The assistant pages showed only the first chain leg, so an
 * owner whose own model was not pulled saw "Answering with …" and nothing
 * about why the next model would answer instead.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import React from 'react';

const status = vi.fn();
vi.mock('../hooks/useApi', () => ({
  aiAssistantApi: { status: (...a: unknown[]) => status(...a) },
}));

import ModelRouteBadge from '../components/ai/ModelRouteBadge';

beforeEach(() => { status.mockReset(); });

describe('<ModelRouteBadge> candidates', () => {
  it('lists every candidate with its state and marks the one answering', async () => {
    status.mockResolvedValue({ data: {
      ready: true, backend: 'ollama', model: 'hopefx-assistant:trial', vision: { available: false },
      candidates: [
        { provider: 'ollama', model: 'hopefx-assistant:trial', state: 'not_pulled', answering: false, probe_ms: 12.5, last_attempt: null },
        { provider: 'ollama', model: 'llama3.2:3b', state: 'ready', answering: true, probe_ms: 12.5, last_attempt: null },
        { provider: 'anthropic', model: null, state: 'blocked_by_egress', answering: false, probe_ms: null, last_attempt: null },
      ],
    } });
    render(<MemoryRouter><ModelRouteBadge /></MemoryRouter>);
    const list = await screen.findByRole('list', { name: /models that could answer/i });
    const rows = Array.from(list.querySelectorAll('li')).map((li) => li.textContent ?? '');
    expect(rows).toHaveLength(3);
    expect(rows[0]).toMatch(/hopefx-assistant:trial.*not pulled/i);
    expect(rows[1]).toMatch(/llama3\.2:3b.*answering/i);
    expect(rows[2]).toMatch(/anthropic.*blocked by the egress policy/i);
  });

  it('shows no list when the server sends no candidates', async () => {
    status.mockResolvedValue({ data: { ready: true, backend: 'ollama', model: 'llama3', vision: { available: false } } });
    render(<MemoryRouter><ModelRouteBadge /></MemoryRouter>);
    await screen.findByText(/answering with ollama · llama3/i);
    expect(screen.queryByRole('list', { name: /models that could answer/i })).toBeNull();
  });
});

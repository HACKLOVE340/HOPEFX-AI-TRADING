/**
 * The SuperAdmin assistant (/admin/assistant, superadmin/AIAssistantSection.tsx)
 * is its own chat panel, not the shared chat core, so it rendered no ui/1.0
 * cards: the server streamed a `card` frame and saved the card with the turn,
 * and this page dropped both. It now draws the card from the `card` frame,
 * keeps the saved cards from `done`, draws saved cards on reload, and offers
 * Pin on a saved reply. All data here is SYNTHETIC.
 */
import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { aiAssistantApi } from '../hooks/useApi';
import { useStore } from '../store';
import { chatThreadKey } from '../lib/continuity';
import AIAssistantSection, { ADMIN_ASSISTANT_THREAD } from '../pages/superadmin/AIAssistantSection';

const USER = { id: 'owner', role: 'superadmin', email: 'owner@example.test' };
const KEY = chatThreadKey(USER.id, 'superadmin', ADMIN_ASSISTANT_THREAD);
const READ_AT = '2026-12-07T10:00:00+00:00';

const statusOutcome = (title = 'Platform status') => ({
  tool: 'assistant.platform_status', ok: true, error: null, data: {},
  ui: {
    schema_version: '1.0', id: 'platform_status-0-x', component: 'status_panel', presentation: 'inline', title,
    state: 'ready', state_reason: null,
    provenance: { tool: 'assistant.platform_status', endpoint: '/api/status', status: 200, read_at: READ_AT },
    props: { overall: 'operational', headline: 'SYNTHETIC: 1 of 1 operational', components: [], metrics: [], messages: [] },
    actions: [{ id: 'pin_to_workspace', label: 'Pin', params: {} }, { id: 'copy_values', label: 'Copy', params: {} }],
    drilldown: { route: '/system-status', label: 'Open System Status', query: {} },
    permissions: { read_only: true, min_role: 'starter' },
  },
});

const renderChat = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <AIAssistantSection />
  </QueryClientProvider>,
);

beforeEach(() => {
  vi.restoreAllMocks();
  useStore.setState({
    user: USER,
    chatThreads: { [KEY]: { turns: [], sending: false, serverConversationId: 'sa1' } },
  } as never);
  vi.spyOn(aiAssistantApi, 'conversations').mockResolvedValue({ data: { conversations: [] } } as never);
  vi.spyOn(aiAssistantApi, 'uiEvent').mockResolvedValue({} as never);
});

describe('/admin/assistant draws ui/1.0 cards', () => {
  it('draws a saved card when the conversation is read back, with Pin', async () => {
    vi.spyOn(aiAssistantApi, 'conversation').mockResolvedValue({ data: {
      conversation_id: 'sa1', title: 'Status', profile: 'superadmin', created_at: null, updated_at: null,
      messages: [
        { message_id: 'u1', role: 'user', content: 'is the platform up?', status: 'complete', mode: null, provider: null, model: null, notice: null, tools: [], created_at: null, completed_at: null },
        { message_id: 'a1', role: 'assistant', content: 'See the card.', status: 'complete', mode: 'offline', provider: null, model: null, notice: null, tools: [statusOutcome('Saved status')], created_at: null, completed_at: READ_AT },
      ],
    } } as never);
    const pin = vi.spyOn(aiAssistantApi, 'pin').mockResolvedValue({ data: { pin_id: 'p1' } } as never);
    renderChat();
    expect(await screen.findByRole('region', { name: 'Saved status' })).toBeTruthy();
    await userEvent.click(screen.getByRole('button', { name: /^Pin Saved status/ }));
    await waitFor(() => expect(pin).toHaveBeenCalledWith('sa1', 'a1', 0));
  });

  it('draws the streamed card frame before the answer finishes, and keeps the saved list on done', async () => {
    vi.spyOn(aiAssistantApi, 'conversation').mockResolvedValue({ data: {
      conversation_id: 'sa1', title: '', profile: 'superadmin', created_at: null, updated_at: null, messages: [],
    } } as never);
    let release: () => void = () => undefined;
    const gate = new Promise<void>((r) => { release = r; });
    vi.spyOn(aiAssistantApi, 'stream').mockImplementation((async (
      _t: string, _s: string, _a: unknown, _b: unknown, onEvent: (e: unknown) => void,
    ) => {
      onEvent({ type: 'status', state: 'accepted', conversation_id: 'sa1', reply_message_id: 'a9', persisted: true });
      onEvent({ type: 'card', tool: statusOutcome('Streamed status') });
      await gate;
      onEvent({ type: 'done', response: 'Answered.', tools: [statusOutcome('Final status')] });
    }) as never);
    renderChat();
    await userEvent.type(screen.getByRole('textbox', { name: /message/i }), 'is the platform up?');
    await userEvent.keyboard('{Enter}');
    expect(await screen.findByRole('region', { name: 'Streamed status' })).toBeTruthy();
    release();
    expect(await screen.findByRole('region', { name: 'Final status' })).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Streamed status' })).toBeNull();
  });
});

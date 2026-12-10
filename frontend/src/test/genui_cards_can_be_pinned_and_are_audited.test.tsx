/**
 * Pinning a card, and the content-free audit of what a person did with it
 * (docs/ai/GENERATIVE_UI.md: "Pinned cards", "Card interactions are audited").
 *
 * A card offers Pin only when it is part of a SAVED turn (a conversation id
 * and a message id), and pins by reference: (conversation, message, tool index).
 * The pinned workspace reads the cards back from the server and can unpin.
 * Interaction events carry enumerated values and ids only, never a figure.
 * All data here is SYNTHETIC.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import React from 'react';

const pin = vi.fn();
const pins = vi.fn();
const unpin = vi.fn();
const uiEvent = vi.fn();
vi.mock('../hooks/useApi', () => ({
  tradingApi: { ohlcv: vi.fn() },
  aiAssistantApi: {
    pin: (...a: unknown[]) => pin(...a),
    pins: (...a: unknown[]) => pins(...a),
    unpin: (...a: unknown[]) => unpin(...a),
    uiEvent: (...a: unknown[]) => uiEvent(...a),
  },
}));

import ChatToolResults, { type ChatToolOutcome } from '../components/ai/ChatToolResults';
import PinnedWorkspace from '../components/chat/core/genui/PinnedWorkspace';

const READ_AT = '2026-12-07T10:00:00+00:00';
const card = (state = 'ready') => ({
  schema_version: '1.0', id: 'risk_status-0-a', component: 'metric_card', presentation: 'inline',
  title: 'Account risk', state, state_reason: state === 'stale' ? 'Pinned reading from 2026-12-07. Ask again for the current figures.' : null,
  provenance: { tool: 'assistant.risk_status', endpoint: '/api/trading/risk', status: 200, read_at: READ_AT, stale: state === 'stale' },
  props: { metrics: [{ key: 'equity', label: 'Equity', value: 990, format: 'currency', unit: 'USD', tone: 'neutral' }], note: null },
  actions: [
    { id: 'pin_to_workspace', label: 'Pin', params: {} },
    { id: 'copy_values', label: 'Copy', params: {} },
    { id: 'open_drilldown', label: 'Open', params: {} },
  ],
  drilldown: { route: '/portfolio', label: 'Open Portfolio', query: {} },
  permissions: { read_only: true, min_role: 'starter' },
});
const outcome = (ui: unknown): ChatToolOutcome => ({ tool: 'assistant.risk_status', ok: true, error: null, data: {}, ui });

describe('pinning a card', () => {
  beforeEach(() => { pin.mockReset(); pins.mockReset(); unpin.mockReset(); uiEvent.mockReset(); uiEvent.mockResolvedValue({}); });

  it('offers no Pin on a card that is not part of a saved turn', () => {
    render(<ChatToolResults tools={[outcome(card())]} />);
    expect(screen.queryByRole('button', { name: /^Pin Account risk/ })).toBeNull();
  });

  it('pins by reference to the saved turn and says so', async () => {
    pin.mockResolvedValue({ data: { pin_id: 'p1' } });
    render(<ChatToolResults tools={[outcome(card()), outcome(card())]} pin={{ conversationId: 'c1', messageId: 'm1' }} />);
    const buttons = screen.getAllByRole('button', { name: /^Pin Account risk/ });
    fireEvent.click(buttons[1]!);
    await waitFor(() => expect(pin).toHaveBeenCalledWith('c1', 'm1', 1));
    expect(await screen.findByText('Pinned')).toBeTruthy();
    expect(uiEvent).toHaveBeenCalledWith(expect.objectContaining({
      event: 'pin_to_workspace', component: 'metric_card', tool: 'risk_status', conversation_id: 'c1', message_id: 'm1',
    }));
  });

  it('says why a pin failed instead of claiming it', async () => {
    pin.mockRejectedValue({ response: { status: 409, data: { detail: 'a workspace holds at most 50 pinned cards' } } });
    render(<ChatToolResults tools={[outcome(card())]} pin={{ conversationId: 'c1', messageId: 'm1' }} />);
    fireEvent.click(screen.getByRole('button', { name: /^Pin Account risk/ }));
    expect(await screen.findByText(/at most 50 pinned cards/)).toBeTruthy();
    expect(screen.queryByText('Pinned')).toBeNull();
  });

  it('audits interactions with enumerated values only, never a figure', async () => {
    Object.assign(navigator, { clipboard: { writeText: vi.fn().mockResolvedValue(undefined) } });
    render(<ChatToolResults tools={[outcome(card())]} pin={{ conversationId: 'c1', messageId: 'm1' }} />);
    fireEvent.click(screen.getByRole('button', { name: /Copy Account risk/ }));
    await waitFor(() => expect(uiEvent).toHaveBeenCalled());
    const sent = uiEvent.mock.calls[0]![0] as Record<string, unknown>;
    expect(Object.keys(sent).sort()).toEqual(['component', 'conversation_id', 'event', 'message_id', 'tool']);
    expect(JSON.stringify(sent)).not.toContain('990');
  });
});

describe('an empty card', () => {
  it('says its reason once, not again in the body', () => {
    const empty = {
      schema_version: '1.0', id: 'recent_incidents-0-a', component: 'data_table', presentation: 'inline',
      title: 'Recent incidents', state: 'empty', state_reason: 'SYNTHETIC: no incidents among measured days.',
      provenance: { tool: 'assistant.recent_incidents', endpoint: '/api/status/incidents', status: 200, read_at: READ_AT },
      props: { columns: [{ key: 'title', label: 'What happened', format: 'text', sortable: false }], rows: [],
        empty_text: 'SYNTHETIC: no incidents among measured days.', filterable: false },
      actions: [], drilldown: null, permissions: { read_only: true, min_role: 'starter' },
    };
    render(<ChatToolResults tools={[{ tool: 'assistant.recent_incidents', ok: true, error: null, data: {}, ui: empty }]} />);
    expect(screen.getAllByText('SYNTHETIC: no incidents among measured days.')).toHaveLength(1);
  });
});

describe('the pinned workspace', () => {
  beforeEach(() => { pins.mockReset(); unpin.mockReset(); uiEvent.mockReset(); uiEvent.mockResolvedValue({}); });

  it('reads the pins from the server and shows each as a dated, stale reading', async () => {
    pins.mockResolvedValue({ data: { pins: [
      { pin_id: 'p1', conversation_id: 'c1', message_id: 'm1', tool_index: 0, pinned_at: READ_AT, read_at: READ_AT, outcome: outcome(card('stale')) },
    ] } });
    render(<PinnedWorkspace />);
    const region = await screen.findByRole('region', { name: 'Account risk' });
    expect(within(region).getByText(/Pinned reading from/)).toBeTruthy();
    expect(within(region).queryByRole('button', { name: /^Pin Account risk/ })).toBeNull();
  });

  it('unpins and removes the card', async () => {
    pins.mockResolvedValue({ data: { pins: [
      { pin_id: 'p1', conversation_id: 'c1', message_id: 'm1', tool_index: 0, pinned_at: READ_AT, read_at: READ_AT, outcome: outcome(card('stale')) },
    ] } });
    unpin.mockResolvedValue({});
    render(<PinnedWorkspace />);
    fireEvent.click(await screen.findByRole('button', { name: /Unpin Account risk/ }));
    await waitFor(() => expect(unpin).toHaveBeenCalledWith('p1'));
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Account risk' })).toBeNull());
  });

  it('says when nothing is pinned, and when the pins could not be read', async () => {
    pins.mockResolvedValueOnce({ data: { pins: [] } });
    const { unmount } = render(<PinnedWorkspace />);
    expect(await screen.findByText(/Nothing pinned yet/)).toBeTruthy();
    unmount();
    pins.mockRejectedValueOnce({ response: { status: 503 } });
    render(<PinnedWorkspace />);
    expect(await screen.findByRole('alert')).toBeTruthy();
  });
});

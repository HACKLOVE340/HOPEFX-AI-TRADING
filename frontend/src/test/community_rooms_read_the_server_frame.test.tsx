/**
 * Community rooms (/chat) after the chat consolidation (2026-12-07).
 *
 * UnifiedChatPage read a live frame as flat ({id, content, ...}), and its test
 * pinned that shape. The server sends {"type": "message", "message": {...}}
 * (api/community_chat.py, the room broadcast), so the receiver of a live
 * message crashed (audit M-01). The rooms now live only on ChatPage, and this
 * pins the frame the server actually sends.
 *
 * It also pins the one rooms capability UnifiedChatPage had and ChatPage did
 * not: opening a room marks it read, so the unread badge clears.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, act, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const chat = vi.hoisted(() => ({
  rooms: vi.fn(async () => ({ data: { rooms: [{ id: 'r1', name: 'General', type: 'community', unread_count: 3 }] } })),
  messages: vi.fn(async () => ({ data: { messages: [] } })),
  sendMessage: vi.fn(async () => ({})),
  markRead: vi.fn(async () => ({})),
}));
vi.mock('../hooks/useApi', () => ({ chatApi: chat }));

const sockets: Array<{ onmessage: ((ev: { data: string }) => void) | null; close: () => void }> = [];
vi.mock('../lib/ws', () => ({
  openAuthenticatedWebSocket: vi.fn(() => {
    const ws = { onmessage: null, close: vi.fn() };
    sockets.push(ws);
    return ws;
  }),
}));

import ChatPage from '../pages/ChatPage';
import { useStore } from '../store';

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  sockets.length = 0;
  chat.markRead.mockClear();
  useStore.setState({
    isAuthenticated: true,
    token: 't',
    user: { id: 'u1', username: 'alice', role: 'user', plan: 'elite' } as never,
  } as never);
});

const renderPage = () => render(<MemoryRouter><ChatPage /></MemoryRouter>);

describe('a live message arrives in the frame the server sends', () => {
  it('renders {"type":"message","message":{...}}', async () => {
    renderPage();
    await waitFor(() => expect(sockets.length).toBeGreaterThan(0));
    const ws = sockets[sockets.length - 1]!;
    act(() => ws.onmessage?.({
      data: JSON.stringify({
        type: 'message',
        message: { id: 'm1', room_id: 'r1', user_id: 'u2', username: 'bob', content: 'gold looks heavy', created_at: '2026-12-07T10:00:00Z' },
      }),
    }));
    expect(await screen.findByText('gold looks heavy')).toBeTruthy();
  });

  it('ignores a frame of another type rather than crashing', async () => {
    renderPage();
    await waitFor(() => expect(sockets.length).toBeGreaterThan(0));
    const ws = sockets[sockets.length - 1]!;
    act(() => ws.onmessage?.({ data: JSON.stringify({ type: 'presence', users: 2 }) }));
    act(() => ws.onmessage?.({ data: 'not json' }));
    expect(screen.getAllByText(/general/i).length).toBeGreaterThan(0);
  });
});

describe('opening a room reads it', () => {
  it('marks the room read and clears its unread badge', async () => {
    renderPage();
    await waitFor(() => expect(chat.markRead).toHaveBeenCalledWith('r1'));
    await waitFor(() => expect(screen.queryByText('3')).toBeNull());
  });
});

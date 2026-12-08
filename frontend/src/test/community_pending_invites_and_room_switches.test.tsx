/**
 * Community rooms (/chat): pending invites and room switches (Codex review of PR 438).
 *
 * 4826819769 / 4826819822 — an invite is stored as `invited`, and the invite
 * notification links to `/chat?room=<id>`, but ChatPage ignored `?room=` and
 * had no way to accept. The server now lists the pending room with
 * `invited: true`; the page opens the room named in `?room=`, shows a Join
 * button for a pending room, and reads nothing from it (history, read mark,
 * socket) until `/join` succeeds, because all three answer 404 before then.
 *
 * 4826819857 — a send still in flight when the user switched rooms put its
 * saved message into the NEW room's list. The answer is now applied only
 * while its room is still the active one, and a failed send does not restore
 * its draft into another room's input.
 *
 * A frame from the previous room's socket, delivered after the switch, is
 * dropped too (independent review of PR 438, follow-up): the page reads frames
 * only from the socket it currently holds.
 *
 * Every test here failed on 84f20b565, except the last, added later, which
 * failed on 743d1adef.
 */
import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent, act } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';

const ROOMS = [
  { id: 'r1', name: 'General', type: 'community', unread_count: 0 },
  { id: 'r2', name: 'Metals', type: 'community', unread_count: 0 },
  { id: 'p1', name: 'Desk', type: 'private', unread_count: 0, invited: true },
];

const chat = vi.hoisted(() => ({
  rooms: vi.fn(),
  messages: vi.fn(async () => ({ data: { messages: [] } })),
  sendMessage: vi.fn(),
  markRead: vi.fn(async () => ({})),
  joinRoom: vi.fn(async () => ({ data: { room_id: 'p1', state: 'active', role: 'member' } })),
}));
vi.mock('../hooks/useApi', () => ({ chatApi: chat }));

const opened: string[] = [];
const socketsByPath: Record<string, { onmessage: ((ev: { data: string }) => void) | null }> = {};
vi.mock('../lib/ws', () => ({
  openAuthenticatedWebSocket: vi.fn((path: string) => {
    opened.push(path);
    const ws = { onmessage: null, close: vi.fn() };
    socketsByPath[path] = ws;
    return ws;
  }),
}));

import ChatPage from '../pages/ChatPage';
import { useStore } from '../store';

Element.prototype.scrollIntoView = vi.fn();

beforeEach(() => {
  opened.length = 0;
  chat.rooms.mockReset();
  chat.rooms.mockResolvedValue({ data: { rooms: ROOMS } });
  chat.messages.mockClear();
  chat.markRead.mockClear();
  chat.joinRoom.mockClear();
  chat.sendMessage.mockReset();
  useStore.setState({
    isAuthenticated: true,
    token: 't',
    user: { id: 'u1', username: 'alice', role: 'user', plan: 'elite' } as never,
  } as never);
});

const renderAt = (url: string) => render(<MemoryRouter initialEntries={[url]}><ChatPage /></MemoryRouter>);
const calledFor = (fn: { mock: { calls: unknown[][] } }, id: string) => fn.mock.calls.some(c => c[0] === id);

describe('?room= opens the room it names', () => {
  it('opens a listed room', async () => {
    renderAt('/chat?room=r2');
    await waitFor(() => expect(calledFor(chat.messages, 'r2')).toBe(true));
    expect(calledFor(chat.messages, 'r1')).toBe(false);
  });

  it('ignores an id that is not listed and opens the first room', async () => {
    renderAt('/chat?room=nope');
    await waitFor(() => expect(calledFor(chat.messages, 'r1')).toBe(true));
    expect(calledFor(chat.messages, 'nope')).toBe(false);
  });
});

describe('a pending invite can be accepted from the page', () => {
  it('shows Join and reads nothing from the room before joining', async () => {
    renderAt('/chat?room=p1');
    expect(await screen.findByRole('button', { name: /join desk/i })).toBeTruthy();
    expect(calledFor(chat.messages, 'p1')).toBe(false);
    expect(calledFor(chat.markRead, 'p1')).toBe(false);
    expect(opened).not.toContain('/ws/chat/p1');
    expect(screen.queryByRole('textbox', { name: 'Message' })).toBeNull();
  });

  it('joins through /join, then loads the room and opens its socket', async () => {
    renderAt('/chat?room=p1');
    fireEvent.click(await screen.findByRole('button', { name: /join desk/i }));
    await waitFor(() => expect(chat.joinRoom).toHaveBeenCalledWith('p1'));
    await waitFor(() => expect(calledFor(chat.messages, 'p1')).toBe(true));
    await waitFor(() => expect(opened).toContain('/ws/chat/p1'));
    expect(await screen.findByRole('textbox', { name: 'Message' })).toBeTruthy();
  });

  it('marks the pending room in the list', async () => {
    renderAt('/chat');
    expect(await screen.findByText(/invited/i)).toBeTruthy();
  });
});

describe('a send answered after a room switch stays in its own room', () => {
  const deferred = <T,>() => {
    let resolve!: (v: T) => void;
    let reject!: (e: unknown) => void;
    const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
    return { promise, resolve, reject };
  };

  const sendThenSwitch = async () => {
    const pending = deferred<unknown>();
    chat.sendMessage.mockReturnValueOnce(pending.promise);
    renderAt('/chat');
    const box = await screen.findByRole('textbox', { name: 'Message' });
    fireEvent.change(box, { target: { value: 'gold to the moon' } });
    fireEvent.keyDown(box, { key: 'Enter' });
    await waitFor(() => expect(chat.sendMessage).toHaveBeenCalledWith('r1', 'gold to the moon'));
    fireEvent.click(screen.getByText('Metals'));
    await waitFor(() => expect(calledFor(chat.messages, 'r2')).toBe(true));
    await waitFor(() => expect(screen.queryByText('gold to the moon')).toBeNull());
    return pending;
  };

  it('does not insert the saved message into the new room', async () => {
    const pending = await sendThenSwitch();
    pending.resolve({ data: { id: 's1', room_id: 'r1', user_id: 'u1', username: 'alice', content: 'gold to the moon', created_at: '2026-12-07T10:00:00Z' } });
    await new Promise(r => setTimeout(r, 20));
    expect(screen.queryByText('gold to the moon')).toBeNull();
  });

  it('does not restore the failed draft into the new room', async () => {
    const pending = await sendThenSwitch();
    pending.reject({ response: { data: { detail: 'Slow mode' } } });
    await new Promise(r => setTimeout(r, 20));
    expect((screen.getByRole('textbox', { name: 'Message' }) as HTMLInputElement).value).toBe('');
  });
});

describe("a frame from the previous room's socket is dropped", () => {
  it('does not show a late frame from the socket of the room just left', async () => {
    renderAt('/chat');
    await waitFor(() => expect(opened).toContain('/ws/chat/r1'));
    const old = socketsByPath['/ws/chat/r1']!;
    fireEvent.click(await screen.findByText('Metals'));
    await waitFor(() => expect(opened).toContain('/ws/chat/r2'));
    act(() => old.onmessage?.({
      data: JSON.stringify({
        type: 'message',
        message: { id: 'late', room_id: 'r1', user_id: 'u2', username: 'bob', content: 'from the old room', created_at: '2026-12-07T10:00:00Z' },
      }),
    }));
    await new Promise(r => setTimeout(r, 20));
    expect(screen.queryByText('from the old room')).toBeNull();
  });
});

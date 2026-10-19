/**
 * Chat — real-time community and support chat.
 *
 * Wires to:
 *   GET  /api/chat/rooms           — list chat rooms
 *   GET  /api/chat/rooms/:id/messages — message history
 *   POST /api/chat/rooms/:id/messages — send message
 *   WS   /ws/chat/:room_id          — real-time messages
 */
import { PageShell } from '../components/system/PageShell';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { chatApi } from '../hooks/useApi';
import { useStore, selectUser } from '../store';
import { openAuthenticatedWebSocket } from '../lib/ws';
import { extractApiError } from '../lib/utils';
import { useToast } from '../components/Toast';
import { AlertTriangle, Headphones, Lock, MessagesSquare, RadioTower, Repeat, Zap } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

interface ChatRoom {
  id: string;
  name: string;
  description: string;
  type: 'community' | 'support' | 'private';
  unread_count: number;
  last_message?: string;
  last_message_at?: string;
}

interface ChatMessage {
  id: string;
  room_id: string;
  user_id: string;
  username: string;
  avatar?: string;
  content: string;
  created_at: string;
  edited?: boolean;
}

const ROOM_ICONS: Record<string, LucideIcon> = {
  community: MessagesSquare,
  support:   Headphones,
  private:   Lock,
};

/** The room's kind, drawn at the inherited font size so it tracks data-density. */
const RoomIcon: React.FC<{ type: string }> = ({ type }) => {
  const Icon = ROOM_ICONS[type] ?? MessagesSquare;
  return <Icon size="1em" aria-hidden />;
};

function responseStatus(error: unknown): number | undefined {
  const candidate = error as { response?: { status?: number }; status?: number } | null;
  return candidate?.response?.status ?? candidate?.status;
}

function readErrorMessage(error: unknown, resource: string): string {
  const status = responseStatus(error);
  if (status === 401 || status === 403) return `You do not have access to ${resource}.`;
  if (status === 404) return `This ${resource} could not be found.`;
  return extractApiError(error, `Unable to load ${resource}.`);
}

const ChatPage: React.FC = () => {
  const navigate = useNavigate();
  const user = useStore(selectUser);
  const token = useStore(s => s.token);

  const toast = useToast();
  const [rooms, setRooms]           = useState<ChatRoom[]>([]);
  const [activeRoom, setActiveRoom] = useState<ChatRoom | null>(null);
  const [messages, setMessages]     = useState<ChatMessage[]>([]);
  const [input, setInput]           = useState('');
  const [sending, setSending]       = useState(false);
  const [loadingRooms, setLoadingRooms] = useState(true);
  const [loadingMsgs, setLoadingMsgs]   = useState(false);
  const [roomsError, setRoomsError]     = useState<unknown | null>(null);
  const [messagesError, setMessagesError] = useState<unknown | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const inputRef  = useRef<HTMLInputElement | null>(null);
  const mountedRef = useRef(true);
  const messageRequestRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  // Load rooms. A failed read is not a successful empty room list.
  const loadRooms = useCallback(async () => {
    setLoadingRooms(true);
    setRoomsError(null);
    try {
      const res = await chatApi.rooms();
      if (!mountedRef.current) return;
      const d = res.data as ChatRoom[] | { rooms?: ChatRoom[] };
      const r = Array.isArray(d) ? d : (d.rooms ?? []);
      setRooms(r);
      setActiveRoom(current => current && r.some(room => room.id === current.id) ? current : (r[0] ?? null));
    } catch (error) {
      if (mountedRef.current) setRoomsError(error);
    } finally {
      if (mountedRef.current) setLoadingRooms(false);
    }
  }, []);

  useEffect(() => {
    void loadRooms();
  }, [loadRooms]);

  // Load messages when room changes
  const loadMessages = useCallback(async (roomId: string) => {
    const requestId = ++messageRequestRef.current;
    setLoadingMsgs(true);
    setMessagesError(null);
    setMessages([]);
    try {
      const res = await chatApi.messages(roomId, { limit: 50 });
      if (!mountedRef.current || requestId !== messageRequestRef.current) return;
      const d = res.data as ChatMessage[] | { messages?: ChatMessage[] };
      setMessages(Array.isArray(d) ? d : (d.messages ?? []));
    } catch (error) {
      if (mountedRef.current && requestId === messageRequestRef.current) setMessagesError(error);
    } finally {
      if (mountedRef.current && requestId === messageRequestRef.current) setLoadingMsgs(false);
    }
  }, []);

  useEffect(() => {
    if (!activeRoom) {
      setMessages([]);
      setMessagesError(null);
      return;
    }
    loadMessages(activeRoom.id);
  }, [activeRoom, loadMessages]);

  // Scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // WebSocket for real-time messages
  useEffect(() => {
    if (!activeRoom || !token) return;
    wsRef.current?.close();
    let ws: WebSocket | null = null;
    try {
      ws = openAuthenticatedWebSocket(`/ws/chat/${activeRoom.id}`, token);
      wsRef.current = ws;
      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string) as { type?: string; message?: ChatMessage };
          if (msg.type === 'message' && msg.message) {
            setMessages(prev => [...prev, msg.message!]);
          }
        } catch { /* ignore */ }
      };
    } catch { /* WS unavailable */ }
    return () => { ws?.close(); };
  }, [activeRoom, token]);

  const handleSend = async () => {
    if (!input.trim() || !activeRoom || sending) return;
    const content = input.trim();
    setInput('');
    setSending(true);
    // Optimistic update
    const optimistic: ChatMessage = {
      id: `opt-${Date.now()}`,
      room_id: activeRoom.id,
      user_id: user?.id ?? '',
      username: user?.username ?? user?.email ?? 'You',
      content,
      created_at: new Date().toISOString(),
    };
    setMessages(prev => [...prev, optimistic]);
    try {
      await chatApi.sendMessage(activeRoom.id, content);
    } catch {
      // Remove optimistic message, restore the draft, and tell the user.
      setMessages(prev => prev.filter(m => m.id !== optimistic.id));
      setInput(content);
      toast.error('Message failed to send — check your connection and try again.');
    } finally { setSending(false); inputRef.current?.focus(); }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  };

  const isOwn = (msg: ChatMessage) => msg.user_id === user?.id;

  return (
    <PageShell title="Chat" width="standard">
      {/* Sidebar — room list */}
      <div style={{ width: 260, borderRight: '1px solid var(--border)', display: 'flex', flexDirection: 'column', flexShrink: 0 }}>
        <div style={{ padding: '16px 16px 12px', borderBottom: '1px solid var(--border)' }}>
          <h2 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 }}>Chat</h2>
        </div>
        <div style={{ overflowY: 'auto', flex: 1 }}>
          {loadingRooms && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: 16 }}>Loading rooms…</div>}
          {roomsError !== null && (
            <div role="alert" style={{ padding: 16, color: 'var(--loss)', fontSize: 'var(--fs-body)' }}>
              <div><AlertTriangle size="1em" aria-hidden /> {readErrorMessage(roomsError, 'chat rooms')}</div>
              <button type="button" onClick={() => void loadRooms()} disabled={loadingRooms}
                style={{ marginTop: 10, padding: '6px 10px', background: 'var(--surface-hover)', color: 'var(--text)', border: '1px solid var(--border-strong)', borderRadius: 6, cursor: 'pointer', fontSize: 'var(--fs-body)' }}>
                <Repeat size="1em" aria-hidden /> Retry rooms
              </button>
            </div>
          )}
          {!loadingRooms && !roomsError && rooms.length === 0 && (
            <div style={{ padding: 16, color: 'var(--text-muted)', fontSize: 'var(--fs-body)' }}>No chat rooms available yet.</div>
          )}
          {rooms.map(room => (
            <div
              key={room.id}
              onClick={() => setActiveRoom(room)}
              style={{
                padding: '12px 16px', cursor: 'pointer',
                background: activeRoom?.id === room.id ? 'var(--raised)' : 'transparent',
                borderLeft: `3px solid ${activeRoom?.id === room.id ? 'var(--link)' : 'transparent'}`,
                transition: 'background 0.15s',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                  <span style={{ fontSize: 'var(--fs-value)'}}><RoomIcon type={room.type} /></span>
                  <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{room.name}</span>
                </div>
                {room.unread_count > 0 && (
                  <span style={{ background: 'var(--link)', color: 'var(--accent-ink)', borderRadius: 10, fontSize: 'var(--fs-label)', fontWeight: 700, padding: '1px 6px' }}>
                    {room.unread_count}
                  </span>
                )}
              </div>
              {room.last_message && (
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 3, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {room.last_message}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Main chat area */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>
        {/* Room header */}
        {activeRoom && (
          <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 10 }}>
            <span style={{ fontSize: 'var(--fs-head)'}}><RoomIcon type={activeRoom.type} /></span>
            <div>
              <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>{activeRoom.name}</div>
              {activeRoom.description && (
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{activeRoom.description}</div>
              )}
            </div>
            <div style={{ marginLeft: 'auto', display: 'flex', gap: 8 }}>
              <button onClick={() => navigate('/trade')}
                style={{ background: 'color-mix(in srgb, var(--info) 12%, var(--surface))', border: '1px solid rgb(var(--info-rgb) / 0.35)', borderRadius: 6, color: 'var(--link)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', padding: '5px 12px' }}>
                <Zap size="1em" aria-hidden /> Trade
              </button>
              <button onClick={() => navigate('/signals')}
                style={{ background: 'color-mix(in srgb, var(--ai-model) 12%, var(--surface))', border: '1px solid rgb(var(--ai-model-rgb) / 0.12)', borderRadius: 6, color: 'var(--ai-model)', fontSize: 'var(--fs-body)', fontWeight: 700, cursor: 'pointer', padding: '5px 12px' }}>
                <RadioTower size="1em" aria-hidden /> Signals
              </button>
            </div>
          </div>
        )}

        {/* Messages */}
        <div style={{ flex: 1, overflowY: 'auto', padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 12 }}>
          {loadingMsgs && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', textAlign: 'center' }}>Loading messages…</div>}
          {messagesError !== null && activeRoom && (
            <div role="alert" style={{ color: 'var(--loss)', fontSize: 'var(--fs-body)', textAlign: 'center', marginTop: 40 }}>
              <div><AlertTriangle size="1em" aria-hidden /> {readErrorMessage(messagesError, 'messages')}</div>
              <button type="button" onClick={() => void loadMessages(activeRoom.id)} disabled={loadingMsgs}
                style={{ marginTop: 10, padding: '7px 12px', background: 'var(--surface-hover)', color: 'var(--text)', border: '1px solid var(--border-strong)', borderRadius: 6, cursor: 'pointer', fontSize: 'var(--fs-body)' }}>
                <Repeat size="1em" aria-hidden /> Retry messages
              </button>
            </div>
          )}
          {!loadingMsgs && !messagesError && activeRoom && messages.length === 0 && (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', marginTop: 40 }}>
              No messages yet. Be the first to say something!
            </div>
          )}
          {messages.map(msg => (
            <div key={msg.id} style={{ display: 'flex', flexDirection: isOwn(msg) ? 'row-reverse' : 'row', gap: 10, alignItems: 'flex-end' }}>
              {/* Avatar */}
              <div style={{ width: 32, height: 32, borderRadius: '50%', background: isOwn(msg) ? 'var(--accent-soft)' : 'var(--raised)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)', fontWeight: 700, color: isOwn(msg) ? 'var(--link)' : 'var(--text-dim)', flexShrink: 0 }}>
                {msg.username.charAt(0).toUpperCase()}
              </div>
              <div style={{ maxWidth: '70%' }}>
                {!isOwn(msg) && (
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 3 }}>{msg.username}</div>
                )}
                <div style={{
                  background: isOwn(msg) ? 'var(--accent-soft)' : 'var(--raised)',
                  border: `1px solid ${isOwn(msg) ? '#1e4a7f' : 'var(--border-strong)'}`,
                  borderRadius: isOwn(msg) ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                  padding: '8px 12px', fontSize: 'var(--fs-body)', color: 'var(--text-strong)', lineHeight: 1.5,
                }}>
                  {msg.content}
                </div>
                <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 3, textAlign: isOwn(msg) ? 'right' : 'left' }}>
                  {new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                  {msg.edited && ' (edited)'}
                </div>
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        {/* Input bar */}
        {activeRoom && (
          <div style={{ padding: '12px 20px', borderTop: '1px solid var(--border)', display: 'flex', gap: 10 }}>
            <input
              ref={inputRef}
              aria-label="Message"
              type="text"
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={`Message #${activeRoom.name}…`}
              style={{ flex: 1, background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', outline: 'none', padding: '10px 14px' }}
            />
            <button
              onClick={handleSend}
              disabled={!input.trim() || sending}
              style={{ background: input.trim() ? 'var(--link)' : 'var(--raised)', border: 'none', borderRadius: 10, color: input.trim() ? '#fff' : 'var(--text-faint)', cursor: input.trim() ? 'pointer' : 'not-allowed', fontSize: 'var(--fs-body)', fontWeight: 700, padding: '10px 20px' }}
            >
              {sending ? '…' : 'Send'}
            </button>
          </div>
        )}

        {!activeRoom && !loadingRooms && roomsError !== null && (
          <div role="alert" style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--loss)', padding: 24, textAlign: 'center' }}>
            Chat rooms could not be loaded. Use Retry rooms to try again.
          </div>
        )}
        {!activeRoom && !loadingRooms && roomsError === null && rooms.length === 0 && (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-faint)' }}>
            No chat rooms are available yet.
          </div>
        )}
        {!activeRoom && !loadingRooms && roomsError === null && rooms.length > 0 && (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-faint)' }}>
            Select a room to start chatting
          </div>
        )}
      </div>
    </PageShell>
  );
};

export default ChatPage;

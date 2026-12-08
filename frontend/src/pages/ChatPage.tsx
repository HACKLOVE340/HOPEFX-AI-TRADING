/**
 * Chat — real-time community and support chat.
 *
 * Wires to:
 *   GET  /api/chat/rooms           — list chat rooms
 *   GET  /api/chat/rooms/:id/messages — message history
 *   POST /api/chat/rooms/:id/messages — send message
 *   POST /api/chat/rooms/:id/join    — accept a pending invite
 *   WS   /ws/chat/:room_id          — real-time messages
 *
 * `?room=<id>` opens that room when it is listed (the invite notification
 * links here). A room listed with `invited: true` reads nothing until it is
 * joined: history, the read mark and the socket all answer 404 before then.
 */
import { PageShell } from '../components/system/PageShell';
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { chatApi } from '../hooks/useApi';
import { useStore, selectUser } from '../store';
import { openAuthenticatedWebSocket } from '../lib/ws';
import { useToast } from '../components/Toast';
import { Headphones, Lock, MessagesSquare, RadioTower, Zap } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

interface ChatRoom {
  id: string;
  name: string;
  description: string;
  type: 'community' | 'support' | 'private';
  unread_count: number;
  last_message?: string;
  last_message_at?: string;
  /** A private room the user is invited to and has not joined yet. */
  invited?: boolean;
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
  /** A tombstone: the server keeps the row and blanks its content. */
  deleted?: boolean;
  deleted_by_moderator?: boolean;
  reply_to?: string | null;
}

/** Append, or replace in place when the id is already shown (own echo, tombstone). */
const upsertMessage = (list: ChatMessage[], msg: ChatMessage): ChatMessage[] =>
  list.some(m => m.id === msg.id) ? list.map(m => (m.id === msg.id ? msg : m)) : [...list, msg];

/** The refusal the server gave (too long, slow mode, muted), or a generic line. */
const sendFailure = (err: unknown): string => {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === 'string' && detail
    ? detail
    : 'Message failed to send — check your connection and try again.';
};

/** Closes after which the room socket is not reopened: evicted, room not found, unauthorised. */
const TERMINAL_CLOSE_CODES = new Set([4403, 4404, 4001]);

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

const ChatPage: React.FC = () => {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const requestedRoom = searchParams.get('room');
  const user = useStore(selectUser);
  const token = useStore(s => s.token);

  const toast = useToast();
  // The socket effect must not reconnect when the toast object changes identity.
  const toastRef = useRef(toast);
  toastRef.current = toast;
  const [rooms, setRooms]           = useState<ChatRoom[]>([]);
  const [activeRoom, setActiveRoom] = useState<ChatRoom | null>(null);
  const [messages, setMessages]     = useState<ChatMessage[]>([]);
  const [input, setInput]           = useState('');
  const [sending, setSending]       = useState(false);
  const [loadingRooms, setLoadingRooms] = useState(true);
  const [loadingMsgs, setLoadingMsgs]   = useState(false);
  const [joining, setJoining]           = useState(false);
  /** The room on screen now: a send answered later applies only while it still is. */
  const activeRoomIdRef = useRef<string | null>(null);
  activeRoomIdRef.current = activeRoom?.id ?? null;
  const readable = activeRoom && !activeRoom.invited ? activeRoom : null;
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const inputRef  = useRef<HTMLInputElement | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => { mountedRef.current = false; };
  }, []);

  // Load rooms
  useEffect(() => {
    let mounted = true;
    (async () => {
      setLoadingRooms(true);
      try {
        const res = await chatApi.rooms();
        if (!mounted) return;
        const d = res.data as ChatRoom[] | { rooms?: ChatRoom[] };
        const r = Array.isArray(d) ? d : (d.rooms ?? []);
        setRooms(r);
        // Bind rather than index: r.length > 0 does not narrow r[0] (audit #38).
        // An unlisted ?room= is ignored: the list is what the server lets us reach.
        const firstRoom = r.find(room => room.id === requestedRoom) ?? r[0];
        if (firstRoom) setActiveRoom(firstRoom);
      } catch { if (mounted) setRooms([]); }
      finally { if (mounted) setLoadingRooms(false); }
    })();
    return () => { mounted = false; };
  }, [requestedRoom]);

  // Load messages when room changes
  const loadMessages = useCallback(async (roomId: string) => {
    setLoadingMsgs(true);
    try {
      const res = await chatApi.messages(roomId, { limit: 50 });
      if (!mountedRef.current) return;
      const d = res.data as ChatMessage[] | { messages?: ChatMessage[] };
      setMessages(Array.isArray(d) ? d : (d.messages ?? []));
    } catch { if (mountedRef.current) setMessages([]); }
    finally { if (mountedRef.current) setLoadingMsgs(false); }
  }, []);

  useEffect(() => {
    if (!readable) { setMessages([]); return; }
    loadMessages(readable.id);
    // Opening a room reads it. UnifiedChatPage did this and ChatPage did not,
    // so merging the two kept the unread badge stuck (2026-12-07 consolidation).
    const roomId = readable.id;
    chatApi.markRead(roomId)
      .then(() => {
        if (mountedRef.current) setRooms(prev => prev.map(r => (r.id === roomId ? { ...r, unread_count: 0 } : r)));
      })
      .catch(() => { /* the badge stays; the server count is still right */ });
  }, [readable, loadMessages]);

  // Scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // WebSocket for real-time messages. A dropped socket reconnects with backoff,
  // except after a terminal close: 4403 evicted, 4404 room not found, 4001
  // unauthorised. A failed server-side access check closes with 1013 and
  // reconnects, and the reconnect checks again (second independent review of PR 438).
  useEffect(() => {
    if (!readable || !token) return;
    wsRef.current?.close();
    let ws: WebSocket | null = null;
    let disposed = false;
    let retry: ReturnType<typeof setTimeout> | null = null;
    let attempt = 0;
    const connect = () => {
      if (disposed) return;
      try {
        ws = openAuthenticatedWebSocket(`/ws/chat/${readable.id}`, token);
      } catch { return; /* WS unavailable */ }
      wsRef.current = ws;
      const own = ws;
      own.onmessage = (ev) => {
        // A late frame from the socket of the room just left is not this room's.
        // Compared by socket, not room id: "support" resolves to another id.
        if (wsRef.current !== own) return;
        attempt = 0;
        try {
          const msg = JSON.parse(ev.data as string) as { type?: string; message?: ChatMessage };
          if ((msg.type === 'message' || msg.type === 'message_deleted') && msg.message) {
            setMessages(prev => upsertMessage(prev, msg.message!));
          } else if (msg.type === 'evicted') {
            setMessages([]);
            toastRef.current.error('You no longer have access to this room.');
          }
        } catch { /* ignore */ }
      };
      own.onclose = (ev) => {
        if (disposed || wsRef.current !== own) return;
        if (TERMINAL_CLOSE_CODES.has(ev.code)) return;
        const backoff = Math.min(30_000, 1_000 * 2 ** attempt);
        attempt += 1;
        const jitteredDelay = backoff * (0.8 + Math.random() * 0.4);
        retry = setTimeout(connect, jitteredDelay);
      };
    };
    connect();
    return () => {
      disposed = true;
      if (retry) clearTimeout(retry);
      ws?.close();
    };
  }, [readable, token]);

  const handleJoin = async () => {
    if (!activeRoom?.invited || joining) return;
    const roomId = activeRoom.id;
    setJoining(true);
    try {
      await chatApi.joinRoom(roomId);
      if (!mountedRef.current) return;
      const joined = { ...activeRoom, invited: false };
      setRooms(prev => prev.map(r => (r.id === roomId ? joined : r)));
      if (activeRoomIdRef.current === roomId) setActiveRoom(joined);
    } catch (err) {
      toast.error(sendFailure(err));
    } finally { if (mountedRef.current) setJoining(false); }
  };

  const handleSend = async () => {
    if (!input.trim() || !readable || sending) return;
    const roomId = readable.id;
    const content = input.trim();
    setInput('');
    setSending(true);
    // Optimistic update
    const optimistic: ChatMessage = {
      id: `opt-${Date.now()}`,
      room_id: roomId,
      user_id: user?.id ?? '',
      username: user?.username ?? user?.email ?? 'You',
      content,
      created_at: new Date().toISOString(),
    };
    setMessages(prev => [...prev, optimistic]);
    try {
      const res = await chatApi.sendMessage(roomId, content);
      const saved = (res as { data?: ChatMessage } | undefined)?.data;
      // The live frame may already have delivered this message: keep one copy.
      // After a room switch the list on screen is another room's: leave it alone.
      if (saved?.id && activeRoomIdRef.current === roomId) {
        setMessages(prev => upsertMessage(prev.filter(m => m.id !== optimistic.id), saved));
      }
    } catch (err) {
      // Remove optimistic message, restore the draft, and tell the user why;
      // the draft goes back only into the room it was written for.
      if (activeRoomIdRef.current === roomId) {
        setMessages(prev => prev.filter(m => m.id !== optimistic.id));
        setInput(content);
      }
      toast.error(sendFailure(err));
    } finally { setSending(false); inputRef.current?.focus(); }
  };

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  };

  const isOwn = (msg: ChatMessage) => msg.user_id === user?.id;

  return (
    <PageShell title="Community Rooms" width="standard">
      {/* Sidebar — room list */}
      <div style={{ width: 260, borderRight: '1px solid var(--border)', display: 'flex', flexDirection: 'column', flexShrink: 0 }}>
        <div style={{ padding: '16px 16px 12px', borderBottom: '1px solid var(--border)' }}>
          <h2 style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 }}>Chat</h2>
        </div>
        <div style={{ overflowY: 'auto', flex: 1 }}>
          {loadingRooms && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', padding: 'var(--space-16)' }}>Loading rooms…</div>}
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
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                  <span style={{ fontSize: 'var(--fs-value)'}}><RoomIcon type={room.type} /></span>
                  <span style={{ fontSize: 'var(--fs-body)', fontWeight: 600, color: 'var(--text-strong)' }}>{room.name}</span>
                  {room.invited && (
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Invited</span>
                  )}
                </div>
                {room.unread_count > 0 && (
                  <span style={{ background: 'var(--link)', color: 'var(--accent-ink)', borderRadius: 10, fontSize: 'var(--fs-label)', fontWeight: 700, padding: '1px 6px' }}>
                    {room.unread_count}
                  </span>
                )}
              </div>
              {room.last_message && (
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)', marginTop: 'var(--space-3)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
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
          <div style={{ padding: '14px 20px', borderBottom: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 'var(--space-10)' }}>
            <span style={{ fontSize: 'var(--fs-head)'}}><RoomIcon type={activeRoom.type} /></span>
            <div>
              <div style={{ fontSize: 'var(--fs-value)', fontWeight: 700, color: 'var(--text-strong)' }}>{activeRoom.name}</div>
              {activeRoom.description && (
                <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>{activeRoom.description}</div>
              )}
            </div>
            <div style={{ marginLeft: 'auto', display: 'flex', gap: 'var(--space-8)' }}>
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
        <div style={{ flex: 1, overflowY: 'auto', padding: '16px 20px', display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
          {loadingMsgs && <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', textAlign: 'center' }}>Loading messages…</div>}
          {!loadingMsgs && readable && messages.length === 0 && (
            <div style={{ color: 'var(--text-faint)', fontSize: 'var(--fs-body)', textAlign: 'center', marginTop: 'var(--space-40)' }}>
              No messages yet. Be the first to say something!
            </div>
          )}
          {messages.map(msg => (
            <div key={msg.id} style={{ display: 'flex', flexDirection: isOwn(msg) ? 'row-reverse' : 'row', gap: 'var(--space-10)', alignItems: 'flex-end' }}>
              {/* Avatar */}
              <div style={{ width: 32, height: 32, borderRadius: '50%', background: isOwn(msg) ? 'var(--accent-soft)' : 'var(--raised)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)', fontWeight: 700, color: isOwn(msg) ? 'var(--link)' : 'var(--text-dim)', flexShrink: 0 }}>
                {msg.username.charAt(0).toUpperCase()}
              </div>
              <div style={{ maxWidth: '70%' }}>
                {!isOwn(msg) && (
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-3)' }}>{msg.username}</div>
                )}
                <div style={{
                  background: isOwn(msg) ? 'var(--accent-soft)' : 'var(--raised)',
                  border: `1px solid ${isOwn(msg) ? '#1e4a7f' : 'var(--border-strong)'}`,
                  borderRadius: isOwn(msg) ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                  padding: '8px 12px', fontSize: 'var(--fs-body)', color: 'var(--text-strong)', lineHeight: 1.5,
                }}>
                  {msg.deleted
                    ? <em style={{ color: 'var(--text-muted)' }}>{msg.deleted_by_moderator ? 'Message removed by a moderator' : 'Message deleted'}</em>
                    : msg.content}
                </div>
                <div style={{ fontSize: 'var(--fs-micro)', color: 'var(--text-faint)', marginTop: 'var(--space-3)', textAlign: isOwn(msg) ? 'right' : 'left' }}>
                  {new Date(msg.created_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
                  {msg.edited && ' (edited)'}
                </div>
              </div>
            </div>
          ))}
          <div ref={bottomRef} />
        </div>

        {/* A pending invite: nothing to read until it is accepted */}
        {activeRoom?.invited && (
          <div style={{ padding: '12px 20px', borderTop: '1px solid var(--border)', display: 'flex', alignItems: 'center', gap: 'var(--space-10)' }}>
            <span style={{ flex: 1, fontSize: 'var(--fs-body)', color: 'var(--text-muted)' }}>
              You have been invited to {activeRoom.name}.
            </span>
            <button
              onClick={handleJoin}
              disabled={joining}
              aria-label={`Join ${activeRoom.name}`}
              style={{ background: 'var(--link)', border: 'none', borderRadius: 10, color: 'var(--accent-ink)', cursor: joining ? 'wait' : 'pointer', fontSize: 'var(--fs-body)', fontWeight: 700, padding: '10px 20px' }}
            >
              {joining ? 'Joining…' : 'Join room'}
            </button>
          </div>
        )}

        {/* Input bar */}
        {readable && (
          <div style={{ padding: '12px 20px', borderTop: '1px solid var(--border)', display: 'flex', gap: 'var(--space-10)' }}>
            <input
              ref={inputRef}
              aria-label="Message"
              type="text"
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder={`Message #${readable.name}…`}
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

        {!activeRoom && !loadingRooms && (
          <div style={{ flex: 1, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-faint)' }}>
            Select a room to start chatting
          </div>
        )}
      </div>
    </PageShell>
  );
};

export default ChatPage;

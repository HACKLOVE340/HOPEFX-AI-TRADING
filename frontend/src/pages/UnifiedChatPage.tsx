/**
 * UnifiedChatPage — single chat interface covering ALL chats.
 *
 * Design reference: "Mind" HTML template (warm minimalist aesthetic).
 *
 * This page is the ONE chat surface. It replaces:
 *   - pages/ChatPage.tsx        (community/support chat rooms)
 *   - pages/AIAssistant.tsx     (AI assistant)
 *   - superadmin AIAssistantSection (super admin AI chat)
 *
 * The sidebar lists every conversation — AI Assistant, Community Rooms,
 * Super Admin — in grouped sections. Clicking any entry opens it in the
 * main chat area. No separate pages for different chat types.
 *
 * Backend wiring:
 *   POST /api/chat                    — AI assistant messages (aiAssistantApi)
 *   GET/POST /api/chat/rooms/*        — community room messages (chatApi)
 *   WS   /ws/chat/:room_id            — real-time community messages
 */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useStore, selectUser } from '../store';
import { useToast } from '../components/Toast';
import { chatApi, aiAssistantApi } from '../hooks/useApi';
import { openAuthenticatedWebSocket } from '../lib/ws';
import {
  Plus, Search, MessageSquare, Bot, Shield, Users, Hash,
  Send, Paperclip, Mic, Square, X, ChevronDown, Sparkles,
  PanelLeft, PanelLeftClose, Settings, History, ArrowLeft,
  Brain, MessageCircle, Lock, Cpu,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

// ── Types ──────────────────────────────────────────────────────────────────

type ChatKind = 'assistant' | 'community' | 'superadmin';

interface ChatConversation {
  id: string;
  kind: ChatKind;
  title: string;
  /** Subtitle shown under the title in the sidebar. */
  subtitle?: string;
  icon: LucideIcon;
  unread?: number;
  lastMessage?: string;
  lastAt?: number;
  /** For community rooms: the room type. */
  roomType?: 'community' | 'support' | 'private';
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system' | 'other';
  content: string;
  ts: number;
  senderName?: string;
  avatar?: string;
  servedBy?: string;
  notice?: string;
  failed?: boolean;
}

// ── Style Tokens (Mind design: warm minimalist) ───────────────────────────

const STYLE = `
.unified-chat {
  display: flex;
  height: calc(100vh - var(--header-h, 56px));
  width: 100%;
  overflow: hidden;
  background: var(--bg, #faf9f7);
  color: var(--text, #1a1a1a);
  font-family: inherit;
}
/* ── Sidebar ───────────────────────────────────────── */
.uc-sidebar {
  width: 280px;
  min-width: 280px;
  display: flex;
  flex-direction: column;
  background: var(--sidebar-bg, #f4f1ec);
  border-right: 1px solid var(--border, #e5e2dd);
  transition: margin-left 0.25s ease;
}
.uc-sidebar--collapsed { margin-left: -280px; }
.uc-sidebar-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 16px 12px;
}
.uc-brand {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 700;
  font-size: 16px;
  color: var(--text-strong, #1a1a1a);
}
.uc-brand-icon {
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: linear-gradient(135deg, #d97757, #c2410c);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.uc-sidebar-actions {
  display: flex;
  gap: 4px;
}
.uc-icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border: none;
  background: transparent;
  color: var(--text-muted, #71717a);
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.15s;
}
.uc-icon-btn:hover { background: rgba(0,0,0,0.06); }
.uc-new-chat-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  padding: 10px 12px;
  margin: 0 12px 8px;
  border: 1px solid var(--border, #e5e2dd);
  background: var(--surface, #fff);
  color: var(--text-strong, #1a1a1a);
  border-radius: 8px;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: all 0.15s;
}
.uc-new-chat-btn:hover {
  border-color: #d97757;
  background: #fff8f3;
}
.uc-search-wrap {
  position: relative;
  margin: 0 12px 8px;
}
.uc-search-input {
  width: 100%;
  padding: 8px 12px 8px 32px;
  border: 1px solid var(--border, #e5e2dd);
  border-radius: 8px;
  background: var(--surface, #fff);
  font-size: 13px;
  color: var(--text, #1a1a1a);
  outline: none;
  transition: border-color 0.15s;
}
.uc-search-input:focus { border-color: #d97757; }
.uc-search-icon {
  position: absolute;
  left: 10px;
  top: 50%;
  transform: translateY(-50%);
  color: var(--text-muted, #71717a);
  pointer-events: none;
}
.uc-conv-list {
  flex: 1;
  overflow-y: auto;
  padding: 4px 8px 8px;
}
.uc-conv-group-label {
  font-size: 11px;
  font-weight: 600;
  color: var(--text-muted, #71717a);
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 12px 8px 4px;
}
.uc-conv-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 8px;
  border-radius: 8px;
  cursor: pointer;
  transition: background 0.12s;
  margin-bottom: 1px;
}
.uc-conv-item:hover { background: rgba(0,0,0,0.04); }
.uc-conv-item--active { background: rgba(217,119,87,0.12); }
.uc-conv-icon {
  width: 30px;
  height: 30px;
  border-radius: 7px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 14px;
}
.uc-conv-icon--assistant { background: #fef3e8; color: #c2410c; }
.uc-conv-icon--community { background: #e8f4fe; color: #1d4ed8; }
.uc-conv-icon--superadmin { background: #f0e8fe; color: #6d28d9; }
.uc-conv-info {
  flex: 1;
  min-width: 0;
}
.uc-conv-title {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-strong, #1a1a1a);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.uc-conv-subtitle {
  font-size: 11px;
  color: var(--text-muted, #71717a);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.uc-conv-badge {
  background: #d97757;
  color: #fff;
  font-size: 10px;
  font-weight: 600;
  min-width: 18px;
  height: 18px;
  border-radius: 9px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 0 5px;
  flex-shrink: 0;
}
/* ── Main Chat Area ────────────────────────────────── */
.uc-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  background: var(--bg, #faf9f7);
}
.uc-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 20px;
  border-bottom: 1px solid var(--border, #e5e2dd);
  background: var(--surface, #fff);
}
.uc-topbar-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-strong, #1a1a1a);
}
.uc-topbar-badge {
  font-size: 10px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 4px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.uc-topbar-badge--assistant { background: #fef3e8; color: #c2410c; }
.uc-topbar-badge--community { background: #e8f4fe; color: #1d4ed8; }
.uc-topbar-badge--superadmin { background: #f0e8fe; color: #6d28d9; }
.uc-topbar-actions {
  display: flex;
  gap: 4px;
}
/* ── Welcome Screen ────────────────────────────────── */
.uc-welcome {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 40px 24px;
  overflow-y: auto;
}
.uc-welcome-icon {
  width: 56px;
  height: 56px;
  border-radius: 16px;
  background: linear-gradient(135deg, #d97757, #c2410c);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  margin-bottom: 20px;
}
.uc-welcome-title {
  font-size: 26px;
  font-weight: 700;
  color: var(--text-strong, #1a1a1a);
  margin-bottom: 8px;
  text-align: center;
}
.uc-welcome-sub {
  font-size: 15px;
  color: var(--text-muted, #71717a);
  margin-bottom: 32px;
  text-align: center;
  max-width: 480px;
}
.uc-suggestions {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 12px;
  width: 100%;
  max-width: 720px;
}
.uc-suggestion-card {
  padding: 14px 16px;
  border: 1px solid var(--border, #e5e2dd);
  border-radius: 10px;
  background: var(--surface, #fff);
  cursor: pointer;
  transition: all 0.15s;
  text-align: left;
}
.uc-suggestion-card:hover {
  border-color: #d97757;
  background: #fff8f3;
  transform: translateY(-1px);
}
.uc-suggestion-card-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-strong, #1a1a1a);
  margin-bottom: 2px;
}
.uc-suggestion-card-desc {
  font-size: 12px;
  color: var(--text-muted, #71717a);
}
/* ── Messages ──────────────────────────────────────── */
.uc-messages {
  flex: 1;
  overflow-y: auto;
  padding: 24px 0 8px;
  scroll-behavior: smooth;
}
.uc-message {
  display: flex;
  gap: 12px;
  padding: 8px 24px;
  max-width: 820px;
  margin: 0 auto;
}
.uc-message--user { flex-direction: row-reverse; }
.uc-msg-avatar {
  width: 32px;
  height: 32px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  font-size: 13px;
  font-weight: 600;
}
.uc-msg-avatar--assistant {
  background: linear-gradient(135deg, #d97757, #c2410c);
  color: #fff;
}
.uc-msg-avatar--user {
  background: #e5e2dd;
  color: var(--text-strong, #1a1a1a);
}
.uc-msg-avatar--other {
  background: #e8f4fe;
  color: #1d4ed8;
}
.uc-msg-body {
  max-width: 680px;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.uc-msg-sender {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted, #71717a);
}
.uc-msg-content {
  font-size: 14px;
  line-height: 1.6;
  color: var(--text, #1a1a1a);
  white-space: pre-wrap;
  word-break: break-word;
}
.uc-msg-content strong { font-weight: 700; }
.uc-msg-content code {
  background: rgba(0,0,0,0.06);
  border-radius: 3px;
  padding: 1px 5px;
  font-size: 0.9em;
  font-family: ui-monospace, monospace;
}
.uc-msg-meta {
  font-size: 11px;
  color: var(--text-muted, #a1a1aa);
  margin-top: 2px;
}
.uc-msg-servedby {
  font-size: 10px;
  color: var(--text-muted, #a1a1aa);
  margin-top: 2px;
}
.uc-msg-failed {
  color: #dc2626;
  font-style: italic;
}
/* ── Composer ──────────────────────────────────────── */
.uc-composer {
  padding: 12px 24px 16px;
  border-top: 1px solid var(--border, #e5e2dd);
  background: var(--surface, #fff);
}
.uc-composer-inner {
  max-width: 820px;
  margin: 0 auto;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.uc-composer-row {
  display: flex;
  align-items: flex-end;
  gap: 8px;
  border: 1px solid var(--border, #e5e2dd);
  border-radius: 12px;
  padding: 8px 8px 8px 12px;
  background: var(--bg, #faf9f7);
  transition: border-color 0.15s;
}
.uc-composer-row:focus-within { border-color: #d97757; }
.uc-composer-input {
  flex: 1;
  border: none;
  background: transparent;
  outline: none;
  font-size: 14px;
  line-height: 1.5;
  color: var(--text, #1a1a1a);
  resize: none;
  min-height: 24px;
  max-height: 160px;
  font-family: inherit;
}
.uc-composer-actions {
  display: flex;
  align-items: center;
  gap: 4px;
}
.uc-send-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border: none;
  border-radius: 8px;
  background: #d97757;
  color: #fff;
  cursor: pointer;
  transition: all 0.15s;
}
.uc-send-btn:hover { background: #c2410c; }
.uc-send-btn:disabled { opacity: 0.4; cursor: not-allowed; }
.uc-cancel-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: var(--text-muted, #71717a);
  cursor: pointer;
}
.uc-cancel-btn:hover { background: rgba(0,0,0,0.06); }
.uc-composer-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 4px;
}
.uc-model-menu {
  display: flex;
  align-items: center;
  gap: 4px;
}
.uc-model-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border: none;
  background: transparent;
  color: var(--text-muted, #71717a);
  font-size: 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: background 0.12s;
}
.uc-model-btn:hover { background: rgba(0,0,0,0.04); }
.uc-model-dropdown {
  position: absolute;
  bottom: 100%;
  margin-bottom: 4px;
  background: var(--surface, #fff);
  border: 1px solid var(--border, #e5e2dd);
  border-radius: 8px;
  padding: 4px;
  min-width: 180px;
  box-shadow: 0 4px 16px rgba(0,0,0,0.1);
  z-index: 10;
}
.uc-model-option {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 6px;
  cursor: pointer;
  font-size: 13px;
  color: var(--text, #1a1a1a);
  transition: background 0.12s;
}
.uc-model-option:hover { background: rgba(0,0,0,0.04); }
.uc-model-option--active { background: rgba(217,119,87,0.12); }
.uc-mode-toggle {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border: 1px solid var(--border, #e5e2dd);
  background: var(--surface, #fff);
  color: var(--text-muted, #71717a);
  font-size: 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.12s;
}
.uc-mode-toggle--active {
  border-color: #d97757;
  color: #d97757;
  background: #fff8f3;
}
/* ── Empty State ───────────────────────────────────── */
.uc-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  color: var(--text-muted, #71717a);
  gap: 12px;
}
.uc-empty-icon {
  width: 64px;
  height: 64px;
  border-radius: 16px;
  background: var(--surface, #fff);
  border: 1px solid var(--border, #e5e2dd);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--text-muted, #a1a1aa);
}
/* ── Scrollbar ─────────────────────────────────────── */
.uc-conv-list::-webkit-scrollbar, .uc-messages::-webkit-scrollbar { width: 6px; }
.uc-conv-list::-webkit-scrollbar-thumb, .uc-messages::-webkit-scrollbar-thumb {
  background: rgba(0,0,0,0.12); border-radius: 3px;
}
.uc-conv-list::-webkit-scrollbar-thumb:hover, .uc-messages::-webkit-scrollbar-thumb:hover {
  background: rgba(0,0,0,0.2);
}
/* ── Responsive ─────────────────────────────────────── */
@media (max-width: 768px) {
  .uc-sidebar {
    position: absolute;
    z-index: 20;
    height: 100%;
    box-shadow: 2px 0 12px rgba(0,0,0,0.1);
  }
  .uc-suggestions { grid-template-columns: 1fr; }
  .uc-message { padding: 8px 16px; }
  .uc-composer { padding: 8px 16px 12px; }
}
`;

// ── Suggestion cards per chat kind ───────────────────────────────────────

const ASSISTANT_SUGGESTIONS = [
  { title: 'Account & Positions', desc: 'Check balance, P&L, open positions' },
  { title: 'Trade Signals', desc: 'See the latest model signals' },
  { title: 'Risk Controls', desc: 'How the kill-switch works' },
  { title: 'General Help', desc: 'Write, plan, research, or reason' },
];

const SUPERADMIN_SUGGESTIONS = [
  { title: 'Platform Status', desc: 'System health, services, uptime' },
  { title: 'User Management', desc: 'View users, roles, sessions' },
  { title: 'AI Capabilities', desc: 'Model chain, capabilities, evals' },
  { title: 'Audit Trail', desc: 'Recent actions and events' },
];

const COMMUNITY_SUGGESTIONS = [
  { title: 'Community Room', desc: 'Talk with other traders' },
  { title: 'Support', desc: 'Get help from the support team' },
];

// ── Helper: format time ───────────────────────────────────────────────────

function formatTime(ts: number): string {
  const d = new Date(ts);
  const now = new Date();
  const sameDay = d.toDateString() === now.toDateString();
  if (sameDay) {
    return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }
  return d.toLocaleDateString([], { month: 'short', day: 'numeric' });
}

// ── Helper: render text with bold/code ───────────────────────────────────

function renderText(text: string): React.ReactNode {
  return text.split('\n').map((line, i) => {
    const parts: React.ReactNode[] = [];
    const regex = /(\*\*[^*]+\*\*|`[^`]+`)/g;
    let last = 0;
    let m: RegExpExecArray | null;
    let k = 0;
    while ((m = regex.exec(line)) !== null) {
      if (m.index > last) parts.push(line.slice(last, m.index));
      const tok = m[0];
      if (tok.startsWith('**')) parts.push(<strong key={`b${i}-${k}`}>{tok.slice(2, -2)}</strong>);
      else parts.push(<code key={`c${i}-${k}`}>{tok.slice(1, -1)}</code>);
      last = m.index + tok.length;
      k++;
    }
    if (last < line.length) parts.push(line.slice(last));
    return <React.Fragment key={i}>{parts.length ? parts : line}{i < text.split('\n').length - 1 && <br />}</React.Fragment>;
  });
}

// ── Main Component ────────────────────────────────────────────────────────

const UnifiedChatPage: React.FC = () => {
  const navigate = useNavigate();
  const user = useStore(selectUser);
  const token = useStore(s => s.token);
  const toast = useToast();

  // Sidebar state
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');

  // Conversation list
  const [conversations, setConversations] = useState<ChatConversation[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);

  // Messages for active conversation
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [streaming, setStreaming] = useState(false);

  // Model menu
  const [modelMenuOpen, setModelMenuOpen] = useState(false);
  const [selectedModel, setSelectedModel] = useState<string>('auto');

  // Mode toggle (Chat / Agent)
  const [agentMode, setAgentMode] = useState(false);

  // Community room WebSocket
  const wsRef = useRef<WebSocket | null>(null);

  // Refs
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Inject style
  useEffect(() => {
    const styleEl = document.createElement('style');
    styleEl.textContent = STYLE;
    document.head.appendChild(styleEl);
    return () => { document.head.removeChild(styleEl); };
  }, []);

  // ── Build initial conversation list ──────────────────────────────────
  const buildConversations = useCallback(() => {
    const convs: ChatConversation[] = [
      {
        id: 'assistant-main',
        kind: 'assistant',
        title: 'AI Assistant',
        subtitle: 'Conversational assistant',
        icon: Sparkles,
      },
    ];

    // Add super admin conversation if user is super admin
    if (user?.role === 'superadmin' || user?.role === 'admin') {
      convs.push({
        id: 'superadmin-main',
        kind: 'superadmin',
        title: 'Super Admin',
        subtitle: 'Platform administration',
        icon: Shield,
      });
    }

    // Community rooms would be loaded from API
    return convs;
  }, [user]);

  // ── Load conversations ───────────────────────────────────────────────
  useEffect(() => {
    const convs = buildConversations();
    setConversations(convs);

    // Load community rooms
    if (token) {
      interface RoomRes { data?: { rooms?: Array<{ id: string; name: string; description?: string; type: string; unread_count?: number; last_message?: string; last_message_at?: string }> } }
      chatApi.rooms().then((res: RoomRes) => {
        const rooms = res.data?.rooms || [];
        const roomConvs: ChatConversation[] = rooms.map((r) => ({
          id: `room-${r.id}`,
          kind: 'community',
          title: r.name,
          subtitle: r.description || (r.type === 'support' ? 'Support' : r.type === 'community' ? 'Community' : 'Private'),
          icon: r.type === 'support' ? MessageCircle : Hash,
          unread: r.unread_count,
          lastMessage: r.last_message,
          lastAt: r.last_message_at ? new Date(r.last_message_at).getTime() : undefined,
          roomType: r.type as 'community' | 'support' | 'private',
        }));
        setConversations((prev) => [...prev, ...roomConvs]);
      }).catch(() => { /* community rooms optional */ });
    }
  }, [token, buildConversations]);

  // ── Filter conversations by search ───────────────────────────────────
  const filteredConversations = useMemo(() => {
    if (!searchQuery.trim()) return conversations;
    const q = searchQuery.toLowerCase();
    return conversations.filter(
      c => c.title.toLowerCase().includes(q) || (c.subtitle?.toLowerCase().includes(q) ?? false)
    );
  }, [conversations, searchQuery]);

  // ── Group conversations by kind ───────────────────────────────────────
  const groupedConvs = useMemo(() => {
    const groups: Record<string, ChatConversation[]> = {};
    for (const c of filteredConversations) {
      if (!groups[c.kind]) groups[c.kind] = [];
      const arr = groups[c.kind];
      if (arr) arr.push(c);
    }
    return groups;
  }, [filteredConversations]);

  const groupLabels: Record<string, string> = {
    assistant: 'AI Assistant',
    superadmin: 'Super Admin',
    community: 'Community',
  };

  // ── Get active conversation ──────────────────────────────────────────
  const activeConv = useMemo(() => {
    return conversations.find(c => c.id === activeConvId) || null;
  }, [conversations, activeConvId]);

  // ── Load messages when conversation changes ──────────────────────────
  useEffect(() => {
    if (!activeConv) {
      setMessages([]);
      return;
    }

    // Close any existing WebSocket
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }

    if (activeConv.kind === 'community') {
      // Load community room messages
      const roomId = activeConv.id.replace('room-', '');
      interface MsgRes { data?: { messages?: Array<{ id: string; user_id: string; username: string; content: string; created_at: string }> } }
      chatApi.messages(roomId, { limit: 50 }).then((res: MsgRes) => {
        const msgs = res.data?.messages || [];
        setMessages(msgs.map(m => ({
          id: m.id,
          role: 'other',
          content: m.content,
          ts: new Date(m.created_at).getTime(),
          senderName: m.username,
        })));
      }).catch(() => setMessages([]));

      // Connect WebSocket for real-time
      if (token) {
        const ws = openAuthenticatedWebSocket(`/ws/chat/${roomId}`, token);
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            setMessages((prev) => [...prev, {
              id: msg.id,
              role: 'other',
              content: msg.content,
              ts: new Date(msg.created_at).getTime(),
              senderName: msg.username,
            }]);
          } catch { /* ignore malformed */ }
        };
        wsRef.current = ws;
      }
    } else if (activeConv.kind === 'assistant') {
      // AI assistant — intro message
      setMessages([{
        id: 'intro',
        role: 'assistant',
        content: '**HOPEFX AI Assistant.** Ask me anything: general knowledge, writing, planning, research, software, business, your account, open positions, live signals, markets, risk controls, or how to use any part of the platform.',
        ts: Date.now(),
        servedBy: 'AI Core',
      }]);
    } else if (activeConv.kind === 'superadmin') {
      // Super admin assistant
      setMessages([{
        id: 'intro-sa',
        role: 'assistant',
        content: '**Super Admin Assistant.** You have administrative access. Ask about platform status, users, AI capabilities, audit trail, trading engine, or any platform operation.',
        ts: Date.now(),
        servedBy: 'AI Core · Super Admin',
      }]);
    }
  }, [activeConvId, activeConv, token]);

  // ── Auto-scroll to bottom ────────────────────────────────────────────
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  // ── Auto-resize textarea ─────────────────────────────────────────────
  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 160) + 'px';
  }, [input]);

  // ── New chat ─────────────────────────────────────────────────────────
  const handleNewChat = () => {
    // Create a new AI assistant conversation
    const newId = `assistant-${Date.now()}`;
    const newConv: ChatConversation = {
      id: newId,
      kind: 'assistant',
      title: 'New Chat',
      subtitle: 'Just now',
      icon: Sparkles,
    };
    setConversations((prev) => [newConv, ...prev]);
    setActiveConvId(newId);
    setMessages([{
      id: 'intro-new',
      role: 'assistant',
      content: '**HOPEFX AI Assistant.** Ask me anything: general knowledge, writing, planning, research, software, business, your account, open positions, live signals, markets, risk controls, or how to use any part of the platform.',
      ts: Date.now(),
      servedBy: 'AI Core',
    }]);
  };

  // ── Select conversation ──────────────────────────────────────────────
  const handleSelectConv = (conv: ChatConversation) => {
    setActiveConvId(conv.id);
    // Mark as read
    if (conv.unread) {
      setConversations((prev) => prev.map(c => c.id === conv.id ? { ...c, unread: 0 } : c));
      if (conv.kind === 'community') {
        chatApi.markRead(conv.id.replace('room-', '')).catch(() => {});
      }
    }
  };

  // ── Send message ─────────────────────────────────────────────────────
  const handleSend = async () => {
    const text = input.trim();
    if (!text || sending) return;

    const userMsg: ChatMessage = {
      id: `u-${Date.now()}`,
      role: 'user',
      content: text,
      ts: Date.now(),
    };

    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setSending(true);

    try {
      if (activeConv?.kind === 'community') {
        // Community room message
        const roomId = activeConv.id.replace('room-', '');
        await chatApi.sendMessage(roomId, text);
        // Real-time update comes via WebSocket; also optimistically add
      } else {
        // AI assistant (or super admin assistant)
        const sessionId = activeConv?.kind === 'superadmin' ? 'superadmin-chat' : activeConv?.id || 'assistant-main';
        const res = await aiAssistantApi.send(text, sessionId);

        const reply = res.data?.reply || res.data?.response || '';
        const servedBy = res.data?.served_by || res.data?.provider || undefined;

        setMessages((prev) => [...prev, {
          id: `a-${Date.now()}`,
          role: 'assistant',
          content: reply || '(No response)',
          ts: Date.now(),
          servedBy,
        }]);
      }
    } catch (err) {
      const errMsg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || 'Failed to send message';
      setMessages((prev) => [...prev, {
        id: `e-${Date.now()}`,
        role: 'assistant',
        content: errMsg,
        ts: Date.now(),
        failed: true,
      }]);
      toast.error(errMsg);
    } finally {
      setSending(false);
    }
  };

  // ── Key handler: Enter to send ───────────────────────────────────────
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  // ── Model options ────────────────────────────────────────────────────
  const MODEL_OPTIONS = [
    { id: 'auto', label: 'Auto' },
    { id: 'hosted', label: 'Hosted Model' },
    { id: 'ollama', label: 'Local Ollama' },
  ];

  // ── Render ───────────────────────────────────────────────────────────
  return (
    <div className="unified-chat">
      {/* ── Sidebar ─────────────────────────────────────── */}
      <aside className={`uc-sidebar ${sidebarCollapsed ? 'uc-sidebar--collapsed' : ''}`}>
        <div className="uc-sidebar-header">
          <div className="uc-brand">
            <div className="uc-brand-icon"><Brain size={16} /></div>
            HOPEFX Mind
          </div>
          <div className="uc-sidebar-actions">
            <button className="uc-icon-btn" onClick={() => setSidebarCollapsed(!sidebarCollapsed)} title="Collapse sidebar">
              <PanelLeftClose size={18} />
            </button>
          </div>
        </div>

        <button className="uc-new-chat-btn" onClick={handleNewChat}>
          <Plus size={16} />
          New Chat
        </button>

        <div className="uc-search-wrap">
          <Search size={14} className="uc-search-icon" />
          <input
            type="text"
            className="uc-search-input"
            placeholder="Search conversations..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>

        <div className="uc-conv-list">
          {Object.entries(groupedConvs).map(([kind, convs]) => (
            <div key={kind}>
              <div className="uc-conv-group-label">{groupLabels[kind] || kind}</div>
              {convs.map((conv) => {
                const Icon = conv.icon;
                const isActive = conv.id === activeConvId;
                return (
                  <div
                    key={conv.id}
                    className={`uc-conv-item ${isActive ? 'uc-conv-item--active' : ''}`}
                    onClick={() => handleSelectConv(conv)}
                  >
                    <div className={`uc-conv-icon uc-conv-icon--${conv.kind}`}>
                      <Icon size={14} />
                    </div>
                    <div className="uc-conv-info">
                      <div className="uc-conv-title">{conv.title}</div>
                      {conv.subtitle && <div className="uc-conv-subtitle">{conv.subtitle}</div>}
                    </div>
                    {conv.unread ? <span className="uc-conv-badge">{conv.unread}</span> : null}
                  </div>
                );
              })}
            </div>
          ))}
          {filteredConversations.length === 0 && (
            <div style={{ padding: '20px 8px', textAlign: 'center', color: 'var(--text-muted)', fontSize: 13 }}>
              No conversations found
            </div>
          )}
        </div>
      </aside>

      {/* ── Main Chat Area ─────────────────────────────── */}
      <main className="uc-main">
        {activeConv ? (
          <>
            {/* Top bar */}
            <div className="uc-topbar">
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                {sidebarCollapsed && (
                  <button className="uc-icon-btn" onClick={() => setSidebarCollapsed(false)} title="Expand sidebar">
                    <PanelLeft size={18} />
                  </button>
                )}
                <div className="uc-topbar-title">
                  {activeConv.title}
                  <span className={`uc-topbar-badge uc-topbar-badge--${activeConv.kind}`}>
                    {activeConv.kind}
                  </span>
                </div>
              </div>
              <div className="uc-topbar-actions">
                <button className="uc-icon-btn" title="Settings">
                  <Settings size={18} />
                </button>
              </div>
            </div>

            {/* Messages */}
            <div className="uc-messages">
              {messages.map((msg) => (
                <div key={msg.id} className={`uc-message ${msg.role === 'user' ? 'uc-message--user' : ''}`}>
                  <div className={`uc-msg-avatar uc-msg-avatar--${msg.role === 'assistant' ? 'assistant' : msg.role === 'user' ? 'user' : 'other'}`}>
                    {msg.role === 'assistant' ? <Bot size={16} /> : msg.role === 'user' ? <Users size={16} /> : <Users size={16} />}
                  </div>
                  <div className="uc-msg-body">
                    {msg.senderName && msg.role === 'other' && (
                      <div className="uc-msg-sender">{msg.senderName}</div>
                    )}
                    {msg.role === 'assistant' && !msg.senderName && (
                      <div className="uc-msg-sender">
                        {activeConv.kind === 'superadmin' ? 'Super Admin Assistant' : 'AI Assistant'}
                      </div>
                    )}
                    <div className={`uc-msg-content ${msg.failed ? 'uc-msg-failed' : ''}`}>
                      {renderText(msg.content)}
                    </div>
                    <div className="uc-msg-meta">{formatTime(msg.ts)}</div>
                    {msg.servedBy && (
                      <div className="uc-msg-servedby">via {msg.servedBy}</div>
                    )}
                  </div>
                </div>
              ))}
              <div ref={bottomRef} />
            </div>

            {/* Composer */}
            <div className="uc-composer">
              <div className="uc-composer-inner">
                <div className="uc-composer-row">
                  <textarea
                    ref={textareaRef}
                    className="uc-composer-input"
                    placeholder={activeConv.kind === 'assistant' ? 'Ask anything — general questions, platform, account, markets, code…' : activeConv.kind === 'superadmin' ? 'Ask about platform operations, users, AI capabilities, audit…' : 'Type a message…'}
                    value={input}
                    onChange={(e) => setInput(e.target.value)}
                    onKeyDown={handleKeyDown}
                    rows={1}
                  />
                  <div className="uc-composer-actions">
                    <button className="uc-icon-btn" title="Attach" disabled>
                      <Paperclip size={18} />
                    </button>
                    {streaming ? (
                      <button className="uc-cancel-btn" onClick={() => { setStreaming(false); setSending(false); }} title="Stop">
                        <Square size={16} />
                      </button>
                    ) : (
                      <button className="uc-send-btn" onClick={handleSend} disabled={!input.trim() || sending} title="Send">
                        <Send size={16} />
                      </button>
                    )}
                  </div>
                </div>
                {activeConv.kind !== 'community' && (
                  <div className="uc-composer-bar">
                    <div className="uc-model-menu" style={{ position: 'relative' }}>
                      <button className="uc-model-btn" onClick={() => setModelMenuOpen(!modelMenuOpen)}>
                        <Cpu size={14} />
                        {MODEL_OPTIONS.find(m => m.id === selectedModel)?.label || 'Auto'}
                        <ChevronDown size={12} />
                      </button>
                      {modelMenuOpen && (
                        <div className="uc-model-dropdown">
                          {MODEL_OPTIONS.map((opt) => (
                            <div
                              key={opt.id}
                              className={`uc-model-option ${opt.id === selectedModel ? 'uc-model-option--active' : ''}`}
                              onClick={() => { setSelectedModel(opt.id); setModelMenuOpen(false); }}
                            >
                              {opt.label}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                    <button
                      className={`uc-mode-toggle ${agentMode ? 'uc-mode-toggle--active' : ''}`}
                      onClick={() => setAgentMode(!agentMode)}
                    >
                      {agentMode ? 'Agent Mode' : 'Chat Mode'}
                    </button>
                  </div>
                )}
              </div>
            </div>
          </>
        ) : (
          /* Welcome screen */
          <div className="uc-welcome">
            <div className="uc-welcome-icon">
              <Sparkles size={28} />
            </div>
            <h1 className="uc-welcome-title">HOPEFX Mind</h1>
            <p className="uc-welcome-sub">
              A unified chat for everything — AI assistance, community, and platform administration.
              Pick a conversation from the sidebar or start a new chat.
            </p>
            <div className="uc-suggestions">
              {ASSISTANT_SUGGESTIONS.map((s) => (
                <div key={s.title} className="uc-suggestion-card" onClick={() => {
                  setActiveConvId('assistant-main');
                  setInput(s.title);
                }}>
                  <div className="uc-suggestion-card-title">{s.title}</div>
                  <div className="uc-suggestion-card-desc">{s.desc}</div>
                </div>
              ))}
              {(user?.role === 'superadmin' || user?.role === 'admin') && SUPERADMIN_SUGGESTIONS.map((s) => (
                <div key={`sa-${s.title}`} className="uc-suggestion-card" onClick={() => {
                  setActiveConvId('superadmin-main');
                  setInput(s.title);
                }}>
                  <div className="uc-suggestion-card-title">{s.title}</div>
                  <div className="uc-suggestion-card-desc">{s.desc}</div>
                </div>
              ))}
              {COMMUNITY_SUGGESTIONS.map((s) => (
                <div key={`c-${s.title}`} className="uc-suggestion-card" onClick={() => {
                  const roomConv = conversations.find(c => c.kind === 'community');
                  if (roomConv) setActiveConvId(roomConv.id);
                }}>
                  <div className="uc-suggestion-card-title">{s.title}</div>
                  <div className="uc-suggestion-card-desc">{s.desc}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </main>
    </div>
  );
};

export default UnifiedChatPage;

/**
 * UnifiedChatPage — the ONE chat interface for the entire platform.
 *
 * Design: "Mind" warm minimalist template.
 *
 * This single page replaces all separate chat and admin pages:
 *   - AI Assistant chats (general users)
 *   - Super Admin panels (Overview, Users, ML/AI, Audit, Security, Trading,
 *     Financial, Feature Flags, Logs, and more) — each opens as a panel
 *     inside the chat area
 *   - Community / Support chat rooms
 *
 * Everything is reachable from the sidebar. No separate routes.
 *
 * Backend wiring:
 *   POST /api/chat                    — AI assistant messages
 *   GET/POST /api/chat/rooms/*        — community room messages
 *   WS   /ws/chat/:room_id            — real-time community messages
 *   GET  /api/superadmin/*            — all super admin panel data
 */
import React, {
  useCallback, useEffect, useMemo, useRef, useState,
} from 'react';
import { useNavigate } from 'react-router-dom';
import { useStore, selectUser } from '../store';
import { useToast } from '../components/Toast';
import { chatApi, aiAssistantApi, superadminApi } from '../hooks/useApi';
import { openAuthenticatedWebSocket } from '../lib/ws';
import { PageShell } from '../components/system/PageShell';
import {
  Plus, Search, Bot, Shield, Users, Hash, Send, Square,
  ChevronDown, ChevronRight, Sparkles, PanelLeft, PanelLeftClose,
  Settings, Brain, MessageCircle, Activity, ScrollText,
  ShieldCheck, Cpu, Coins, Boxes, Gauge, Bell, FileText,
  Lock, Unlock, HeartPulse, SatelliteDish, Network, Layers3,
  History, TrendingUp, AlertTriangle, CheckCircle2, Clock,
  Server, KeyRound, Filter, Download, RefreshCw, X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

// ── Types ──────────────────────────────────────────────────────────────────

type PanelKind =
  | 'assistant'
  | 'community'
  | 'overview'
  | 'users'
  | 'ml-ai'
  | 'audit'
  | 'security'
  | 'trading'
  | 'financial'
  | 'feature-flags'
  | 'logs'
  | 'platform'
  | 'reliability';

interface SidebarEntry {
  id: string;
  kind: PanelKind;
  title: string;
  subtitle?: string;
  icon: LucideIcon;
  unread?: number;
  lastMessage?: string;
  lastAt?: number;
  /** Admin roles allowed to see this entry. */
  adminOnly?: boolean;
  superAdminOnly?: boolean;
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system' | 'other';
  content: string;
  ts: number;
  senderName?: string;
  servedBy?: string;
  notice?: string;
  failed?: boolean;
}

interface PanelData {
  [key: string]: unknown;
}

// ── Style (Mind: warm minimalist) ────────────────────────────────────────

const STYLE = `
.uc { display:flex; height:calc(100vh - var(--header-h)); width:100%; overflow:hidden;
  background:var(--bg); color:var(--text); font-family:inherit; }
/* Sidebar */
.uc-sidebar { width:290px; min-width:290px; display:flex; flex-direction:column;
  background:var(--sidebar-bg); border-right:1px solid var(--border);
  transition:margin-left .25s ease; }
.uc-sidebar--collapsed { margin-left:-290px; }
.uc-sb-header { display:flex; align-items:center; justify-content:space-between; padding:14px 16px 10px; }
.uc-brand { display:flex; align-items:center; gap:8px; font-weight:700; font-size:16px; color:var(--text-strong); }
.uc-brand-icon { width:28px; height:28px; border-radius:8px;
  background:var(--accent); color:var(--on-accent);
  display:flex; align-items:center; justify-content:center; flex-shrink:0; }
.uc-sb-actions { display:flex; gap:2px; }
.uc-icon-btn { display:flex; align-items:center; justify-content:center; width:32px; height:32px;
  border:none; background:transparent; color:var(--text-muted); border-radius:6px;
  cursor:pointer; transition:background .15s; }
.uc-icon-btn:hover { background:rgba(0,0,0,.06); }
.uc-new-btn { display:flex; align-items:center; gap:8px; width:100%; padding:10px 12px; margin:0 12px 8px;
  border:1px solid var(--border); background:var(--surface); color:var(--text-strong);
  border-radius:8px; font-size:14px; font-weight:500; cursor:pointer; transition:all .15s; }
.uc-new-btn:hover { border-color:var(--accent); background:var(--accent-soft); }
.uc-search-wrap { position:relative; margin:0 12px 8px; }
.uc-search-input { width:100%; padding:8px 12px 8px 32px; border:1px solid var(--border);
  border-radius:8px; background:var(--surface); font-size:13px; color:var(--text);
  outline:none; transition:border-color .15s; }
.uc-search-input:focus { border-color:var(--accent); }
.uc-search-icon { position:absolute; left:10px; top:50%; transform:translateY(-50%);
  color:var(--text-muted); pointer-events:none; }
.uc-conv-list { flex:1; overflow-y:auto; padding:4px 8px 8px; }
.uc-group-label { font-size:11px; font-weight:600; color:var(--text-muted);
  text-transform:uppercase; letter-spacing:.05em; padding:12px 8px 4px; }
.uc-conv-item { display:flex; align-items:center; gap:10px; padding:7px 8px; border-radius:8px;
  cursor:pointer; transition:background .12s; margin-bottom:1px; }
.uc-conv-item:hover { background:rgba(0,0,0,.04); }
.uc-conv-item--active { background:rgba(217,119,87,.12); }
.uc-conv-icon { width:30px; height:30px; border-radius:7px; display:flex; align-items:center;
  justify-content:center; flex-shrink:0; font-size:14px; }
.ic-assistant { background:var(--accent-soft); color:var(--accent); }
.ic-community { background:rgb(var(--info-rgb) / .1); color:var(--info); }
.ic-admin { background:rgb(var(--ai-model-rgb) / .12); color:var(--ai-model); }
.ic-security { background:rgb(var(--warn-rgb) / .14); color:var(--warn-ink); }
.ic-finance { background:rgb(var(--gain-rgb) / .05); color:var(--gain); }
.ic-system { background:var(--raised); color:var(--text-dim); }
.uc-conv-info { flex:1; min-width:0; }
.uc-conv-title { font-size:13px; font-weight:500; color:var(--text-strong);
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.uc-conv-sub { font-size:11px; color:var(--text-muted);
  white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.uc-badge { background:var(--accent); color:var(--on-accent); font-size:10px; font-weight:600; min-width:18px;
  height:18px; border-radius:9px; display:flex; align-items:center; justify-content:center;
  padding:0 5px; flex-shrink:0; }
/* Main area */
.uc-main { flex:1; display:flex; flex-direction:column; min-width:0; background:var(--bg); }
.uc-topbar { display:flex; align-items:center; justify-content:space-between; padding:12px 20px;
  border-bottom:1px solid var(--border); background:var(--surface); }
.uc-topbar-title { display:flex; align-items:center; gap:8px; font-size:14px; font-weight:600; color:var(--text-strong); }
.uc-topbar-badge { font-size:10px; font-weight:600; padding:2px 8px; border-radius:4px;
  text-transform:uppercase; letter-spacing:.04em; }
.b-assistant { background:var(--accent-soft); color:var(--accent); }
.b-community { background:rgb(var(--info-rgb) / .1); color:var(--info); }
.b-admin { background:rgb(var(--ai-model-rgb) / .12); color:var(--ai-model); }
.b-security { background:rgb(var(--warn-rgb) / .14); color:var(--warn-ink); }
.b-finance { background:rgb(var(--gain-rgb) / .05); color:var(--gain); }
.b-system { background:var(--raised); color:var(--text-dim); }
.uc-topbar-actions { display:flex; gap:4px; align-items:center; }
/* Welcome */
.uc-welcome { flex:1; display:flex; flex-direction:column; align-items:center; justify-content:center;
  padding:40px 24px; overflow-y:auto; }
.uc-welcome-icon { width:56px; height:56px; border-radius:16px;
  background:var(--accent); color:var(--on-accent); display:flex;
  align-items:center; justify-content:center; margin-bottom:20px; }
.uc-welcome-title { font-size:26px; font-weight:700; color:var(--text-strong);
  margin-bottom:8px; text-align:center; }
.uc-welcome-sub { font-size:15px; color:var(--text-muted); margin-bottom:32px;
  text-align:center; max-width:520px; }
.uc-sugg { display:grid; grid-template-columns:repeat(auto-fill,minmax(240px,1fr)); gap:12px;
  width:100%; max-width:760px; }
.uc-sugg-card { padding:14px 16px; border:1px solid var(--border); border-radius:10px;
  background:var(--surface); cursor:pointer; transition:all .15s; text-align:left; }
.uc-sugg-card:hover { border-color:var(--accent); background:var(--accent-soft); transform:translateY(-1px); }
.uc-sugg-t { font-size:13px; font-weight:600; color:var(--text-strong); margin-bottom:2px; }
.uc-sugg-d { font-size:12px; color:var(--text-muted); }
/* Messages */
.uc-messages { flex:1; overflow-y:auto; padding:24px 0 8px; scroll-behavior:smooth; }
.uc-msg { display:flex; gap:12px; padding:8px 24px; max-width:820px; margin:0 auto; }
.uc-msg--user { flex-direction:row-reverse; }
.uc-msg-avatar { width:32px; height:32px; border-radius:8px; display:flex; align-items:center;
  justify-content:center; flex-shrink:0; font-size:13px; font-weight:600; }
.av-assistant { background:var(--accent); color:var(--on-accent); }
.av-user { background:var(--border); color:var(--text-strong); }
.av-other { background:rgb(var(--info-rgb) / .1); color:var(--info); }
.uc-msg-body { max-width:680px; display:flex; flex-direction:column; gap:2px; }
.uc-msg-sender { font-size:12px; font-weight:600; color:var(--text-muted); }
.uc-msg-content { font-size:14px; line-height:1.6; color:var(--text);
  white-space:pre-wrap; word-break:break-word; }
.uc-msg-content strong { font-weight:700; }
.uc-msg-content code { background:rgba(0,0,0,.06); border-radius:3px; padding:1px 5px;
  font-size:.9em; font-family:ui-monospace,monospace; }
.uc-msg-meta { font-size:11px; color:var(--text-muted); margin-top:2px; }
.uc-msg-failed { color:var(--loss); font-style:italic; }
/* Composer */
.uc-composer { padding:12px 24px 16px; border-top:1px solid var(--border); background:var(--surface); }
.uc-composer-inner { max-width:820px; margin:0 auto; display:flex; flex-direction:column; gap:8px; }
.uc-composer-row { display:flex; align-items:flex-end; gap:8px; border:1px solid var(--border);
  border-radius:12px; padding:8px 8px 8px 12px; background:var(--bg); transition:border-color .15s; }
.uc-composer-row:focus-within { border-color:var(--accent); }
.uc-composer-input { flex:1; border:none; background:transparent; outline:none; font-size:14px;
  line-height:1.5; color:var(--text); resize:none; min-height:24px; max-height:160px; font-family:inherit; }
.uc-composer-actions { display:flex; align-items:center; gap:4px; }
.uc-send-btn { display:flex; align-items:center; justify-content:center; width:34px; height:34px;
  border:none; border-radius:8px; background:var(--accent); color:var(--on-accent); cursor:pointer; transition:all .15s; }
.uc-send-btn:hover { filter:brightness(1.1); }
.uc-send-btn:disabled { opacity:.4; cursor:not-allowed; }
.uc-cancel-btn { display:flex; align-items:center; justify-content:center; width:34px; height:34px;
  border:none; border-radius:8px; background:transparent; color:var(--text-muted); cursor:pointer; }
.uc-cancel-btn:hover { background:rgba(0,0,0,.06); }
.uc-composer-bar { display:flex; align-items:center; justify-content:space-between; padding:0 4px; }
.uc-model-menu { display:flex; align-items:center; gap:4px; position:relative; }
.uc-model-btn { display:flex; align-items:center; gap:4px; padding:4px 10px; border:none;
  background:transparent; color:var(--text-muted); font-size:12px; border-radius:6px;
  cursor:pointer; transition:background .12s; }
.uc-model-btn:hover { background:rgba(0,0,0,.04); }
.uc-model-dropdown { position:absolute; bottom:100%; margin-bottom:4px; background:var(--surface);
  border:1px solid var(--border); border-radius:8px; padding:4px; min-width:180px;
  box-shadow:0 4px 16px rgba(0,0,0,.1); z-index:10; }
.uc-model-opt { display:flex; align-items:center; gap:8px; padding:8px 10px; border-radius:6px;
  cursor:pointer; font-size:13px; color:var(--text); transition:background .12s; }
.uc-model-opt:hover { background:rgba(0,0,0,.04); }
.uc-model-opt--active { background:rgba(217,119,87,.12); }
.uc-mode-toggle { display:flex; align-items:center; gap:4px; padding:4px 10px; border:1px solid var(--border);
  background:var(--surface); color:var(--text-muted); font-size:12px; border-radius:6px;
  cursor:pointer; transition:all .12s; }
.uc-mode-toggle--active { border-color:var(--accent); color:var(--accent); background:var(--accent-soft); }
/* Panel (super admin sections) */
.uc-panel { flex:1; overflow-y:auto; padding:20px 24px; }
.uc-panel-inner { max-width:960px; margin:0 auto; }
.uc-panel-section { margin-bottom:24px; }
.uc-panel-card { border:1px solid var(--border); border-radius:12px; background:var(--surface);
  padding:16px; }
.uc-panel-card-header { display:flex; align-items:center; justify-content:space-between; margin-bottom:12px; }
.uc-panel-card-title { font-size:14px; font-weight:600; color:var(--text-strong);
  display:flex; align-items:center; gap:8px; }
.uc-panel-card-actions { display:flex; gap:4px; }
.uc-kpi-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(180px,1fr)); gap:12px; }
.uc-kpi { border:1px solid var(--border); border-radius:10px; padding:14px; background:var(--surface); }
.uc-kpi-label { font-size:11px; font-weight:600; color:var(--text-muted); text-transform:uppercase;
  letter-spacing:.04em; margin-bottom:4px; }
.uc-kpi-value { font-size:22px; font-weight:700; color:var(--text-strong); }
.uc-kpi-sub { font-size:11px; color:var(--text-muted); margin-top:2px; }
.uc-table { width:100%; border-collapse:collapse; font-size:13px; }
.uc-table th { text-align:left; padding:8px 10px; border-bottom:1px solid var(--border);
  font-weight:600; color:var(--text-muted); font-size:12px; text-transform:uppercase; letter-spacing:.03em; }
.uc-table td { padding:8px 10px; border-bottom:1px solid var(--border); color:var(--text); }
.uc-table tr:hover td { background:rgba(0,0,0,.02); }
.uc-badge-pill { display:inline-flex; align-items:center; gap:4px; font-size:11px; font-weight:600;
  padding:2px 8px; border-radius:4px; }
/* These five pills were a fixed light palette — pale grounds with dark inks —
   painted unconditionally, so on the dark theme they were light chips on a dark
   page with inks chosen for a ground that was no longer there. A pill is a role
   with a tinted ground, so the ground is a mix of the role hue and the current
   surface, and the ink is the role itself. */
.pill-green { background:color-mix(in srgb, var(--gain) 10%, var(--surface)); color:var(--gain); }
.pill-red { background:color-mix(in srgb, var(--loss) 10%, var(--surface)); color:var(--loss); }
.pill-yellow { background:color-mix(in srgb, var(--warn) 13%, var(--surface)); color:var(--warn); }
.pill-blue { background:color-mix(in srgb, var(--link) 13%, var(--surface)); color:var(--link); }
.pill-gray { background:var(--surface-hover); color:var(--text-muted); }
.uc-row { display:flex; align-items:center; justify-content:space-between; padding:10px 0;
  border-bottom:1px solid var(--border); }
.uc-row:last-child { border-bottom:none; }
.uc-row-label { font-size:13px; color:var(--text); display:flex; align-items:center; gap:8px; }
.uc-row-value { font-size:13px; font-weight:600; color:var(--text-strong); }
.uc-loading { display:flex; align-items:center; justify-content:center; padding:40px; color:var(--text-muted); }
.uc-error { padding:20px; color:var(--loss); font-size:14px; text-align:center; }
/* Scrollbar */
.uc-conv-list::-webkit-scrollbar, .uc-messages::-webkit-scrollbar, .uc-panel::-webkit-scrollbar { width:6px; }
.uc-conv-list::-webkit-scrollbar-thumb, .uc-messages::-webkit-scrollbar-thumb, .uc-panel::-webkit-scrollbar-thumb {
  background:rgba(0,0,0,.12); border-radius:3px; }
/* Responsive */
@media (max-width:768px) {
  .uc-sidebar { position:absolute; z-index:20; height:100%; box-shadow:2px 0 12px rgba(0,0,0,.1); }
  .uc-sugg { grid-template-columns:1fr; }
  .uc-msg { padding:8px 16px; }
  .uc-composer { padding:8px 16px 12px; }
  .uc-panel { padding:16px; }
}
`;

// ── Helper: format time ───────────────────────────────────────────────────

function formatTime(ts: number): string {
  const d = new Date(ts);
  const now = new Date();
  if (d.toDateString() === now.toDateString()) {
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

// ── Badge helper ──────────────────────────────────────────────────────────

function statusPill(status: string): React.ReactNode {
  const s = (status || '').toLowerCase();
  if (s.includes('active') || s.includes('ok') || s.includes('healthy') || s.includes('running') || s.includes('verified')) {
    return <span className="uc-badge-pill pill-green"><CheckCircle2 size={12} /> {status}</span>;
  }
  if (s.includes('paused') || s.includes('warn') || s.includes('pending') || s.includes('degraded')) {
    return <span className="uc-badge-pill pill-yellow"><AlertTriangle size={12} /> {status}</span>;
  }
  if (s.includes('error') || s.includes('fail') || s.includes('blocked') || s.includes('halted') || s.includes('offline')) {
    return <span className="uc-badge-pill pill-red"><X size={12} /> {status}</span>;
  }
  return <span className="uc-badge-pill pill-gray">{status || 'unknown'}</span>;
}

// ── Main Component ────────────────────────────────────────────────────────

const UnifiedChatPage: React.FC = () => {
  const navigate = useNavigate();
  const user = useStore(selectUser);
  const token = useStore(s => s.token);
  const toast = useToast();

  // Sidebar
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');

  // Entries
  const [entries, setEntries] = useState<SidebarEntry[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);

  // Chat state
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);

  // Model menu
  const [modelMenuOpen, setModelMenuOpen] = useState(false);
  const [selectedModel, setSelectedModel] = useState('auto');

  // Agent mode
  const [agentMode, setAgentMode] = useState(false);

  // Panel data (for super admin sections)
  const [panelData, setPanelData] = useState<PanelData>({});
  const [panelLoading, setPanelLoading] = useState(false);
  const [panelError, setPanelError] = useState<string | null>(null);

  // WebSocket
  const wsRef = useRef<WebSocket | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  // Inject style
  useEffect(() => {
    const styleEl = document.createElement('style');
    styleEl.textContent = STYLE;
    document.head.appendChild(styleEl);
    return () => { document.head.removeChild(styleEl); };
  }, []);

  // ── Build initial sidebar entries ─────────────────────────────────────
  const buildEntries = useCallback(() => {
    const list: SidebarEntry[] = [
      { id: 'assistant-main', kind: 'assistant', title: 'AI Assistant', subtitle: 'Conversational assistant', icon: Sparkles },
    ];

    const isAdmin = user?.role === 'superadmin' || user?.role === 'admin';
    const isSuperAdmin = user?.role === 'superadmin';

    // Super admin panels
    if (isAdmin) {
      list.push({ id: 'overview', kind: 'overview', title: 'Overview', subtitle: 'Platform health', icon: Activity, adminOnly: true });
    }
    if (isSuperAdmin) {
      list.push(
        { id: 'users', kind: 'users', title: 'Users', subtitle: 'User management', icon: Users, superAdminOnly: true },
        { id: 'ml-ai', kind: 'ml-ai', title: 'ML / AI Engine', subtitle: 'Models & capabilities', icon: Cpu, superAdminOnly: true },
        { id: 'audit', kind: 'audit', title: 'Audit Trail', subtitle: 'Action log', icon: ScrollText, superAdminOnly: true },
        { id: 'security', kind: 'security', title: 'Security', subtitle: 'Threats & sessions', icon: ShieldCheck, superAdminOnly: true },
        { id: 'trading', kind: 'trading', title: 'Trading Engine', subtitle: 'Engine status', icon: Gauge, superAdminOnly: true },
        { id: 'financial', kind: 'financial', title: 'Financial', subtitle: 'Revenue & billing', icon: Coins, superAdminOnly: true },
        { id: 'feature-flags', kind: 'feature-flags', title: 'Feature Flags', subtitle: 'Platform toggles', icon: Layers3, superAdminOnly: true },
        { id: 'logs', kind: 'logs', title: 'System Logs', subtitle: 'Application logs', icon: FileText, superAdminOnly: true },
        { id: 'platform', kind: 'platform', title: 'Platform Settings', subtitle: 'Config & maintenance', icon: Settings, superAdminOnly: true },
        { id: 'reliability', kind: 'reliability', title: 'Reliability', subtitle: 'Alerts & auto-heal', icon: HeartPulse, superAdminOnly: true },
      );
    }

    return list;
  }, [user]);

  // ── Load entries ──────────────────────────────────────────────────────
  useEffect(() => {
    const list = buildEntries();
    setEntries(list);

    // Load community rooms
    if (token) {
      interface RoomRes { data?: { rooms?: Array<{ id: string; name: string; description?: string; type: string; unread_count?: number; last_message?: string; last_message_at?: string }> } }
      chatApi.rooms().then((res: RoomRes) => {
        const rooms = res.data?.rooms || [];
        const roomEntries: SidebarEntry[] = rooms.map((r) => ({
          id: `room-${r.id}`,
          kind: 'community',
          title: r.name,
          subtitle: r.description || (r.type === 'support' ? 'Support' : r.type === 'community' ? 'Community' : 'Private'),
          icon: r.type === 'support' ? MessageCircle : Hash,
          unread: r.unread_count,
          lastMessage: r.last_message,
          lastAt: r.last_message_at ? new Date(r.last_message_at).getTime() : undefined,
        }));
        setEntries((prev) => [...prev, ...roomEntries]);
      }).catch(() => {});
    }
  }, [token, buildEntries]);

  // ── Filter entries ────────────────────────────────────────────────────
  const filteredEntries = useMemo(() => {
    if (!searchQuery.trim()) return entries;
    const q = searchQuery.toLowerCase();
    return entries.filter(
      e => e.title.toLowerCase().includes(q) || (e.subtitle?.toLowerCase().includes(q) ?? false)
    );
  }, [entries, searchQuery]);

  // ── Group entries ─────────────────────────────────────────────────────
  const groupedEntries = useMemo(() => {
    const groups: Record<string, SidebarEntry[]> = {};
    for (const e of filteredEntries) {
      const g = e.kind === 'community' ? 'community' : e.adminOnly || e.superAdminOnly ? 'admin' : 'assistant';
      if (!groups[g]) groups[g] = [];
      const arr = groups[g];
      if (arr) arr.push(e);
    }
    return groups;
  }, [filteredEntries]);

  const groupLabels: Record<string, string> = {
    assistant: 'Assistant',
    community: 'Community',
    admin: 'Admin',
  };

  // ── Active entry ──────────────────────────────────────────────────────
  const activeEntry = useMemo(() => entries.find(e => e.id === activeId) || null, [entries, activeId]);

  // ── Load panel data when admin panel is active ────────────────────────
  useEffect(() => {
    if (!activeEntry) { setPanelData({}); return; }
    if (activeEntry.kind === 'assistant' || activeEntry.kind === 'community') {
      setPanelData({});
      setPanelError(null);
      return;
    }

    // Close WebSocket if leaving community
    if (wsRef.current) { wsRef.current.close(); wsRef.current = null; }

    // Load panel data based on kind
    const loading = true;
    setPanelLoading(true);
    setPanelError(null);
    setPanelData({});

    const kind = activeEntry.kind;
    const loadPromises: Promise<unknown>[] = [];

    if (kind === 'overview') {
      loadPromises.push(superadminApi.overview().then(r => setPanelData(r.data as PanelData)));
    } else if (kind === 'users') {
      loadPromises.push(superadminApi.users({ limit: '50' }).then(r => setPanelData(r.data as PanelData)));
    } else if (kind === 'ml-ai') {
      loadPromises.push(superadminApi.mlStatus().then(r => setPanelData({ ...r.data, models: r.data })));
      loadPromises.push(superadminApi.mlMetrics().then(r => setPanelData(prev => ({ ...prev, metrics: r.data }))));
    } else if (kind === 'audit') {
      loadPromises.push(superadminApi.logs({ limit: '50' }).then(r => setPanelData({ logs: r.data })));
    } else if (kind === 'security') {
      loadPromises.push(superadminApi.securityEvents({ limit: '50' }).then(r => setPanelData({ events: r.data })));
      loadPromises.push(superadminApi.activeSessions().then(r => setPanelData(prev => ({ ...prev, sessions: r.data }))));
    } else if (kind === 'trading') {
      loadPromises.push(superadminApi.engineStatus().then(r => setPanelData(r.data as PanelData)));
    } else if (kind === 'financial') {
      loadPromises.push(superadminApi.revenueStats().then(r => setPanelData({ revenue: r.data })));
    } else if (kind === 'feature-flags') {
      loadPromises.push(superadminApi.featureFlags().then(r => {
        const data = r.data as { flags?: Array<Record<string, unknown>> };
        setPanelData({ flags: Array.isArray(data?.flags) ? data.flags : [] });
      }));
    } else if (kind === 'logs') {
      loadPromises.push(superadminApi.logs({ limit: '100' }).then(r => setPanelData({ logs: r.data })));
    } else if (kind === 'platform') {
      loadPromises.push(superadminApi.platformConfig().then(r => setPanelData({ config: r.data })));
    } else if (kind === 'reliability') {
      loadPromises.push(superadminApi.overview().then(r => setPanelData({ overview: r.data })));
    }

    Promise.all(loadPromises)
      .then(() => { if (loading) setPanelLoading(false); })
      .catch((err) => {
        setPanelError(err?.response?.data?.detail || 'Failed to load panel data');
        setPanelLoading(false);
      });
  }, [activeEntry]);

  // ── Load messages when chat entry is active ──────────────────────────
  useEffect(() => {
    if (!activeEntry) { setMessages([]); return; }
    if (wsRef.current) { wsRef.current.close(); wsRef.current = null; }

    if (activeEntry.kind === 'community') {
      const roomId = activeEntry.id.replace('room-', '');
      interface MsgRes { data?: { messages?: Array<{ id: string; user_id: string; username: string; content: string; created_at: string }> } }
      chatApi.messages(roomId, { limit: 50 }).then((res: MsgRes) => {
        const msgs = res.data?.messages || [];
        setMessages(msgs.map(m => ({
          id: m.id, role: 'other', content: m.content,
          ts: new Date(m.created_at).getTime(), senderName: m.username,
        })));
      }).catch(() => setMessages([]));

      if (token) {
        const ws = openAuthenticatedWebSocket(`/ws/chat/${roomId}`, token);
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            setMessages((prev) => [...prev, {
              id: msg.id, role: 'other', content: msg.content,
              ts: new Date(msg.created_at).getTime(), senderName: msg.username,
            }]);
          } catch { /* history fetch is best-effort */ }
        };
        wsRef.current = ws;
      }
    } else if (activeEntry.kind === 'assistant') {
      setMessages([{
        id: 'intro', role: 'assistant',
        content: '**HOPEFX AI Assistant.** Ask me anything: general knowledge, writing, planning, research, software, business, your account, open positions, live signals, markets, risk controls, or how to use any part of the platform.',
        ts: Date.now(), servedBy: 'AI Core',
      }]);
    }
  }, [activeId, activeEntry, token]);

  // ── Auto-scroll ───────────────────────────────────────────────────────
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }); }, [messages]);

  // ── Auto-resize textarea ──────────────────────────────────────────────
  useEffect(() => {
    const ta = textareaRef.current;
    if (!ta) return;
    ta.style.height = 'auto';
    ta.style.height = Math.min(ta.scrollHeight, 160) + 'px';
  }, [input]);

  // ── New chat ──────────────────────────────────────────────────────────
  const handleNewChat = () => {
    const newId = `assistant-${Date.now()}`;
    const newEntry: SidebarEntry = {
      id: newId, kind: 'assistant', title: 'New Chat', subtitle: 'Just now', icon: Sparkles,
    };
    setEntries((prev) => [newEntry, ...prev]);
    setActiveId(newId);
    setMessages([{
      id: 'intro-new', role: 'assistant',
      content: '**HOPEFX AI Assistant.** Ask me anything: general knowledge, writing, planning, research, software, business, your account, open positions, live signals, markets, risk controls, or how to use any part of the platform.',
      ts: Date.now(), servedBy: 'AI Core',
    }]);
  };

  // ── Select entry ──────────────────────────────────────────────────────
  const handleSelect = (entry: SidebarEntry) => {
    setActiveId(entry.id);
    if (entry.unread) {
      setEntries((prev) => prev.map(e => e.id === entry.id ? { ...e, unread: 0 } : e));
      if (entry.kind === 'community') chatApi.markRead(entry.id.replace('room-', '')).catch(() => {});
    }
  };

  // ── Send message ──────────────────────────────────────────────────────
  const handleSend = async () => {
    const text = input.trim();
    if (!text || sending) return;

    if (activeEntry?.kind === 'community') {
      const roomId = activeEntry.id.replace('room-', '');
      try {
        await chatApi.sendMessage(roomId, text);
      } catch (err) {
        toast.error('Failed to send message');
      }
      setInput('');
      return;
    }

    if (activeEntry?.kind !== 'assistant') return;

    const userMsg: ChatMessage = { id: `u-${Date.now()}`, role: 'user', content: text, ts: Date.now() };
    setMessages((prev) => [...prev, userMsg]);
    setInput('');
    setSending(true);

    try {
      const sessionId = activeEntry?.id || 'assistant-main';
      const res = await aiAssistantApi.send(text, sessionId);
      const reply = res.data?.reply || res.data?.response || '';
      const servedBy = res.data?.served_by || res.data?.provider || undefined;
      setMessages((prev) => [...prev, {
        id: `a-${Date.now()}`, role: 'assistant', content: reply || '(No response)',
        ts: Date.now(), servedBy,
      }]);
    } catch (err) {
      const errMsg = (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail || 'Failed to send message';
      setMessages((prev) => [...prev, {
        id: `e-${Date.now()}`, role: 'assistant', content: errMsg, ts: Date.now(), failed: true,
      }]);
      toast.error(errMsg);
    } finally {
      setSending(false);
    }
  };

  // ── Key handler ───────────────────────────────────────────────────────
  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); handleSend(); }
  };

  // ── Model options ─────────────────────────────────────────────────────
  const MODEL_OPTIONS = [
    { id: 'auto', label: 'Auto' },
    { id: 'hosted', label: 'Hosted Model' },
    { id: 'ollama', label: 'Local Ollama' },
  ];

  // ── Render: sidebar ───────────────────────────────────────────────────
  const renderSidebar = () => (
    <aside className={`uc-sidebar ${sidebarCollapsed ? 'uc-sidebar--collapsed' : ''}`}>
      <div className="uc-sb-header">
        <div className="uc-brand">
          <div className="uc-brand-icon"><Brain size={16} /></div>
          HOPEFX Mind
        </div>
        <div className="uc-sb-actions">
          <button className="uc-icon-btn" onClick={() => setSidebarCollapsed(!sidebarCollapsed)} title="Collapse sidebar">
            <PanelLeftClose size={18} />
          </button>
        </div>
      </div>

      <button className="uc-new-btn" onClick={handleNewChat}>
        <Plus size={16} /> New Chat
      </button>

      <div className="uc-search-wrap">
        <Search size={14} className="uc-search-icon" />
        <input aria-label="Search" type="text" className="uc-search-input" placeholder="Search conversations..."
          value={searchQuery} onChange={(e) => setSearchQuery(e.target.value)} />
      </div>

      <div className="uc-conv-list">
        {Object.entries(groupedEntries).map(([group, items]) => (
          <div key={group}>
            <div className="uc-group-label">{groupLabels[group] || group}</div>
            {items.map((entry) => {
              const Icon = entry.icon;
              const isActive = entry.id === activeId;
              const iconClass =
                entry.kind === 'assistant' ? 'ic-assistant' :
                entry.kind === 'community' ? 'ic-community' :
                entry.kind === 'security' ? 'ic-security' :
                entry.kind === 'financial' ? 'ic-finance' :
                entry.kind === 'overview' || entry.kind === 'trading' || entry.kind === 'platform' ||
                  entry.kind === 'logs' || entry.kind === 'reliability' || entry.kind === 'feature-flags' ? 'ic-system' : 'ic-admin';
              return (
                <div key={entry.id} className={`uc-conv-item ${isActive ? 'uc-conv-item--active' : ''}`}
                  onClick={() => handleSelect(entry)}>
                  <div className={`uc-conv-icon ${iconClass}`}><Icon size={14} /></div>
                  <div className="uc-conv-info">
                    <div className="uc-conv-title">{entry.title}</div>
                    {entry.subtitle && <div className="uc-conv-sub">{entry.subtitle}</div>}
                  </div>
                  {entry.unread ? <span className="uc-badge">{entry.unread}</span> : null}
                </div>
              );
            })}
          </div>
        ))}
        {filteredEntries.length === 0 && (
          <div
            className="text-body"
            style={{ padding: '20px 8px', textAlign: 'center', color: 'var(--text-muted)' }}
          >
            No conversations found
          </div>
        )}
      </div>
    </aside>
  );

  // ── Render: top bar ──────────────────────────────────────────────────
  const renderTopbar = () => {
    if (!activeEntry) return null;
    const badgeClass =
      activeEntry.kind === 'assistant' ? 'b-assistant' :
      activeEntry.kind === 'community' ? 'b-community' :
      activeEntry.kind === 'security' ? 'b-security' :
      activeEntry.kind === 'financial' ? 'b-finance' :
      'b-admin';
    const isAdminPanel = activeEntry.kind !== 'assistant' && activeEntry.kind !== 'community';

    return (
      <div className="uc-topbar">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {sidebarCollapsed && (
            <button className="uc-icon-btn" onClick={() => setSidebarCollapsed(false)} title="Expand sidebar">
              <PanelLeft size={18} />
            </button>
          )}
          <div className="uc-topbar-title">
            {activeEntry.title}
            <span className={`uc-topbar-badge ${badgeClass}`}>{activeEntry.kind}</span>
          </div>
        </div>
        <div className="uc-topbar-actions">
          {isAdminPanel && (
            <button className="uc-icon-btn" title="Refresh" onClick={() => {
              setActiveId(null);
              setTimeout(() => handleSelect(activeEntry), 50);
            }}>
              <RefreshCw size={18} />
            </button>
          )}
        </div>
      </div>
    );
  };

  // ── Render: welcome screen ───────────────────────────────────────────
  const renderWelcome = () => (
    <div className="uc-welcome">
      <div className="uc-welcome-icon"><Sparkles size={28} /></div>
      <h1 className="uc-welcome-title">HOPEFX Mind</h1>
      <p className="uc-welcome-sub">
        A unified chat for everything — AI assistance, community, and platform administration.
        Pick a conversation from the sidebar or start a new chat.
      </p>
      <div className="uc-sugg">
        {[
          { t: 'Account & Positions', d: 'Check balance, P&L, open positions', kind: 'assistant-main' },
          { t: 'Trade Signals', d: 'See the latest model signals', kind: 'assistant-main' },
          { t: 'Platform Overview', d: 'System health and metrics', kind: 'overview', adminOnly: true },
          { t: 'Audit Trail', d: 'Recent actions and events', kind: 'audit', superAdminOnly: true },
        ].filter(s => !s.adminOnly || user?.role === 'superadmin' || user?.role === 'admin')
          .filter(s => !s.superAdminOnly || user?.role === 'superadmin')
          .map((s) => (
            <div key={s.t} className="uc-sugg-card" onClick={() => {
              setActiveId(s.kind);
              if (s.kind === 'assistant-main') setInput(s.t);
            }}>
              <div className="uc-sugg-t">{s.t}</div>
              <div className="uc-sugg-d">{s.d}</div>
            </div>
          ))}
      </div>
    </div>
  );

  // ── Render: messages (chat) ──────────────────────────────────────────
  const renderMessages = () => (
    <>
      <div className="uc-messages">
        {messages.map((msg) => (
          <div key={msg.id} className={`uc-msg ${msg.role === 'user' ? 'uc-msg--user' : ''}`}>
            <div className={`uc-msg-avatar av-${msg.role === 'assistant' ? 'assistant' : msg.role === 'user' ? 'user' : 'other'}`}>
              {msg.role === 'assistant' ? <Bot size={16} /> : <Users size={16} />}
            </div>
            <div className="uc-msg-body">
              {msg.senderName && msg.role === 'other' && <div className="uc-msg-sender">{msg.senderName}</div>}
              {msg.role === 'assistant' && !msg.senderName && (
                <div className="uc-msg-sender">
                  {activeEntry?.kind === 'assistant' ? 'AI Assistant' : 'Assistant'}
                </div>
              )}
              <div className={`uc-msg-content ${msg.failed ? 'uc-msg-failed' : ''}`}>
                {renderText(msg.content)}
              </div>
              <div className="uc-msg-meta">{formatTime(msg.ts)}</div>
              {msg.servedBy && <div className="uc-msg-meta">via {msg.servedBy}</div>}
            </div>
          </div>
        ))}
        <div ref={bottomRef} />
      </div>
      <div className="uc-composer">
        <div className="uc-composer-inner">
          <div className="uc-composer-row">
            <textarea aria-label="Message" ref={textareaRef} className="uc-composer-input"
              placeholder={activeEntry?.kind === 'assistant' ? 'Ask anything — general questions, platform, account, markets, code…' : activeEntry?.kind === 'community' ? 'Type a message…' : 'This panel shows live data'}
              value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={handleKeyDown} rows={1}
              disabled={activeEntry?.kind !== 'assistant' && activeEntry?.kind !== 'community'} />
            <div className="uc-composer-actions">
              {(activeEntry?.kind === 'assistant' || activeEntry?.kind === 'community') && (sending ? (
                <button className="uc-cancel-btn" onClick={() => { setSending(false); }} title="Stop">
                  <Square size={16} />
                </button>
              ) : (
                <button className="uc-send-btn" onClick={handleSend} disabled={!input.trim() || sending} title="Send">
                  <Send size={16} />
                </button>
              ))}
            </div>
          </div>
          {activeEntry?.kind === 'assistant' && (
            <div className="uc-composer-bar">
              <div className="uc-model-menu">
                <button className="uc-model-btn" onClick={() => setModelMenuOpen(!modelMenuOpen)}>
                  <Cpu size={14} />
                  {MODEL_OPTIONS.find(m => m.id === selectedModel)?.label || 'Auto'}
                  <ChevronDown size={12} />
                </button>
                {modelMenuOpen && (
                  <div className="uc-model-dropdown">
                    {MODEL_OPTIONS.map((opt) => (
                      <div key={opt.id} className={`uc-model-opt ${opt.id === selectedModel ? 'uc-model-opt--active' : ''}`}
                        onClick={() => { setSelectedModel(opt.id); setModelMenuOpen(false); }}>
                        {opt.label}
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <button className={`uc-mode-toggle ${agentMode ? 'uc-mode-toggle--active' : ''}`}
                onClick={() => setAgentMode(!agentMode)}>
                {agentMode ? 'Agent Mode' : 'Chat Mode'}
              </button>
            </div>
          )}
        </div>
      </div>
    </>
  );

  // ── Render: admin panels ─────────────────────────────────────────────
  const renderPanel = () => {
    if (panelLoading) return <div className="uc-panel"><div className="uc-loading">Loading…</div></div>;
    if (panelError) return <div className="uc-panel"><div className="uc-error">{panelError}</div></div>;

    const inner = <div className="uc-panel"><div className="uc-panel-inner">{renderPanelContent()}</div></div>;
    return inner;
  };

  const renderPanelContent = () => {
    const kind = activeEntry?.kind;
    const d = panelData;

    if (kind === 'overview') {
      const o = d as Record<string, unknown>;
      return (
        <>
          <div className="uc-panel-card">
            <div className="uc-panel-card-header">
              <div className="uc-panel-card-title"><Activity size={18} /> Platform Overview</div>
            </div>
            <div className="uc-kpi-grid">
              {Object.entries(o).slice(0, 8).map(([k, v]) => (
                <div key={k} className="uc-kpi">
                  <div className="uc-kpi-label">{k.replace(/_/g, ' ')}</div>
                  <div className="uc-kpi-value">{String(v ?? '—')}</div>
                </div>
              ))}
            </div>
          </div>
        </>
      );
    }

    if (kind === 'users') {
      const users = (d as { users?: Array<Record<string, unknown>> }).users || [];
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title"><Users size={18} /> User Management ({users.length})</div>
          </div>
          <table className="uc-table">
            <thead><tr><th>Email</th><th>Role</th><th>Status</th><th>Plan</th></tr></thead>
            <tbody>
              {users.map((u, i) => (
                <tr key={i}>
                  <td>{String(u.email || u.username || '—')}</td>
                  <td><span className="uc-badge-pill pill-blue">{String(u.role || '—')}</span></td>
                  <td>{statusPill(String(u.status || 'active'))}</td>
                  <td>{String(u.plan || '—')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    if (kind === 'ml-ai') {
      const status = (d as Record<string, unknown>);
      return (
        <>
          <div className="uc-panel-card uc-panel-section">
            <div className="uc-panel-card-header">
              <div className="uc-panel-card-title"><Cpu size={18} /> ML / AI Engine Status</div>
            </div>
            {Object.entries(status).slice(0, 10).map(([k, v]) => (
              <div key={k} className="uc-row">
                <div className="uc-row-label">{k.replace(/_/g, ' ')}</div>
                <div className="uc-row-value">{String(v ?? '—')}</div>
              </div>
            ))}
          </div>
          {d.metrics && (
            <div className="uc-panel-card uc-panel-section">
              <div className="uc-panel-card-header">
                <div className="uc-panel-card-title"><TrendingUp size={18} /> Metrics</div>
              </div>
              <div className="uc-kpi-grid">
                {Object.entries(d.metrics as Record<string, unknown>).slice(0, 6).map(([k, v]) => (
                  <div key={k} className="uc-kpi">
                    <div className="uc-kpi-label">{k.replace(/_/g, ' ')}</div>
                    <div className="uc-kpi-value">{String(v ?? '—')}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </>
      );
    }

    if (kind === 'audit' || kind === 'logs') {
      const logs = (d as { logs?: Array<Record<string, unknown>> }).logs || [];
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title">
              {kind === 'audit' ? <ScrollText size={18} /> : <FileText size={18} />}
              {kind === 'audit' ? 'Audit Trail' : 'System Logs'} ({logs.length})
            </div>
          </div>
          <table className="uc-table">
            <thead><tr><th>Time</th><th>Level</th><th>Source</th><th>Message</th></tr></thead>
            <tbody>
              {logs.slice(0, 30).map((l, i) => (
                <tr key={i}>
                  <td>{String(l.timestamp || l.created_at || '')}</td>
                  <td>{statusPill(String(l.level || l.severity || 'info'))}</td>
                  <td>{String(l.source || l.logger || '—')}</td>
                  <td style={{ maxWidth: '400px' }}>{String(l.message || l.detail || '—')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    }

    if (kind === 'security') {
      const events = (d as { events?: Array<Record<string, unknown>> }).events || [];
      const sessions = (d as { sessions?: Array<Record<string, unknown>> }).sessions || [];
      return (
        <>
          <div className="uc-panel-card uc-panel-section">
            <div className="uc-panel-card-header">
              <div className="uc-panel-card-title"><ShieldCheck size={18} /> Security Events ({events.length})</div>
            </div>
            <table className="uc-table">
              <thead><tr><th>Time</th><th>Type</th><th>Source</th><th>Detail</th></tr></thead>
              <tbody>
                {events.slice(0, 20).map((e, i) => (
                  <tr key={i}>
                    <td>{String(e.timestamp || e.created_at || '')}</td>
                    <td>{statusPill(String(e.type || e.event || 'info'))}</td>
                    <td>{String(e.source || e.ip || '—')}</td>
                    <td style={{ maxWidth: '400px' }}>{String(e.detail || e.message || '—')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="uc-panel-card uc-panel-section">
            <div className="uc-panel-card-header">
              <div className="uc-panel-card-title"><KeyRound size={18} /> Active Sessions ({sessions.length})</div>
            </div>
            <table className="uc-table">
              <thead><tr><th>User</th><th>Device</th><th>IP</th><th>Last Active</th></tr></thead>
              <tbody>
                {sessions.slice(0, 20).map((s, i) => (
                  <tr key={i}>
                    <td>{String(s.email || s.user || '—')}</td>
                    <td>{String(s.device || s.user_agent || '—')}</td>
                    <td>{String(s.ip || '—')}</td>
                    <td>{String(s.last_active || s.expires_at || '—')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      );
    }

    if (kind === 'trading') {
      const e = d as Record<string, unknown>;
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title"><Gauge size={18} /> Trading Engine Status</div>
          </div>
          {Object.entries(e).slice(0, 12).map(([k, v]) => (
            <div key={k} className="uc-row">
              <div className="uc-row-label">{k.replace(/_/g, ' ')}</div>
              <div className="uc-row-value">{String(v ?? '—')}</div>
            </div>
          ))}
        </div>
      );
    }

    if (kind === 'financial') {
      const r = (d as { revenue?: Record<string, unknown> }).revenue || {};
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title"><Coins size={18} /> Financial Overview</div>
          </div>
          <div className="uc-kpi-grid">
            {Object.entries(r).slice(0, 8).map(([k, v]) => (
              <div key={k} className="uc-kpi">
                <div className="uc-kpi-label">{k.replace(/_/g, ' ')}</div>
                <div className="uc-kpi-value">{String(v ?? '—')}</div>
              </div>
            ))}
          </div>
        </div>
      );
    }

    if (kind === 'feature-flags') {
      const flags = (d as { flags?: Array<Record<string, unknown>> }).flags || [];
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title"><Layers3 size={18} /> Feature Flags ({flags.length})</div>
          </div>
          {flags.map((f, i) => (
            <div key={i} className="uc-row">
              <div className="uc-row-label">{String(f.name || f.key || '—')}</div>
              <div className="uc-row-value">
                {f.enabled ? <span className="uc-badge-pill pill-green">Enabled</span> : <span className="uc-badge-pill pill-gray">Disabled</span>}
              </div>
            </div>
          ))}
        </div>
      );
    }

    if (kind === 'platform') {
      const c = (d as { config?: Record<string, unknown> }).config || {};
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title"><Settings size={18} /> Platform Configuration</div>
          </div>
          {Object.entries(c).slice(0, 20).map(([k, v]) => (
            <div key={k} className="uc-row">
              <div className="uc-row-label">{k.replace(/_/g, ' ')}</div>
              <div className="uc-row-value">{String(v ?? '—')}</div>
            </div>
          ))}
        </div>
      );
    }

    if (kind === 'reliability') {
      const o = (d as { overview?: Record<string, unknown> }).overview || {};
      return (
        <div className="uc-panel-card">
          <div className="uc-panel-card-header">
            <div className="uc-panel-card-title"><HeartPulse size={18} /> Reliability & Health</div>
          </div>
          <div className="uc-kpi-grid">
            {Object.entries(o).slice(0, 8).map(([k, v]) => (
              <div key={k} className="uc-kpi">
                <div className="uc-kpi-label">{k.replace(/_/g, ' ')}</div>
                <div className="uc-kpi-value">{String(v ?? '—')}</div>
              </div>
            ))}
          </div>
        </div>
      );
    }

    return <div className="uc-error">Unknown panel type</div>;
  };

  // ── Main render ──────────────────────────────────────────────────────
  // A workspace, not a document: it owns its own sidebar and topbar and sizes
  // itself to the viewport, so it takes the full-bleed width with the shell's
  // padding removed, supplies a screen-reader-only heading in place of the
  // standard header, and does not offer a "Where to next" footer under an
  // app that fills the screen.
  return (
    <PageShell
      width="full"
      related={false}
      className="!p-0"
      hero={<h1 className="sr-only">Chat</h1>}
    >
      <div className="uc">
        {renderSidebar()}
        <main className="uc-main">
          {renderTopbar()}
          {!activeEntry ? renderWelcome() :
            activeEntry.kind === 'assistant' || activeEntry.kind === 'community'
              ? renderMessages()
              : renderPanel()
          }
        </main>
      </div>
    </PageShell>
  );
};

export default UnifiedChatPage;

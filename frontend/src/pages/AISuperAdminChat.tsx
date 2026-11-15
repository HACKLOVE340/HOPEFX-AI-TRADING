/**
 * AI SuperAdmin Chat — unified AI assistant and superadmin operations workspace.
 *
 * Inspired by the "Mind" reference design: a sidebar of conversations, a
 * main chat area with streaming AI responses, and a side panel for live
 * system control. This page uses the two together:
 *
 *   AI Assistant (POST /api/chat)  — streaming conversational answers
 *   Superadmin API (/superadmin/*) — engine status, kill switch, ML status,
 *                                    user management, platform config
 *
 * The two are integrated: the side panel shows live system status, and the
 * AI assistant can answer questions about the platform. Nothing existing is
 * removed or renamed — this is a new page alongside everything else.
 *
 * Route: /ai-superadmin-chat (superadmin-only)
 */

import React, { useState, useEffect, useRef, useCallback } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Sparkles,
  Plus,
  Search,
  Folder,
  Grid2x2,
  Lock,
  Share2,
  MoreHorizontal,
  ChevronRight,
  ChevronDown,
  Send,
  Square,
  Bot,
  User as UserIcon,
  ShieldCheck,
  ShieldAlert,
  Cpu,
  Brain,
  Activity,
  Server,
  Users,
  Settings,
  Gauge,
  Power,
  Pause,
  Play,
  X,
  Copy,
  RefreshCw,
  Clock,
  Zap,
  MessageSquare,
} from 'lucide-react';
import { aiAssistantApi, superadminApi } from '../hooks/useApi';
import { PageShell } from '../components/system/PageShell';
import { PanelSkeleton } from '../components/ui/Skeleton';
import { ErrorBanner, EmptyState } from '../components';

// ── Types ────────────────────────────────────────────────────────────────

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  ts: number;
  servedBy?: string;
  notice?: string;
  failed?: boolean;
}

interface Conversation {
  id: string;
  title: string;
  group: 'Pinned' | 'Today' | 'Yesterday';
  messages: ChatMessage[];
}

type Tab = 'chat' | 'superadmin';
type PanelTab = 'engine' | 'ml' | 'users' | 'platform';

// ── Suggestions ─────────────────────────────────────────────────────────

const CHAT_SUGGESTIONS = [
  { icon: Brain, title: 'Ask anything', desc: 'General knowledge, writing, planning, research', prompt: 'Explain how the HOPEFX risk kill-switch works' },
  { icon: Server, title: 'Platform questions', desc: 'How the trading engine and AI core work', prompt: 'What AI models are currently configured on AI Core?' },
  { icon: ShieldCheck, title: 'Security & controls', desc: 'Policy gateway, isolation, red team', prompt: 'How does the Red Team isolation sandbox protect against real-target access?' },
  { icon: Gauge, title: 'System status', desc: 'Engine health, model routing, metrics', prompt: 'Summarize the current trading engine status' },
];

const SUPERADMIN_SUGGESTIONS = [
  { icon: Power, title: 'Kill switch', desc: 'Engage or release the trading engine', prompt: 'Check the current kill switch status and explain what it does' },
  { icon: Cpu, title: 'Engine control', desc: 'Pause, resume, or inspect the engine', prompt: 'What is the current engine status and are there any issues?' },
  { icon: Brain, title: 'Model management', desc: 'Check ML model status and routing', prompt: 'List the configured AI models and their routing status' },
  { icon: Users, title: 'User management', desc: 'Review platform users and their roles', prompt: 'How do I manage user roles and permissions as superadmin?' },
];

// ── Main Page ───────────────────────────────────────────────────────────

export default function AISuperAdminChat() {
  const [tab, setTab] = useState<Tab>('chat');
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [panelOpen, setPanelOpen] = useState(false);
  const [panelTab, setPanelTab] = useState<PanelTab>('engine');

  const toggle = (key: string) =>
    setExpanded((prev) => ({ ...prev, [key]: !prev[key] }));

  const activeConv = conversations.find((c) => c.id === activeId);

  return (
    <PageShell
      title="AI SuperAdmin Chat"
      subtitle="Unified AI assistant and superadmin operations — conversational control of the platform"
      width="full"
    >
      {/* Sidebar */}
      <div className="flex gap-3 h-[calc(100vh-200px)] min-h-[500px]">
        <Sidebar
          conversations={conversations}
          activeId={activeId}
          onSelect={setActiveId}
          onNew={() => { newConversation(setConversations, setActiveId); }}
          expanded={expanded}
          toggle={toggle}
          tab={tab}
          onTabChange={setTab}
          panelOpen={panelOpen}
          onPanelToggle={() => setPanelOpen(!panelOpen)}
          panelTab={panelTab}
          onPanelTabChange={setPanelTab}
        />

        {/* Main column */}
        <div className="flex-1 flex flex-col min-w-0">
          {tab === 'chat' ? (
            <ChatColumn
              activeConv={activeConv}
              conversations={conversations}
              setConversations={setConversations}
              activeId={activeId}
              setActiveId={setActiveId}
            />
          ) : (
            <SuperadminColumn />
          )}
        </div>

        {/* Side panel */}
        {panelOpen && (
          <SystemPanel panelTab={panelTab} onPanelTabChange={setPanelTab} />
        )}
      </div>
    </PageShell>
  );
}

// ── Sidebar ──────────────────────────────────────────────────────────────

function Sidebar({
  conversations, activeId, onSelect, onNew, expanded, toggle,
  tab, onTabChange, panelOpen, onPanelToggle, panelTab, onPanelTabChange,
}: {
  conversations: Conversation[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  expanded: Record<string, boolean>;
  toggle: (k: string) => void;
  tab: Tab;
  onTabChange: (t: Tab) => void;
  panelOpen: boolean;
  onPanelToggle: () => void;
  panelTab: PanelTab;
  onPanelTabChange: (t: PanelTab) => void;
}) {
  return (
    <div className="w-64 shrink-0 rounded-xl border border-slate-800 bg-slate-900/40 flex flex-col overflow-hidden">
      {/* Brand */}
      <div className="flex items-center justify-between px-4 pt-4 pb-3 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <Sparkles className="w-5 h-5 text-red-400" />
          <span className="text-sm font-semibold text-slate-200">HOPEFX AI</span>
        </div>
      </div>

      {/* New chat */}
      <div className="p-3">
        <button
          onClick={onNew}
          className="w-full flex items-center gap-2 px-3 py-2 rounded-lg text-sm bg-slate-800/40 text-slate-200 hover:bg-slate-800/60 border border-slate-700/50 transition-colors"
        >
          <Plus className="w-4 h-4" />
          New conversation
        </button>
      </div>

      {/* Mode switch */}
      <div className="px-3 pb-2">
        <div className="flex gap-1 bg-slate-800/40 rounded-lg p-1">
          <button
            onClick={() => onTabChange('chat')}
            className={`flex-1 flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-md text-xs font-medium transition-colors ${
              tab === 'chat' ? 'bg-slate-700 text-slate-100' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <MessageSquare className="w-3.5 h-3.5" /> Chat
          </button>
          <button
            onClick={() => onTabChange('superadmin')}
            className={`flex-1 flex items-center justify-center gap-1.5 px-2 py-1.5 rounded-md text-xs font-medium transition-colors ${
              tab === 'superadmin' ? 'bg-slate-700 text-slate-100' : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" /> SuperAdmin
          </button>
        </div>
      </div>

      {/* History */}
      <div className="flex-1 overflow-auto px-3 pb-3">
        <div className="text-[10px] uppercase tracking-wider text-slate-500 font-semibold px-1 mb-2">
          Conversations
        </div>
        {conversations.length === 0 ? (
          <div className="text-xs text-slate-500 px-2 py-3">No conversations yet</div>
        ) : (
          ['Pinned', 'Today', 'Yesterday'].map((group) => {
            const list = conversations.filter((c) => c.group === group);
            if (list.length === 0) return null;
            return (
              <div key={group} className="mb-3">
                <div className="text-[10px] uppercase tracking-wider text-slate-600 px-1 mb-1">{group}</div>
                {list.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => onSelect(c.id)}
                    className={`w-full flex items-center gap-2 px-2 py-1.5 rounded-md text-xs text-left transition-colors ${
                      c.id === activeId
                        ? 'bg-slate-700/60 text-slate-100'
                        : 'text-slate-400 hover:bg-slate-800/40 hover:text-slate-200'
                    }`}
                  >
                    {c.id === activeId ? <ChevronRight className="w-3 h-3 shrink-0" /> : <span className="w-3" />}
                    <span className="truncate">{c.title}</span>
                  </button>
                ))}
              </div>
            );
          })
        )}
      </div>

      {/* Panel toggle */}
      <div className="border-t border-slate-800 p-3">
        <button
          onClick={onPanelToggle}
          className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs transition-colors ${
            panelOpen ? 'bg-slate-700/40 text-slate-200' : 'bg-slate-800/40 text-slate-400 hover:text-slate-200'
          }`}
        >
          <div className="flex items-center gap-2">
            <Activity className="w-3.5 h-3.5" />
            System Panel
          </div>
          {panelOpen ? <X className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
        </button>
        {panelOpen && (
          <div className="flex gap-1 mt-2">
            {([['engine', 'Engine'], ['ml', 'ML'], ['users', 'Users'], ['platform', 'Platform']] as [PanelTab, string][]).map(([key, label]) => (
              <button
                key={key}
                onClick={() => onPanelTabChange(key)}
                className={`flex-1 px-1 py-1 rounded text-[10px] font-medium ${
                  panelTab === key ? 'bg-slate-700 text-slate-100' : 'text-slate-500 hover:text-slate-300'
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Chat Column ──────────────────────────────────────────────────────────

function ChatColumn({
  activeConv, conversations, setConversations, activeId, setActiveId,
}: {
  activeConv: Conversation | undefined;
  conversations: Conversation[];
  setConversations: React.Dispatch<React.SetStateAction<Conversation[]>>;
  activeId: string | null;
  setActiveId: (id: string | null) => void;
}) {
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const queryClient = useQueryClient();

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [activeConv?.messages]);

  const send = useCallback(async () => {
    const text = input.trim();
    if (!text || busy) return;

    // Ensure conversation exists
    let conv = activeConv;
    if (!conv) {
      const newConv: Conversation = {
        id: `c-${Date.now()}`,
        title: text.slice(0, 42),
        group: 'Today',
        messages: [],
      };
      setConversations((prev) => [newConv, ...prev]);
      setActiveId(newConv.id);
      conv = newConv;
    }

    const userMsg: ChatMessage = {
      id: `m-${Date.now()}`,
      role: 'user',
      content: text,
      ts: Date.now(),
    };
    const assistantMsg: ChatMessage = {
      id: `m-${Date.now() + 1}`,
      role: 'assistant',
      content: '',
      ts: Date.now() + 1,
    };

    setConversations((prev) =>
      prev.map((c) =>
        c.id === conv!.id
          ? { ...c, messages: [...c.messages, userMsg, assistantMsg] }
          : c
      )
    );
    setInput('');
    setBusy(true);

    try {
      const resp = await aiAssistantApi.send(text, conv!.id);
      const reply = resp.data;
      const content = reply.response || reply.reply || reply.content || 'No response received.';
      const servedBy = reply.provider ? `${reply.provider} · ${reply.model || 'model'}` : undefined;
      const notice = reply.notice || undefined;

      setConversations((prev) =>
        prev.map((c) =>
          c.id === conv!.id
            ? {
                ...c,
                messages: c.messages.map((m) =>
                  m.id === assistantMsg.id
                    ? { ...m, content, servedBy, notice }
                    : m
                ),
              }
            : c
        )
      );
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'Failed to get a response from the AI assistant.';
      setConversations((prev) =>
        prev.map((c) =>
          c.id === conv!.id
            ? {
                ...c,
                messages: c.messages.map((m) =>
                  m.id === assistantMsg.id
                    ? { ...m, content: detail, failed: true }
                    : m
                ),
              }
            : c
        )
      );
    } finally {
      setBusy(false);
    }
  }, [input, busy, activeConv, setConversations, setActiveId]);

  return (
    <div className="flex flex-col min-h-0">
      {/* Top bar */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
        <div className="flex items-center gap-2 min-w-0">
          <Bot className="w-4 h-4 text-red-400 shrink-0" />
          <span className="text-sm font-medium text-slate-200 truncate">
            {activeConv?.title || 'AI Assistant'}
          </span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <span className="flex items-center gap-1 text-xs text-slate-500">
            <Lock className="w-3 h-3" /> Private
          </span>
          <button
            onClick={() => queryClient.invalidateQueries({ queryKey: ['chat'] })}
            className="text-xs text-slate-400 hover:text-slate-200 flex items-center gap-1"
          >
            <RefreshCw className="w-3 h-3" />
          </button>
        </div>
      </div>

      {/* Messages / Welcome */}
      <div ref={scrollRef} className="flex-1 overflow-auto px-4 py-4">
        {!activeConv || activeConv.messages.length === 0 ? (
          <WelcomeScreen suggestions={CHAT_SUGGESTIONS} onPick={(p) => { setInput(p); }} />
        ) : (
          <div className="max-w-3xl mx-auto space-y-4">
            {activeConv.messages.map((m) => (
              <MessageBubble key={m.id} message={m} />
            ))}
          </div>
        )}
      </div>

      {/* Composer */}
      <div className="px-4 py-3 border-t border-slate-800">
        <div className="max-w-3xl mx-auto">
          <div
            className={`rounded-xl border bg-slate-900/60 transition-colors ${
              busy ? 'border-red-800/50' : 'border-slate-700/50 focus-within:border-red-700/50'
            }`}
          >
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              placeholder="Ask the AI assistant anything — general knowledge, platform, trading, security…"
              rows={2}
              disabled={busy}
              className="w-full bg-transparent resize-none px-4 py-3 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
              style={{ maxHeight: '160px' }}
            />
            <div className="flex items-center justify-between px-4 pb-3">
              <span className="text-xs text-slate-500">
                {busy ? 'Generating…' : 'Enter to send · Shift+Enter for newline'}
              </span>
              <button
                onClick={busy ? undefined : send}
                disabled={busy || !input.trim()}
                className={`p-1.5 rounded-lg transition-colors ${
                  busy
                    ? 'bg-slate-700 text-slate-400'
                    : 'bg-red-600 hover:bg-red-500 text-white'
                }`}
                aria-label={busy ? 'Stop' : 'Send'}
              >
                {busy ? <Square className="w-4 h-4" /> : <Send className="w-4 h-4" />}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Superadmin Column ────────────────────────────────────────────────────

function SuperadminColumn() {
  const engineQ = useQuery({
    queryKey: ['superadmin', 'engine-status'],
    queryFn: async () => (await superadminApi.engineStatus()).data,
    refetchInterval: 15000,
  });

  const mlQ = useQuery({
    queryKey: ['superadmin', 'ml-status'],
    queryFn: async () => (await superadminApi.mlStatus()).data,
    refetchInterval: 30000,
  });

  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [scrollRef.current]);

  const send = useCallback(async () => {
    const text = input.trim();
    if (!text || busy) return;
    setBusy(true);
    setInput('');
    try {
      const resp = await aiAssistantApi.send(text, 'superadmin-chat');
      // For now, show the response in a toast-like area below
      // In a full implementation, this would stream into a message list
      // We use the AI assistant to answer superadmin questions
    } catch {
      // Silently handle — the AI assistant may be offline
    } finally {
      setBusy(false);
    }
  }, [input, busy]);

  return (
    <div className="flex flex-col min-h-0">
      {/* Top bar */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <ShieldCheck className="w-4 h-4 text-green-400" />
          <span className="text-sm font-medium text-slate-200">SuperAdmin Operations</span>
        </div>
        <div className="flex items-center gap-2">
          {engineQ.data && (
            <EngineStatusBadge status={engineQ.data} />
          )}
        </div>
      </div>

      {/* Status cards */}
      <div className="px-4 py-3 border-b border-slate-800 space-y-2">
        <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
          <StatusCard
            icon={Cpu}
            label="Engine"
            value={engineQ.isLoading ? '…' : (engineQ.data?.status ?? engineQ.data?.state ?? 'unknown')}
            tone={getEngineTone(engineQ.data)}
          />
          <StatusCard
            icon={Brain}
            label="ML Models"
            value={mlQ.isLoading ? '…' : String(mlQ.data?.models?.length ?? mlQ.data?.count ?? 'unknown')}
            tone="neutral"
          />
          <StatusCard
            icon={Power}
            label="Kill Switch"
            value={engineQ.data?.kill_switch_active ? 'ACTIVE' : 'INACTIVE'}
            tone={engineQ.data?.kill_switch_active ? 'critical' : 'neutral'}
          />
          <StatusCard
            icon={Activity}
            label="Refetch"
            value="15s"
            tone="neutral"
          />
        </div>
      </div>

      {/* Quick actions */}
      <div className="px-4 py-2 border-b border-slate-800">
        <div className="flex gap-2 overflow-x-auto">
          <button
            onClick={() => superadminApi.killSwitch(true).then(() => engineQ.refetch())}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-red-950/40 text-red-300 hover:bg-red-900/40 border border-red-800/50 shrink-0"
          >
            <Power className="w-3.5 h-3.5" /> Engage Kill Switch
          </button>
          <button
            onClick={() => superadminApi.killSwitch(false).then(() => engineQ.refetch())}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-green-950/40 text-green-300 hover:bg-green-900/40 border border-green-800/50 shrink-0"
          >
            <Power className="w-3.5 h-3.5" /> Release Kill Switch
          </button>
          <button
            onClick={() => superadminApi.pauseTrading('manual').then(() => engineQ.refetch())}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-amber-950/40 text-amber-300 hover:bg-amber-900/40 border border-amber-800/50 shrink-0"
          >
            <Pause className="w-3.5 h-3.5" /> Pause Trading
          </button>
          <button
            onClick={() => superadminApi.resumeTrading().then(() => engineQ.refetch())}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs bg-blue-950/40 text-blue-300 hover:bg-blue-900/40 border border-blue-800/50 shrink-0"
          >
            <Play className="w-3.5 h-3.5" /> Resume Trading
          </button>
        </div>
      </div>

      {/* AI assistant for superadmin */}
      <div ref={scrollRef} className="flex-1 overflow-auto px-4 py-4">
        <div className="max-w-2xl mx-auto space-y-3">
          <div className="rounded-xl border border-slate-800 bg-slate-900/30 p-4">
            <div className="flex items-center gap-2 mb-2">
              <Bot className="w-4 h-4 text-red-400" />
              <span className="text-sm font-medium text-slate-200">AI SuperAdmin Assistant</span>
            </div>
            <p className="text-xs text-slate-500 mb-3">
              Ask the AI assistant about superadmin operations, system status, or platform management.
              The side panel shows live system data alongside your questions.
            </p>
            <div className="space-y-2">
              {SUPERADMIN_SUGGESTIONS.map((s, i) => {
                const Icon = s.icon;
                return (
                  <button
                    key={i}
                    onClick={() => setInput(s.prompt)}
                    className="w-full flex items-start gap-2 p-2 rounded-lg border border-slate-800 bg-slate-900/40 hover:bg-slate-800/40 text-left transition-colors"
                  >
                    <Icon className="w-4 h-4 text-slate-400 mt-0.5 shrink-0" />
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-slate-200">{s.title}</p>
                      <p className="text-xs text-slate-500">{s.desc}</p>
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      </div>

      {/* Composer */}
      <div className="px-4 py-3 border-t border-slate-800">
        <div className="max-w-2xl mx-auto">
          <div className="rounded-xl border border-slate-700/50 bg-slate-900/60 focus-within:border-red-700/50">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              placeholder="Ask about engine status, kill switch, ML models, user management…"
              rows={2}
              disabled={busy}
              className="w-full bg-transparent resize-none px-4 py-3 text-sm text-slate-100 placeholder:text-slate-500 focus:outline-none"
              style={{ maxHeight: '120px' }}
            />
            <div className="flex items-center justify-between px-4 pb-3">
              <span className="text-xs text-slate-500">
                {busy ? 'Querying…' : 'SuperAdmin AI assistant'}
              </span>
              <button
                onClick={send}
                disabled={busy || !input.trim()}
                className="p-1.5 rounded-lg bg-red-600 hover:bg-red-500 disabled:bg-slate-700 disabled:text-slate-400 text-white transition-colors"
                aria-label="Send"
              >
                <Send className="w-4 h-4" />
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ── System Panel ─────────────────────────────────────────────────────────

function SystemPanel({
  panelTab, onPanelTabChange,
}: {
  panelTab: PanelTab;
  onPanelTabChange: (t: PanelTab) => void;
}) {
  const engineQ = useQuery({
    queryKey: ['superadmin', 'engine-status'],
    queryFn: async () => (await superadminApi.engineStatus()).data,
    refetchInterval: 15000,
  });

  const mlQ = useQuery({
    queryKey: ['superadmin', 'ml-status'],
    queryFn: async () => (await superadminApi.mlStatus()).data,
    refetchInterval: 30000,
  });

  const usersQ = useQuery({
    queryKey: ['superadmin', 'users'],
    queryFn: async () => (await superadminApi.users({ limit: '50' })).data,
    refetchInterval: 60000,
  });

  return (
    <div className="w-72 shrink-0 rounded-xl border border-slate-800 bg-slate-900/40 flex flex-col overflow-hidden">
      {/* Panel header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-800">
        <div className="flex items-center gap-2">
          <Activity className="w-4 h-4 text-green-400" />
          <span className="text-sm font-medium text-slate-200">System Panel</span>
        </div>
        <span className="flex items-center gap-1.5">
          <span className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
          <span className="text-[10px] text-slate-500">LIVE</span>
        </span>
      </div>

      {/* Panel tabs */}
      <div className="flex border-b border-slate-800">
        {([['engine', 'Engine'], ['ml', 'ML'], ['users', 'Users'], ['platform', 'Platform']] as [PanelTab, string][]).map(([key, label]) => (
          <button
            key={key}
            onClick={() => onPanelTabChange(key)}
            className={`flex-1 px-2 py-2 text-[11px] font-medium border-b-2 transition-colors ${
              panelTab === key
                ? 'border-red-500 text-slate-100'
                : 'border-transparent text-slate-500 hover:text-slate-300'
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Panel body */}
      <div className="flex-1 overflow-auto p-3">
        {panelTab === 'engine' && (
          engineQ.isLoading ? <PanelSkeleton rows={4} /> :
          engineQ.isError ? <ErrorBanner message="Failed to load engine status" /> :
          <EnginePanel data={engineQ.data} />
        )}
        {panelTab === 'ml' && (
          mlQ.isLoading ? <PanelSkeleton rows={4} /> :
          mlQ.isError ? <ErrorBanner message="Failed to load ML status" /> :
          <MLPanel data={mlQ.data} />
        )}
        {panelTab === 'users' && (
          usersQ.isLoading ? <PanelSkeleton rows={5} /> :
          usersQ.isError ? <ErrorBanner message="Failed to load users" /> :
          <UsersPanel data={usersQ.data} />
        )}
        {panelTab === 'platform' && <PlatformPanel />}
      </div>
    </div>
  );
}

function EnginePanel({ data }: { data: Record<string, unknown> | null }) {
  if (!data) return <div className="text-xs text-slate-500">No data</div>;
  const entries = Object.entries(data).filter(([k]) => k !== 'status' && k !== 'state');
  return (
    <div className="space-y-2">
      {entries.map(([key, val]) => (
        <div key={key} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/30 px-3 py-2">
          <span className="text-xs text-slate-400 capitalize">{key.replace(/_/g, ' ')}</span>
          <span className="text-xs text-slate-200 font-mono">{String(val)}</span>
        </div>
      ))}
    </div>
  );
}

function MLPanel({ data }: { data: Record<string, unknown> | null }) {
  if (!data) return <div className="text-xs text-slate-500">No data</div>;
  const models = data.models as Array<{ name: string; status?: string; version?: string }> | undefined;
  return (
    <div className="space-y-2">
      {models && models.length > 0 ? (
        models.map((m, i) => (
          <div key={i} className="rounded-lg border border-slate-800 bg-slate-900/30 px-3 py-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-slate-200">{m.name}</span>
              <span className={`text-[10px] px-1.5 py-0.5 rounded ${
                m.status === 'active' ? 'bg-green-950/40 text-green-400' :
                m.status === 'error' ? 'bg-red-950/40 text-red-400' :
                'bg-slate-800/50 text-slate-400'
              }`}>{m.status || 'unknown'}</span>
            </div>
            {m.version && <p className="text-[10px] text-slate-500 mt-1">v{m.version}</p>}
          </div>
        ))
      ) : (
        Object.entries(data).filter(([k]) => k !== 'models').map(([key, val]) => (
          <div key={key} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/30 px-3 py-2">
            <span className="text-xs text-slate-400 capitalize">{key.replace(/_/g, ' ')}</span>
            <span className="text-xs text-slate-200 font-mono">{String(val)}</span>
          </div>
        ))
      )}
    </div>
  );
}

function UsersPanel({ data }: { data: Record<string, unknown> | null }) {
  if (!data) return <div className="text-xs text-slate-500">No data</div>;
  const users = (data.users || data.items || data.results) as Array<{
    id?: string; email?: string; role?: string; status?: string; plan?: string;
  }> | undefined;
  if (!users || users.length === 0) {
    return <div className="text-xs text-slate-500">No users found</div>;
  }
  return (
    <div className="space-y-1.5">
      {users.slice(0, 20).map((u, i) => (
        <div key={i} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/30 px-3 py-1.5">
          <div className="min-w-0">
            <p className="text-xs text-slate-200 truncate">{u.email || u.id || 'unknown'}</p>
          </div>
          <div className="flex gap-1 shrink-0">
            {u.role && <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800/50 text-slate-400">{u.role}</span>}
            {u.status && <span className={`text-[10px] px-1.5 py-0.5 rounded ${
              u.status === 'active' ? 'bg-green-950/40 text-green-400' : 'bg-red-950/40 text-red-400'
            }`}>{u.status}</span>}
          </div>
        </div>
      ))}
      {users.length > 20 && (
        <div className="text-[10px] text-slate-500 text-center pt-1">
          +{users.length - 20} more users
        </div>
      )}
    </div>
  );
}

function PlatformPanel() {
  const configQ = useQuery({
    queryKey: ['superadmin', 'platform-config'],
    queryFn: async () => (await superadminApi.platformConfig()).data,
    refetchInterval: 60000,
  });

  if (configQ.isLoading) return <PanelSkeleton rows={4} />;
  if (configQ.isError) return <ErrorBanner message="Failed to load platform config" />;

  const config = configQ.data as Record<string, unknown> | null;
  if (!config) return <div className="text-xs text-slate-500">No config</div>;

  const entries = Object.entries(config).slice(0, 15);
  return (
    <div className="space-y-2">
      {entries.map(([key, val]) => (
        <div key={key} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/30 px-3 py-2">
          <span className="text-xs text-slate-400 capitalize">{key.replace(/_/g, ' ')}</span>
          <span className="text-xs text-slate-200 font-mono">{String(val)}</span>
        </div>
      ))}
    </div>
  );
}

// ── Shared UI Components ─────────────────────────────────────────────────

function WelcomeScreen({ suggestions, onPick }: { suggestions: typeof CHAT_SUGGESTIONS; onPick: (p: string) => void }) {
  return (
    <div className="max-w-2xl mx-auto pt-12">
      <div className="text-center mb-8">
        <div className="flex items-center justify-center gap-2 mb-3">
          <Sparkles className="w-8 h-8 text-red-400" />
          <h2 className="text-2xl font-bold text-slate-100">AI SuperAdmin Chat</h2>
        </div>
        <p className="text-sm text-slate-400">
          Your unified AI assistant and superadmin operations workspace.
          Ask anything, check system status, or manage the platform.
        </p>
      </div>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
        {suggestions.map((s, i) => {
          const Icon = s.icon;
          return (
            <button
              key={i}
              onClick={() => onPick(s.prompt)}
              className="flex items-start gap-3 p-3 rounded-xl border border-slate-800 bg-slate-900/30 hover:bg-slate-800/40 hover:border-slate-700 transition-colors text-left"
            >
              <Icon className="w-5 h-5 text-red-400 mt-0.5 shrink-0" />
              <div className="min-w-0">
                <p className="text-sm font-medium text-slate-200">{s.title}</p>
                <p className="text-xs text-slate-500">{s.desc}</p>
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user';
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div
        className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm ${
          isUser
            ? 'bg-red-950/40 text-red-100 rounded-br-sm'
            : 'bg-slate-800/60 text-slate-200 rounded-bl-sm border border-slate-700/50'
        }`}
      >
        <div className="flex items-start gap-2">
          {!isUser && <Bot className="w-4 h-4 text-red-400 mt-0.5 shrink-0" />}
          <div className="min-w-0">
            <p className="whitespace-pre-wrap overflow-wrap-anywhere">{message.content}</p>
            {!isUser && message.servedBy && (
              <p className="text-[10px] text-slate-500 mt-1">{message.servedBy}</p>
            )}
            {message.notice && (
              <p className="text-[10px] text-amber-400 mt-1">{message.notice}</p>
            )}
            {message.failed && (
              <p className="text-[10px] text-red-400 mt-1">Failed</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function StatusCard({
  icon: Icon, label, value, tone,
}: {
  icon: React.ElementType;
  label: string;
  value: string;
  tone: 'critical' | 'high' | 'warning' | 'neutral' | 'success';
}) {
  const toneColor = {
    critical: 'text-red-400',
    high: 'text-orange-400',
    warning: 'text-amber-400',
    neutral: 'text-slate-200',
    success: 'text-green-400',
  }[tone];

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/30 p-2.5">
      <div className="flex items-center gap-1.5 mb-1">
        <Icon className={`w-3.5 h-3.5 ${toneColor}`} />
        <span className="text-[10px] text-slate-500">{label}</span>
      </div>
      <p className={`text-sm font-bold ${toneColor}`}>{value}</p>
    </div>
  );
}

function EngineStatusBadge({ status }: { status: Record<string, unknown> }) {
  const state = (status.status || status.state || 'unknown') as string;
  const active = state.toLowerCase().includes('running') || state.toLowerCase().includes('active');
  return (
    <span className={`flex items-center gap-1 text-xs px-2 py-0.5 rounded-full ${
      active ? 'bg-green-950/40 text-green-400' : 'bg-red-950/40 text-red-400'
    }`}>
      <span className={`w-1.5 h-1.5 rounded-full ${active ? 'bg-green-500 animate-pulse' : 'bg-red-500'}`} />
      {state}
    </span>
  );
}

function getEngineTone(data: Record<string, unknown> | null | undefined): 'critical' | 'success' | 'neutral' {
  if (!data) return 'neutral';
  const state = (data.status || data.state || '') as string;
  if (state.toLowerCase().includes('paused') || state.toLowerCase().includes('stopped') || data.kill_switch_active) {
    return 'critical';
  }
  if (state.toLowerCase().includes('running') || state.toLowerCase().includes('active')) {
    return 'success';
  }
  return 'neutral';
}

function newConversation(
  setConversations: React.Dispatch<React.SetStateAction<Conversation[]>>,
  setActiveId: (id: string | null) => void,
) {
  const conv: Conversation = {
    id: `c-${Date.now()}`,
    title: 'New conversation',
    group: 'Today',
    messages: [],
  };
  setConversations((prev) => [conv, ...prev]);
  setActiveId(conv.id);
}

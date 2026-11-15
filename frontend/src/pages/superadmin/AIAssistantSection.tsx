/**
 * AIAssistantSection — AI SuperAdmin Assistant integrated into the SuperAdminDashboard.
 *
 * This is NOT a new page. It is a new tab in the existing SuperAdminDashboard
 * (the "AI Assistant" tab alongside Overview, Users, ML/AI, Trading Engine, etc.).
 * All pre-existing charts and sections remain untouched.
 *
 * The section has three layers:
 *   1. **AI Chat** — streaming conversational assistant wired to POST /api/chat,
 *      with hub context so the AI knows what page the superadmin is on.
 *   2. **AI Capability Dashboard** — live visualizations of every AI Core
 *      endpoint: model chain, budget, capabilities registry, evals, council,
 *      departments, call history, cache, telemetry, self-context.
 *   3. **Quick Actions** — superadmin-level AI operations (model routing,
 *      eval promotion, capability checks) wired to aiCoreApi.
 *
 * Every AI capability the backend exposes is rendered here. The superadmin
 * is the primary user of AI capabilities.
 */

import React, { useState, useRef, useCallback, useEffect } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Sparkles, Brain, Bot, Send, Square, Copy, RefreshCw,
  Cpu, Coins, Layers3, ScrollText, Radio, Database,
  ShieldCheck, Activity, ChevronRight, Zap, Clock,
  CheckCircle2, AlertTriangle, XCircle, Info,
  Server, KeyRound, FileText, Users as UsersIcon,
  Layers, Gauge, TrendingUp, BarChart3, CircleDot,
  Eye, Calendar, Link2, History, Shield, ListChecks,
  Lock, Unlock, RotateCw, Play, Ban, ArrowRight,
  MessagesSquare, Brain as BrainIcon, Radar, Crosshair,
  GitBranch, Package, Terminal, HeartPulse, Bell, ClipboardCheck, Image,
} from 'lucide-react';
import {
  aiAssistantApi, aiCoreApi, superadminApi, safePlatformApi,
  memoryApi, aiNoticeApi, presenceSignalApi, brainIntelligenceApi,
} from '../../hooks/useApi';
import { useStore, selectUser } from '../../store';
import { usePolling } from '../../hooks/usePolling';
import {
  KpiTile, SectionCard, StatusBadge, ActionBtn,
  ErrorState, LoadingRows,
} from './ui';
import { extractApiError } from '../../lib/utils';
import { ActionBanner } from '../../components/ActionBanner';
import { ErrorBanner } from '../../components';

// ── Types ──────────────────────────────────────────────────────────────────

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  ts: number;
  servedBy?: string;
  notice?: string;
  failed?: boolean;
  streaming?: boolean;
}

interface SubTab {
  id: string;
  label: string;
  icon: React.ReactNode;
}

// ── Main Section ───────────────────────────────────────────────────────────

export default function AIAssistantSection() {
  const [subTab, setSubTab] = useState<string>('chat');
  const queryClient = useQueryClient();

  // Refresh all AI capability queries when the sub-tab changes or after actions
  const refreshAll = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ['ai-core'] });
    queryClient.invalidateQueries({ queryKey: ['superadmin'] });
  }, [queryClient]);

  const SUB_TABS: SubTab[] = [
    { id: 'chat', label: 'AI Chat', icon: <Bot size={15} /> },
    { id: 'chain', label: 'Model Chain', icon: <Layers3 size={15} /> },
    { id: 'budget', label: 'Budget', icon: <Coins size={15} /> },
    { id: 'capabilities', label: 'Capabilities', icon: <Layers size={15} /> },
    { id: 'evals', label: 'Evals', icon: <FileText size={15} /> },
    { id: 'council', label: 'Council', icon: <UsersIcon size={15} /> },
    { id: 'departments', label: 'Departments', icon: <Server size={15} /> },
    { id: 'telemetry', label: 'Telemetry', icon: <Activity size={15} /> },
    { id: 'calls', label: 'Call History', icon: <ScrollText size={15} /> },
    { id: 'cache', label: 'Cache', icon: <Database size={15} /> },
    { id: 'self', label: 'Self-Context', icon: <Gauge size={15} /> },
    { id: 'agents', label: 'Agents', icon: <Bot size={15} /> },
    { id: 'tasks', label: 'Tasks', icon: <ListChecks size={15} /> },
    { id: 'proposals', label: 'Proposals', icon: <GitBranch size={15} /> },
    { id: 'diagnostics', label: 'Diagnostics', icon: <Crosshair size={15} /> },
    { id: 'integrations', label: 'Integrations', icon: <Link2 size={15} /> },
    { id: 'model-health', label: 'Model Health', icon: <HeartPulse size={15} /> },
    { id: 'schedules', label: 'Schedules', icon: <Calendar size={15} /> },
    { id: 'memory', label: 'Memory', icon: <Database size={15} /> },
    { id: 'notices', label: 'Notices', icon: <Bell size={15} /> },
    { id: 'presence', label: 'Presence', icon: <Radar size={15} /> },
    { id: 'market', label: 'Market Intel', icon: <TrendingUp size={15} /> },
    { id: 'thread', label: 'Agent Thread', icon: <MessagesSquare size={15} /> },
    { id: 'defensive', label: 'Defensive', icon: <Shield size={15} /> },
    { id: 'review', label: 'Review Queue', icon: <ClipboardCheck size={15} /> },
    { id: 'vision', label: 'Vision', icon: <Eye size={15} /> },
  ];

  return (
    <div>
      {/* Sub-tab bar */}
      <div style={{ display: 'flex', gap: 2, flexWrap: 'wrap', marginBottom: 'var(--space-20)', borderBottom: '1px solid var(--border)', paddingBottom: 0 }}>
        {SUB_TABS.map((tab) => (
          <button
            key={tab.id}
            onClick={() => setSubTab(tab.id)}
            style={{
              display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
              padding: '8px 14px', borderRadius: '8px 8px 0 0',
              border: '1px solid transparent', borderBottom: 'none',
              marginBottom: '-1px',
              background: subTab === tab.id ? 'var(--surface)' : 'transparent',
              color: subTab === tab.id ? 'var(--text-strong)' : 'var(--text-muted)',
              fontSize: 'var(--fs-body)', fontWeight: 600,
              cursor: 'pointer', transition: 'all 0.15s',
              borderColor: subTab === tab.id ? 'var(--border)' : 'transparent',
            }}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {subTab === 'chat' && <AIChatPanel />}
      {subTab === 'chain' && <ModelChainPanel onRefresh={refreshAll} />}
      {subTab === 'budget' && <BudgetPanel />}
      {subTab === 'capabilities' && <CapabilitiesPanel />}
      {subTab === 'evals' && <EvalsPanel onRefresh={refreshAll} />}
      {subTab === 'council' && <CouncilPanel />}
      {subTab === 'departments' && <DepartmentsPanel />}
      {subTab === 'telemetry' && <TelemetryPanel />}
      {subTab === 'calls' && <CallsPanel />}
      {subTab === 'cache' && <CachePanel />}
      {subTab === 'self' && <SelfContextPanel />}
      {subTab === 'agents' && <AgentsPanel />}
      {subTab === 'tasks' && <TasksPanel />}
      {subTab === 'proposals' && <ProposalsPanel />}
      {subTab === 'diagnostics' && <DiagnosticsPanel />}
      {subTab === 'integrations' && <IntegrationsPanel />}
      {subTab === 'model-health' && <ModelHealthPanel />}
      {subTab === 'schedules' && <SchedulesPanel />}
      {subTab === 'memory' && <MemoryPanel />}
      {subTab === 'notices' && <NoticesPanel />}
      {subTab === 'presence' && <PresencePanel />}
      {subTab === 'market' && <MarketIntelPanel />}
      {subTab === 'thread' && <AgentThreadPanel />}
      {subTab === 'defensive' && <DefensivePanel />}
      {subTab === 'review' && <ReviewQueuePanel />}
      {subTab === 'vision' && <VisionPanel />}
    </div>
  );
}

// ── AI Chat Panel ──────────────────────────────────────────────────────────

function AIChatPanel() {
  const user = useStore(selectUser);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  const send = useCallback(async () => {
    const text = input.trim();
    if (!text || busy) return;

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
      streaming: true,
    };

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setInput('');
    setBusy(true);

    // Build hub context so the AI knows it's on the superadmin AI Assistant tab
    const hubContext = {
      page: {
        label: 'SuperAdmin AI Assistant',
        area: 'superadmin-dashboard',
        known: true,
        inspected: true,
        reason: 'Superadmin is viewing the AI Assistant tab in the Master Control Center.',
      },
      workspace: {
        surfaces: [
          { id: 'ai-assistant-chat', kind: 'chat', meaning: 'AI conversational assistant with full AI capability access', priority: 'high' },
          { id: 'model-chain', kind: 'dashboard', meaning: 'AI model routing and provider chain status', priority: 'medium' },
          { id: 'ai-budget', kind: 'dashboard', meaning: 'AI spend against ceilings', priority: 'medium' },
          { id: 'capabilities-registry', kind: 'dashboard', meaning: 'AI capability registry and readiness', priority: 'medium' },
        ],
      },
    };

    try {
      const resp = await aiAssistantApi.send(
        text,
        'superadmin-ai-assistant',
        undefined,
        undefined,
        hubContext as never,
      );
      const reply = resp.data;
      const content = reply.response || reply.reply || reply.content || 'No response received.';
      const servedBy = reply.provider
        ? `${reply.provider}${reply.model ? ` · ${reply.model}` : ''}`
        : undefined;
      const notice = reply.notice || undefined;

      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsg.id
            ? { ...m, content, servedBy, notice, streaming: false }
            : m
        )
      );
    } catch (err: unknown) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
        'Failed to get a response from the AI assistant.';
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsg.id
            ? { ...m, content: detail, failed: true, streaming: false }
            : m
        )
      );
    } finally {
      setBusy(false);
    }
  }, [input, busy]);

  const suggestions = [
    'What AI models are currently configured and what is the routing chain?',
    'How much AI budget has been spent and what is the headroom?',
    'Show me the current capability readiness and any gaps',
    'What is the latest eval result and can the canary be promoted?',
    'Summarize the department council readings',
    'How is the trading engine performing and is the kill switch active?',
  ];

  return (
    <div>
      {/* Greeting header */}
      <SectionCard
        title="AI SuperAdmin Assistant"
        icon={<Sparkles size={18} />}
        accent="var(--ai-model)"
        subtitle={
          <span style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)' }}>
            <span>Conversational AI · SuperAdmin scope</span>
            {user && <StatusBadge status={`${user.role}`} size="sm" />}
          </span>
        }
        actions={
          <button
            onClick={() => setMessages([])}
            className="inline-flex items-center gap-1 text-xs text-[var(--text-muted)] hover:text-[var(--text)] bg-transparent border-0 cursor-pointer"
          >
            <RefreshCw size={13} /> Clear
          </button>
        }
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {messages.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-30) 0' }}>
              <div style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 'var(--space-10)',
                marginBottom: 'var(--space-16)',
              }}>
                <Sparkles size={28} style={{ color: 'var(--ai-model)' }} />
                <h3 style={{ fontSize: 'var(--fs-title)', fontWeight: 700, color: 'var(--text-strong)', margin: 0 }}>
                  AI SuperAdmin Assistant
                </h3>
              </div>
              <p style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-body)', marginBottom: 'var(--space-20)' }}>
                Ask me anything about the platform's AI capabilities, model routing, budget, evals,
                and operations. I have full visibility into every AI Core endpoint.
              </p>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-10)', maxWidth: 700, margin: '0 auto' }}>
                {suggestions.map((s, i) => (
                  <button
                    key={i}
                    onClick={() => setInput(s)}
                    style={{
                      textAlign: 'left', padding: '12px 14px',
                      borderRadius: 10, border: '1px solid var(--border)',
                      background: 'var(--bg)', cursor: 'pointer',
                      color: 'var(--text-muted)', fontSize: 'var(--fs-label)',
                      transition: 'border-color 0.15s, background 0.15s',
                    }}
                    onMouseEnter={(e) => {
                      e.currentTarget.style.borderColor = 'var(--ai-model)';
                      e.currentTarget.style.background = 'var(--surface)';
                    }}
                    onMouseLeave={(e) => {
                      e.currentTarget.style.borderColor = 'var(--border)';
                      e.currentTarget.style.background = 'var(--bg)';
                    }}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div ref={scrollRef} style={{ maxHeight: 520, overflowY: 'auto', padding: '4px' }}>
              {messages.map((m) => (
                <ChatBubble key={m.id} message={m} />
              ))}
            </div>
          )}

          {/* Composer */}
          <div style={{
            display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-end',
            borderTop: '1px solid var(--border)', paddingTop: 'var(--space-12)', marginTop: 'var(--space-12)',
          }}>
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              placeholder="Ask about AI models, budget, evals, capabilities, or any platform operation…"
              rows={2}
              disabled={busy}
              style={{
                flex: 1, resize: 'none', padding: '10px 14px',
                borderRadius: 10, border: `1px solid ${busy ? 'var(--loss)' : 'var(--border-strong)'}`,
                background: 'var(--bg)', color: 'var(--text-strong)',
                fontSize: 'var(--fs-body)', outline: 'none',
                fontFamily: 'inherit',
              }}
            />
            <button
              onClick={busy ? undefined : send}
              disabled={busy || !input.trim()}
              style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                padding: '10px 18px', borderRadius: 10, border: 'none',
                background: busy ? 'var(--raised)' : 'var(--ai-model)',
                color: busy ? 'var(--text-muted)' : '#fff',
                cursor: busy || !input.trim() ? 'not-allowed' : 'pointer',
                fontWeight: 700, fontSize: 'var(--fs-body)',
                transition: 'opacity 0.15s',
              }}
            >
              {busy ? <Square size={16} /> : <Send size={16} />}
            </button>
          </div>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-6)' }}>
            Enter to send · Shift+Enter for newline · AI is scoped to your superadmin session
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

function ChatBubble({ message }: { message: ChatMessage }) {
  const isUser = message.role === 'user';
  return (
    <div style={{
      display: 'flex', justifyContent: isUser ? 'flex-end' : 'flex-start',
      marginBottom: 'var(--space-12)',
    }}>
      <div style={{
        maxWidth: '85%',
        padding: '10px 16px', borderRadius: 14,
        background: isUser ? 'var(--loss)' : 'var(--surface)',
        border: isUser ? 'none' : `1px solid ${isUser ? 'transparent' : 'var(--border-strong)'}`,
        borderTopRightRadius: isUser ? 4 : 14,
        borderTopLeftRadius: isUser ? 14 : 4,
        color: isUser ? '#fff' : 'var(--text-strong)',
        fontSize: 'var(--fs-body)', lineHeight: 1.5,
        whiteSpace: 'pre-wrap', overflowWrap: 'anywhere',
      }}>
        {!isUser && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', marginBottom: 'var(--space-6)' }}>
            <Bot size={14} style={{ color: 'var(--ai-model)' }} />
            <span style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)' }}>
              SuperAdmin AI Assistant
            </span>
          </div>
        )}
        <span>{message.content || (message.streaming ? 'Thinking…' : '')}</span>
        {!isUser && message.servedBy && !message.streaming && (
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-6)' }}>
            {message.servedBy}
          </div>
        )}
        {message.notice && (
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--warn)', marginTop: 'var(--space-6)' }}>
            {message.notice}
          </div>
        )}
        {message.failed && (
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', marginTop: 'var(--space-6)' }}>
            Failed — {message.content}
          </div>
        )}
      </div>
    </div>
  );
}

// ── Model Chain Panel ───────────────────────────────────────────────────────

function ModelChainPanel({ onRefresh }: { onRefresh: () => void }) {
  const chainQ = useQuery({
    queryKey: ['ai-core', 'chain'],
    queryFn: async () => (await aiCoreApi.chain()).data,
    refetchInterval: 30000,
  });

  const modelsQ = useQuery({
    queryKey: ['ai-core', 'models'],
    queryFn: async () => (await aiCoreApi.models()).data,
    refetchInterval: 60000,
  });

  if (chainQ.isLoading) return <LoadingRows rows={4} />;
  if (chainQ.isError) return <ErrorState message={extractApiError(chainQ.error, 'Failed to load model chain')} onRetry={() => chainQ.refetch()} />;

  const data = chainQ.data || {};
  const roles = (data.roles || []) as Array<{ role: string; legs: Array<{ model: string; provider?: string; local?: boolean; primary_reachable?: boolean }>; primary_reachable?: boolean; fallback_available?: boolean }>;
  const providers = (data.providers || {}) as Record<string, boolean>;
  const embedding = data.embedding as { provider?: string; model?: string } | null;
  const localRuntime = data.local_runtime as { started?: boolean; refusal?: string } | null;

  return (
    <div>
      <SectionCard
        title="AI Model Chain"
        icon={<Layers3 size={18} />}
        accent="var(--ai-model)"
        subtitle="Resolved routing chain per role, with provider reachability"
        actions={
          <ActionBtn onClick={onRefresh} label="Refresh" icon={<RefreshCw size={14} />} />
        }
      >
        {/* Summary KPIs */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-12)', padding: 'var(--space-16)', marginBottom: 'var(--space-16)' }}>
          <KpiTile label="Roles" value={roles.length} icon={<Layers3 size={20} />} accent="var(--ai-model)" />
          <KpiTile label="Providers Reachable" value={Object.values(providers).filter(Boolean).length} sub={`of ${Object.keys(providers).length}`} icon={<KeyRound size={20} />} accent="var(--gain)" />
          <KpiTile label="Local Inference" value={data.local_inference_enabled ? 'Enabled' : 'Disabled'} icon={<Server size={20} />} accent={data.local_inference_enabled ? 'var(--gain)' : 'var(--text-muted)'} />
          <KpiTile label="Embedding" value={embedding?.model || 'None'} icon={<Activity size={20} />} accent="var(--accent)" />
        </div>

        {/* Chain roles */}
        <div style={{ padding: '0 var(--space-16) var(--space-16)' }}>
          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Routing Chain by Role
          </h4>
          {roles.map((role) => (
            <div key={role.role} style={{
              background: 'var(--bg)', borderRadius: 10, border: '1px solid var(--border)',
              padding: 'var(--space-12)', marginBottom: 'var(--space-10)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-10)' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                  <Brain size={16} style={{ color: 'var(--ai-model)' }} />
                  <span style={{ fontWeight: 700, color: 'var(--text-strong)', textTransform: 'capitalize' }}>{role.role}</span>
                </div>
                <div style={{ display: 'flex', gap: 'var(--space-8)', fontSize: 'var(--fs-label)' }}>
                  {role.primary_reachable && <span style={{ color: 'var(--gain)' }}>Primary ✓</span>}
                  {role.fallback_available && <span style={{ color: 'var(--info)' }}>Fallback ✓</span>}
                </div>
              </div>
              <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
                {role.legs.map((leg, i) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
                    padding: '6px 12px', borderRadius: 8,
                    background: 'var(--surface)', border: `1px solid ${leg.primary_reachable ? 'var(--gain)' : 'var(--border)'}`,
                    fontSize: 'var(--fs-label)',
                  }}>
                    <CircleDot size={12} style={{
                      color: leg.local ? 'var(--ai-model)' : (leg.primary_reachable ? 'var(--gain)' : 'var(--text-faint)'),
                    }} />
                    <span style={{ color: 'var(--text-strong)' }}>{leg.model}</span>
                    {leg.provider && <span style={{ color: 'var(--text-faint)' }}>· {leg.provider}</span>}
                    {leg.local && <span style={{ color: 'var(--ai-model)', fontSize: 'var(--fs-2xs)', fontWeight: 700 }}>LOCAL</span>}
                    {leg.primary_reachable && <CheckCircle2 size={12} style={{ color: 'var(--gain)' }} />}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>

        {/* Provider reachability */}
        <div style={{ padding: '0 var(--space-16) var(--space-16)' }}>
          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Provider Reachability
          </h4>
          <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
            {Object.entries(providers).map(([name, ok]) => (
              <div key={name} style={{
                display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
                padding: '6px 12px', borderRadius: 8,
                background: 'var(--surface)', border: `1px solid ${ok ? 'var(--gain)' : 'var(--loss)'}`,
                fontSize: 'var(--fs-label)',
              }}>
                <span style={{
                  width: 8, height: 8, borderRadius: '50%',
                  background: ok ? 'var(--gain)' : 'var(--loss)',
                }} />
                <span style={{ color: 'var(--text-strong)' }}>{name}</span>
                <span style={{ color: ok ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-2xs)' }}>
                  {ok ? 'reachable' : 'unreachable'}
                </span>
              </div>
            ))}
          </div>
          {localRuntime && !localRuntime.started && localRuntime.refusal && (
            <div style={{
              marginTop: 'var(--space-10)', padding: '8px 12px', borderRadius: 8,
              background: 'var(--bg)', border: '1px solid var(--border)',
              fontSize: 'var(--fs-label)', color: 'var(--text-muted)',
            }}>
              Local runtime: {localRuntime.refusal}
            </div>
          )}
        </div>

        {/* Vendor models */}
        {modelsQ.data && (
          <div style={{ padding: '0 var(--space-16) var(--space-16)' }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
              Available Models ({modelsQ.data.total_models || 0})
            </h4>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: 'var(--space-10)' }}>
              {(modelsQ.data.providers as Array<{ provider: string; configured?: boolean; models?: Array<{ id: string }>; circuit?: string }> || []).map((p) => (
                <div key={p.provider} style={{
                  background: 'var(--bg)', borderRadius: 10, border: '1px solid var(--border)',
                  padding: 'var(--space-12)',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-8)' }}>
                    <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{p.provider}</span>
                    {p.configured ? (
                      <StatusBadge status="configured" size="sm" />
                    ) : (
                      <StatusBadge status="unconfigured" size="sm" />
                    )}
                  </div>
                  <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-4)' }}>
                    {(p.models || []).slice(0, 5).map((m, i) => (
                      <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                        <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--ai-model)' }} />
                        {m.id}
                      </div>
                    ))}
                    {(p.models || []).length > 5 && (
                      <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>
                        +{p.models!.length - 5} more
                      </span>
                    )}
                    {p.circuit && (
                      <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginTop: 'var(--space-4)' }}>
                        Circuit: {p.circuit}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </SectionCard>
    </div>
  );
}

// ── Budget Panel ────────────────────────────────────────────────────────────

function BudgetPanel() {
  const budgetQ = useQuery({
    queryKey: ['ai-core', 'budget'],
    queryFn: async () => (await aiCoreApi.budget()).data,
    refetchInterval: 30000,
  });

  if (budgetQ.isLoading) return <LoadingRows rows={3} />;
  if (budgetQ.isError) return <ErrorState message={extractApiError(budgetQ.error, 'Failed to load budget')} onRetry={() => budgetQ.refetch()} />;

  const data = budgetQ.data || {};
  const spent = data.spent_usd || 0;
  const ceiling = data.per_operator_ceiling_usd || 0;
  const headroom = data.headroom_usd || 0;
  const pct = ceiling > 0 ? Math.min((spent / ceiling) * 100, 100) : 0;
  const operators = (data.operators || {}) as Record<string, number>;
  const globalSpent = data.global_spent_usd;
  const globalCeiling = data.global_ceiling_usd;
  const globalPct = globalCeiling && globalCeiling > 0 ? Math.min((globalSpent / globalCeiling) * 100, 100) : 0;

  const tone = pct > 80 ? 'var(--loss)' : pct > 60 ? 'var(--warn)' : 'var(--gain)';

  return (
    <div>
      <SectionCard
        title="AI Budget"
        icon={<Coins size={18} />}
        accent="var(--warn)"
        subtitle={`Scope: ${data.scope || 'self'}`}
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            <KpiTile label="Spent" value={`$${spent.toFixed(4)}`} icon={<Coins size={20} />} accent="var(--warn)" />
            <KpiTile label="Ceiling" value={`$${ceiling.toFixed(2)}`} icon={<TrendingUp size={20} />} accent="var(--text-muted)" />
            <KpiTile label="Headroom" value={`$${headroom.toFixed(4)}`} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
            <KpiTile label="Usage" value={`${pct.toFixed(1)}%`} icon={<Gauge size={20} />} accent={tone} />
          </div>

          {/* Usage bar */}
          <div style={{ marginBottom: 'var(--space-20)' }}>
            <div style={{ height: 10, background: 'var(--raised)', borderRadius: 5, overflow: 'hidden', marginBottom: 'var(--space-6)' }}>
              <div style={{ height: '100%', width: `${pct}%`, background: tone, borderRadius: 5, transition: 'width 0.5s' }} />
            </div>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
              <span>{pct.toFixed(1)}% of ceiling</span>
              <span>{headroom > 0 ? `$${headroom.toFixed(4)} remaining` : 'At ceiling'}</span>
            </div>
          </div>

          {/* Global budget (superadmin) */}
          {globalSpent !== undefined && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Platform-Wide Spend
              </h4>
              <div style={{ marginBottom: 'var(--space-20)' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-6)' }}>
                  <span style={{ fontSize: 'var(--fs-body)', color: 'var(--text-strong)', fontWeight: 600 }}>
                    ${globalSpent.toFixed(4)} / ${globalCeiling.toFixed(2)}
                  </span>
                  <span style={{ fontSize: 'var(--fs-label)', color: tone }}>{globalPct.toFixed(1)}%</span>
                </div>
                <div style={{ height: 10, background: 'var(--raised)', borderRadius: 5, overflow: 'hidden' }}>
                  <div style={{ height: '100%', width: `${globalPct}%`, background: tone, borderRadius: 5 }} />
                </div>
              </div>
            </>
          )}

          {/* Per-operator breakdown */}
          {operators && Object.keys(operators).length > 0 && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Per-Operator Spend
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {Object.entries(operators)
                  .sort((a, b) => b[1] - a[1])
                  .map(([op, amt]) => {
                    const opPct = ceiling > 0 ? Math.min((amt / ceiling) * 100, 100) : 0;
                    const opTone = opPct > 80 ? 'var(--loss)' : opPct > 60 ? 'var(--warn)' : 'var(--gain)';
                    return (
                      <div key={op} style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)' }}>
                        <div style={{ flex: 1, minWidth: 0 }}>
                          <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                            <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{op}</span>
                            <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>${amt.toFixed(4)}</span>
                          </div>
                          <div style={{ height: 5, background: 'var(--raised)', borderRadius: 3, overflow: 'hidden' }}>
                            <div style={{ height: '100%', width: `${opPct}%`, background: opTone, borderRadius: 3 }} />
                          </div>
                        </div>
                      </div>
                    );
                  })}
              </div>
            </>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Capabilities Panel ──────────────────────────────────────────────────────

function CapabilitiesPanel() {
  const registryQ = useQuery({
    queryKey: ['ai-core', 'capability-registry'],
    queryFn: async () => (await aiCoreApi.capabilityRegistry()).data,
    refetchInterval: 60000,
  });

  const readinessQ = useQuery({
    queryKey: ['ai-core', 'capability-readiness'],
    queryFn: async () => (await aiCoreApi.capabilityReadiness()).data,
    refetchInterval: 60000,
  });

  const appQ = useQuery({
    queryKey: ['ai-core', 'app-surface'],
    queryFn: async () => (await aiCoreApi.appSurface()).data,
    refetchInterval: 60000,
  });

  if (registryQ.isLoading) return <LoadingRows rows={4} />;

  const reg = registryQ.data || {};
  const readiness = readinessQ.data || {};
  const app = appQ.data || {};

  return (
    <div>
      {/* Registry */}
      <SectionCard
        title="AI Capability Registry"
        icon={<Layers size={18} />}
        accent="var(--ai-model)"
        subtitle="What the AI Hub specification asks for, and how much is real"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            <KpiTile label="Total" value={reg.total ?? '—'} icon={<Layers size={20} />} accent="var(--ai-model)" />
            <KpiTile label="Verified" value={reg.verified ?? '—'} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
            <KpiTile label="Live" value={reg.live ?? '—'} icon={<Zap size={20} />} accent="var(--gain)" />
            <KpiTile label="Discrepancies" value={(reg.discrepancies || []).length} icon={<AlertTriangle size={20} />} accent={(reg.discrepancies || []).length > 0 ? 'var(--loss)' : 'var(--gain)'} />
          </div>

          {/* Registry entries */}
          {Array.isArray(reg.capabilities) && (reg.capabilities as Array<{ id?: string; name?: string; verified?: boolean; live?: boolean; section?: string }>).length > 0 && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Capabilities ({(reg.capabilities as unknown[]).length})
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-6)' }}>
                {(reg.capabilities as Array<{ id?: string; name?: string; verified?: boolean; live?: boolean; section?: string }>).slice(0, 30).map((cap, i) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                    padding: '8px 12px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <span style={{ flex: 1, fontSize: 'var(--fs-label)', color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {cap.name || cap.id || `Capability ${i + 1}`}
                    </span>
                    {cap.section && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>§{cap.section}</span>}
                    {cap.live && <span style={{ color: 'var(--gain)' }}><CheckCircle2 size={14} /></span>}
                    {cap.verified && <span style={{ color: 'var(--info)' }}><CheckCircle2 size={14} /></span>}
                  </div>
                ))}
              </div>
              {(reg.capabilities as unknown[]).length > 30 && (
                <div style={{ textAlign: 'center', fontSize: 'var(--fs-label)', color: 'var(--text-faint)', padding: 'var(--space-10)' }}>
                  +{(reg.capabilities as unknown[]).length - 30} more capabilities
                </div>
              )}
            </>
          )}

          {/* Discrepancies */}
          {Array.isArray(reg.discrepancies) && reg.discrepancies.length > 0 && (
            <div style={{ marginTop: 'var(--space-16)' }}>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--loss)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                Discrepancies ({reg.discrepancies.length})
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {(reg.discrepancies as unknown[]).map((d: unknown, i: number) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                    padding: '8px 12px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--loss)',
                    fontSize: 'var(--fs-label)', color: 'var(--loss)',
                  }}>
                    <XCircle size={14} />
                    <span>{String(d)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </SectionCard>

      {/* Readiness */}
      <SectionCard
        title="Capability Readiness"
        icon={<Gauge size={18} />}
        accent="var(--accent)"
        subtitle="Per-capability readiness dimensions, without collapsing unknowns into success"
      >
        {readinessQ.isLoading ? (
          <LoadingRows rows={3} />
        ) : readinessQ.isError ? (
          <ErrorState message={extractApiError(readinessQ.error, 'Failed to load readiness')} onRetry={() => readinessQ.refetch()} />
        ) : (
          <div style={{ padding: 'var(--space-16)' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
              <KpiTile label="Total" value={readiness.total ?? '—'} icon={<Gauge size={20} />} accent="var(--accent)" />
              <KpiTile label="Measured" value={readiness.production_reachability_measured ?? '—'} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
              <KpiTile label="Unknown" value={readiness.production_reachability_unknown ?? '—'} icon={<Info size={20} />} accent="var(--text-muted)" />
              <KpiTile label="Invalid Vectors" value={Object.keys(readiness.invalid_vectors || {}).length} icon={<AlertTriangle size={20} />} accent={Object.keys(readiness.invalid_vectors || {}).length > 0 ? 'var(--loss)' : 'var(--gain)'} />
            </div>

            {Array.isArray(readiness.capabilities) && (readiness.capabilities as Array<{ id?: string; production_reachability?: string }>).length > 0 && (
              <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-6)' }}>
                {(readiness.capabilities as Array<{ id?: string; production_reachability?: string; dimensions?: Record<string, string> }>).slice(0, 20).map((cap, i) => {
                  const reach = cap.production_reachability || 'unknown';
                  const tone = reach === 'production' ? 'var(--gain)' : reach === 'unknown' ? 'var(--text-muted)' : 'var(--warn)';
                  return (
                    <div key={i} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                      padding: '8px 12px', borderRadius: 8,
                      background: 'var(--bg)', border: '1px solid var(--border)',
                    }}>
                      <span style={{ flex: 1, fontSize: 'var(--fs-label)', color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {cap.id || `Capability ${i + 1}`}
                      </span>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${tone}22`, color: tone, fontWeight: 600,
                      }}>
                        {reach}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </SectionCard>

      {/* App Surface */}
      <SectionCard
        title="Application Surface"
        icon={<Server size={18} />}
        accent="var(--link)"
        subtitle="What the PLATFORM can do, derived from the running route table"
      >
        {appQ.isLoading ? (
          <LoadingRows rows={3} />
        ) : appQ.isError ? (
          <ErrorState message={extractApiError(appQ.error, 'Failed to load app surface')} onRetry={() => appQ.refetch()} />
        ) : (
          <div style={{ padding: 'var(--space-16)' }}>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
              <KpiTile label="Routes" value={app.routes ?? app.total_routes ?? '—'} icon={<Server size={20} />} accent="var(--link)" />
              <KpiTile label="Visible" value={app.visible ?? '—'} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
              <KpiTile label="Invokable" value={app.invokable ?? app.invokable_count ?? '—'} icon={<Zap size={20} />} accent="var(--ai-model)" />
              <KpiTile label="Tools" value={app.tools ?? app.tool_count ?? '—'} icon={<Layers3 size={20} />} accent="var(--accent)" />
            </div>
            <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
              Discovery is not capability. Visible and invokable are reported separately — knowing a route
              exists does not imply the AI can invoke it. Execution stays behind the tool bus.
            </p>
          </div>
        )}
      </SectionCard>
    </div>
  );
}

// ── Evals Panel ─────────────────────────────────────────────────────────────

function EvalsPanel({ onRefresh }: { onRefresh: () => void }) {
  const evalsQ = useQuery({
    queryKey: ['ai-core', 'evals'],
    queryFn: async () => (await aiCoreApi.evals()).data,
    refetchInterval: 60000,
  });

  if (evalsQ.isLoading) return <LoadingRows rows={3} />;
  if (evalsQ.isError) return <ErrorState message={extractApiError(evalsQ.error, 'Failed to load evals')} onRetry={() => evalsQ.refetch()} />;

  const data = evalsQ.data || {};
  const report = data.report as { score?: number; total?: number; passed?: number; failed_case_ids?: string[]; ran_at?: string } | null;
  const allowed = data.promotion_allowed as boolean | null;
  const detail = data.promotion_detail as string | null;

  return (
    <div>
      <SectionCard
        title="AI Eval Report"
        icon={<FileText size={18} />}
        accent="var(--ai-model)"
        subtitle={`Promotion gate: ${data.gate_target || 'canary'}`}
        actions={<ActionBtn onClick={onRefresh} label="Refresh" icon={<RefreshCw size={14} />} />}
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Promotion gate */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 'var(--space-12)',
            padding: 'var(--space-16)', borderRadius: 10,
            background: allowed ? 'var(--bg)' : 'var(--bg)',
            border: `1px solid ${allowed ? 'var(--gain)' : 'var(--loss)'}`,
            marginBottom: 'var(--space-20)',
          }}>
            {allowed ? <CheckCircle2 size={28} style={{ color: 'var(--gain)' }} /> : <XCircle size={28} style={{ color: 'var(--loss)' }} />}
            <div>
              <div style={{ fontWeight: 700, color: allowed ? 'var(--gain)' : 'var(--loss)', fontSize: 'var(--fs-title)' }}>
                {allowed ? 'Promotion Allowed' : 'Promotion Blocked'}
              </div>
              <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
                {detail || (allowed ? 'The canary may be promoted to production.' : 'The eval gate refuses this promotion.')}
              </div>
            </div>
          </div>

          {/* Report summary */}
          {report ? (
            <div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-16)' }}>
                <KpiTile label="Score" value={report.score ?? '—'} icon={<TrendingUp size={20} />} accent="var(--ai-model)" />
                <KpiTile label="Total Cases" value={report.total ?? '—'} icon={<FileText size={20} />} accent="var(--text-muted)" />
                <KpiTile label="Passed" value={report.passed ?? '—'} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
                <KpiTile label="Failed" value={(report.failed_case_ids || []).length} icon={<XCircle size={20} />} accent={(report.failed_case_ids || []).length > 0 ? 'var(--loss)' : 'var(--gain)'} />
              </div>

              {report.ran_at && (
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginBottom: 'var(--space-12)' }}>
                  Last run: {new Date(report.ran_at).toLocaleString()}
                </div>
              )}

              {report.failed_case_ids && report.failed_case_ids.length > 0 && (
                <div>
                  <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--loss)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                    Failed Cases
                  </h4>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-6)' }}>
                    {report.failed_case_ids.map((id, i) => (
                      <span key={i} style={{
                        padding: '4px 10px', borderRadius: 6,
                        background: 'var(--bg)', border: '1px solid var(--loss)',
                        fontSize: 'var(--fs-label)', color: 'var(--loss)', fontFamily: 'monospace',
                      }}>
                        {id}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div style={{
              padding: 'var(--space-20)', borderRadius: 10,
              background: 'var(--bg)', border: '1px solid var(--border)',
              textAlign: 'center', color: 'var(--text-muted)',
            }}>
              <AlertTriangle size={24} style={{ margin: '0 auto var(--space-10)', color: 'var(--warn)' }} />
              No eval report has been generated. The gate fails closed — promotion is blocked
              until a report exists.
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Council Panel ───────────────────────────────────────────────────────────

function CouncilPanel() {
  const councilQ = useQuery({
    queryKey: ['ai-core', 'council'],
    queryFn: async () => (await aiCoreApi.council()).data,
    refetchInterval: 60000,
  });

  if (councilQ.isLoading) return <LoadingRows rows={4} />;
  if (councilQ.isError) return <ErrorState message={extractApiError(councilQ.error, 'Failed to load council')} onRetry={() => councilQ.refetch()} />;

  const data = councilQ.data || {};
  const readings = (data.readings || []) as Array<{ department?: string; status?: string; value?: unknown; reason?: string }>;
  const counts = (data.counts || {}) as Record<string, number>;
  const synthesis = data.synthesis as string | null;

  return (
    <div>
      <SectionCard
        title="AI Department Council"
        icon={<UsersIcon size={18} />}
        accent="var(--ai-model)"
        subtitle={councilQ.data?.cached ? 'Cached (60s TTL)' : 'Live department readings'}
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Synthesis */}
          {synthesis && (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--bg)', border: '1px solid var(--ai-model)',
              marginBottom: 'var(--space-20)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                <Brain size={16} style={{ color: 'var(--ai-model)' }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-body)' }}>
                  Council Synthesis
                </span>
              </div>
              <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>
                {synthesis}
              </p>
            </div>
          )}

          {/* Counts */}
          {Object.keys(counts).length > 0 && (
            <div style={{ display: 'flex', gap: 'var(--space-16)', marginBottom: 'var(--space-20)', flexWrap: 'wrap' }}>
              {Object.entries(counts).map(([key, val]) => (
                <div key={key} style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
                  fontSize: 'var(--fs-label)',
                }}>
                  <span style={{ color: 'var(--text-muted)' }}>{key}:</span>
                  <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{val}</span>
                </div>
              ))}
            </div>
          )}

          {/* Readings */}
          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Department Readings ({readings.length})
          </h4>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-10)' }}>
            {readings.map((r, i) => {
              const status = r.status || 'unknown';
              const tone = status === 'clear' ? 'var(--gain)' : status === 'unknown' ? 'var(--text-muted)' : 'var(--warn)';
              return (
                <div key={i} style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                  padding: '10px 14px', borderRadius: 10,
                  background: 'var(--bg)', border: `1px solid ${tone}44`,
                }}>
                  <Server size={14} style={{ color: tone }} />
                  <span style={{ flex: 1, fontWeight: 600, color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}>
                    {r.department || `Reading ${i + 1}`}
                  </span>
                  {r.value !== undefined && r.value !== null && (
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', fontFamily: 'monospace' }}>
                      {String(r.value).slice(0, 60)}
                    </span>
                  )}
                  <span style={{
                    fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                    background: `${tone}22`, color: tone, fontWeight: 600,
                  }}>
                    {status}
                  </span>
                  {r.reason && (
                    <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>
                      {r.reason}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Departments Panel ───────────────────────────────────────────────────────

function DepartmentsPanel() {
  const deptQ = useQuery({
    queryKey: ['ai-core', 'departments'],
    queryFn: async () => (await aiCoreApi.departments()).data,
    refetchInterval: 60000,
  });

  if (deptQ.isLoading) return <LoadingRows rows={4} />;
  if (deptQ.isError) return <ErrorState message={extractApiError(deptQ.error, 'Failed to load departments')} onRetry={() => deptQ.refetch()} />;

  const data = deptQ.data || {};
  const departments = (data.departments || []) as Array<{ key: string; name: string; state?: string; actions?: unknown[] }>;
  const drawable = (data.drawable || []) as string[];

  return (
    <div>
      <SectionCard
        title="AI Department Directory"
        icon={<Server size={18} />}
        accent="var(--accent)"
        subtitle={`${departments.length} departments · ${data.actions_implemented || 0}/${data.actions_declared || 0} actions wired`}
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(180px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            <KpiTile label="Departments" value={departments.length} icon={<Server size={20} />} accent="var(--accent)" />
            <KpiTile label="Drawable" value={drawable.length} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
            <KpiTile label="Actions Declared" value={data.actions_declared ?? '—'} icon={<Layers3 size={20} />} accent="var(--text-muted)" />
            <KpiTile label="Actions Implemented" value={data.actions_implemented ?? '—'} icon={<Zap size={20} />} accent="var(--ai-model)" />
          </div>

          {/* Department tiles */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 'var(--space-12)' }}>
            {departments.map((dept) => {
              const isDrawable = drawable.includes(dept.key);
              const tone = dept.state === 'running' ? 'var(--gain)' : 'var(--text-muted)';
              return (
                <div key={dept.key} style={{
                  background: 'var(--bg)', borderRadius: 12,
                  border: `1px solid ${isDrawable ? 'var(--gain)' : 'var(--border)'}`,
                  padding: 'var(--space-16)',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-8)' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                      <Server size={16} style={{ color: tone }} />
                      <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{dept.name}</span>
                    </div>
                    <span style={{
                      fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                      background: `${tone}22`, color: tone, fontWeight: 600,
                    }}>
                      {dept.state || 'unknown'}
                    </span>
                  </div>
                  <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', fontFamily: 'monospace' }}>
                    {dept.key}
                  </div>
                  {Array.isArray(dept.actions) && (
                    <div style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)' }}>
                      {dept.actions.length} action(s)
                    </div>
                  )}
                  {isDrawable && (
                    <div style={{ marginTop: 'var(--space-8)', fontSize: 'var(--fs-2xs)', color: 'var(--gain)' }}>
                      ✓ Drawable (all actions handled)
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Telemetry Panel ─────────────────────────────────────────────────────────

function TelemetryPanel() {
  const teleQ = useQuery({
    queryKey: ['ai-core', 'telemetry'],
    queryFn: async () => (await aiCoreApi.telemetry()).data,
    refetchInterval: 15000,
  });

  if (teleQ.isLoading) return <LoadingRows rows={4} />;
  if (teleQ.isError) return <ErrorState message={extractApiError(teleQ.error, 'Failed to load telemetry')} onRetry={() => teleQ.refetch()} />;

  const data = teleQ.data || {};

  // Flatten telemetry data into key-value pairs for display
  const entries = Object.entries(data).filter(([k]) => k !== 'calls');

  return (
    <div>
      <SectionCard
        title="AI Telemetry"
        icon={<Activity size={18} />}
        accent="var(--link)"
        subtitle="Live call, latency and throughput metrics"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {entries.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No telemetry data available
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-8)' }}>
              {entries.map(([key, val]) => (
                <div key={key} style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  padding: '10px 14px', borderRadius: 8,
                  background: 'var(--bg)', border: '1px solid var(--border)',
                }}>
                  <span style={{
                    fontSize: 'var(--fs-label)', color: 'var(--text-muted)',
                    textTransform: 'capitalize', fontWeight: 600,
                  }}>
                    {key.replace(/_/g, ' ')}
                  </span>
                  <span style={{
                    fontSize: 'var(--fs-label)', color: 'var(--text-strong)',
                    fontFamily: 'monospace', fontWeight: 700,
                  }}>
                    {typeof val === 'number'
                      ? val.toFixed(val < 1 ? 4 : 2)
                      : String(val)}
                  </span>
                </div>
              ))}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Call History Panel ──────────────────────────────────────────────────────

function CallsPanel() {
  const callsQ = useQuery({
    queryKey: ['ai-core', 'calls'],
    queryFn: async () => (await aiCoreApi.calls(50)).data,
    refetchInterval: 30000,
  });

  if (callsQ.isLoading) return <LoadingRows rows={5} />;
  if (callsQ.isError) return <ErrorState message={extractApiError(callsQ.error, 'Failed to load call history')} onRetry={() => callsQ.refetch()} />;

  const data = callsQ.data || {};
  const calls = (data.calls || data.records || []) as Array<{
    id?: string; model?: string; provider?: string;
    served_by?: string | null; latency_ms?: number;
    created_at?: string; mode?: string;
  }>;

  return (
    <div>
      <SectionCard
        title="AI Call History"
        icon={<ScrollText size={18} />}
        accent="var(--link)"
        subtitle="Recent model calls. Prompts are SHA-256 digests, never text."
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {calls.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No calls recorded yet
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
              {calls.map((c, i) => {
                const served = c.served_by !== null && c.served_by !== undefined;
                const tone = served ? 'var(--gain)' : 'var(--loss)';
                return (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: `1px solid var(--border)`,
                  }}>
                    {served ? <CheckCircle2 size={14} style={{ color: tone }} /> : <XCircle size={14} style={{ color: tone }} />}
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {c.model || c.provider || 'Unknown model'}
                      </div>
                      <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>
                        {c.created_at ? new Date(c.created_at).toLocaleString() : ''}
                        {c.mode && ` · ${c.mode}`}
                      </div>
                    </div>
                    {c.latency_ms !== undefined && (
                      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', fontFamily: 'monospace' }}>
                        {c.latency_ms}ms
                      </span>
                    )}
                    <span style={{
                      fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                      background: `${tone}22`, color: tone, fontWeight: 600,
                    }}>
                      {served ? 'served' : 'unserved'}
                    </span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Cache Panel ─────────────────────────────────────────────────────────────

function CachePanel() {
  const cacheQ = useQuery({
    queryKey: ['ai-core', 'cache'],
    queryFn: async () => (await aiCoreApi.cache()).data,
    refetchInterval: 30000,
  });

  if (cacheQ.isLoading) return <LoadingRows rows={3} />;
  if (cacheQ.isError) return <ErrorState message={extractApiError(cacheQ.error, 'Failed to load cache stats')} onRetry={() => cacheQ.refetch()} />;

  const data = cacheQ.data || {};
  const installed = data.installed !== false && data.enabled !== false;

  return (
    <div>
      <SectionCard
        title="AI Response Cache"
        icon={<Database size={18} />}
        accent={installed ? 'var(--gain)' : 'var(--text-muted)'}
        subtitle={installed ? 'Cache installed and active' : 'Cache not installed'}
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {!installed ? (
            <div style={{
              padding: 'var(--space-20)', borderRadius: 10,
              background: 'var(--bg)', border: '1px solid var(--border)',
              textAlign: 'center', color: 'var(--text-muted)',
            }}>
              <Database size={24} style={{ margin: '0 auto var(--space-10)', color: 'var(--text-faint)' }} />
              No response cache is installed. Model responses are not cached.
            </div>
          ) : (
            <>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)' }}>
                {Object.entries(data).map(([key, val]) => (
                  <KpiTile
                    key={key}
                    label={key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}
                    value={typeof val === 'number' ? val.toLocaleString() : String(val)}
                    icon={<Database size={20} />}
                    accent="var(--gain)"
                  />
                ))}
              </div>
            </>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Self-Context Panel ──────────────────────────────────────────────────────

function SelfContextPanel() {
  const ctxQ = useQuery({
    queryKey: ['ai-core', 'self-context'],
    queryFn: async () => (await aiCoreApi.selfContext()).data,
    refetchInterval: 30000,
  });

  const calibQ = useQuery({
    queryKey: ['ai-core', 'self-calibration'],
    queryFn: async () => (await aiCoreApi.selfCalibration()).data,
    refetchInterval: 30000,
  });

  const depthsQ = useQuery({
    queryKey: ['ai-core', 'self-depths'],
    queryFn: async () => (await aiCoreApi.selfDepths()).data,
    refetchInterval: 30000,
  });

  if (ctxQ.isLoading || calibQ.isLoading || depthsQ.isLoading) return <LoadingRows rows={4} />;

  return (
    <div>
      <SectionCard
        title="AI Self-Context"
        icon={<Gauge size={18} />}
        accent="var(--ai-model)"
        subtitle="What the AI Core knows about its own runtime state"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Self context */}
          {ctxQ.isLoading ? (
            <LoadingRows rows={3} />
          ) : ctxQ.isError ? (
            <ErrorState message={extractApiError(ctxQ.error, 'Failed to load self-context')} onRetry={() => ctxQ.refetch()} />
          ) : (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Runtime Context
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
                {Object.entries(ctxQ.data || {}).map(([key, val]) => (
                  <div key={key} style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', fontWeight: 600, textTransform: 'capitalize' }}>
                      {key.replace(/_/g, ' ')}
                    </span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>
                      {typeof val === 'boolean' ? (val ? 'true' : 'false') : String(val)}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}

          {/* Calibration */}
          {calibQ.data && Object.keys(calibQ.data).length > 0 && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Calibration
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(160px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
                {Object.entries(calibQ.data).slice(0, 8).map(([key, val]) => (
                  <KpiTile
                    key={key}
                    label={key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}
                    value={typeof val === 'number' ? val.toFixed(4) : String(val)}
                    icon={<Gauge size={20} />}
                    accent="var(--accent)"
                  />
                ))}
              </div>
            </>
          )}

          {/* Depths */}
          {depthsQ.data && Object.keys(depthsQ.data).length > 0 && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Reasoning Depths
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-8)' }}>
                {Object.entries(depthsQ.data).map(([key, val]) => (
                  <div key={key} style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', fontWeight: 600, textTransform: 'capitalize' }}>
                      {key.replace(/_/g, ' ')}
                    </span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>
                      {typeof val === 'number' ? val.toFixed(2) : String(val)}
                    </span>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Agents Panel ────────────────────────────────────────────────────────────

function AgentsPanel() {
  const ovQ = useQuery({
    queryKey: ['safe-platform', 'overview'],
    queryFn: async () => (await safePlatformApi.overview()).data,
    refetchInterval: 30000,
  });

  if (ovQ.isLoading) return <LoadingRows rows={4} />;
  if (ovQ.isError) return <ErrorState message={extractApiError(ovQ.error, 'Failed to load agents')} onRetry={() => ovQ.refetch()} />;

  const data = ovQ.data as {
    agents?: Array<{ id?: string; name?: string; role?: string; capabilities?: string[]; description?: string }>;
    models?: Array<{ id?: string; name?: string; role?: string }>;
    capabilities?: Record<string, boolean>;
    paper_mode?: boolean;
    pending_proposals?: number;
  };
  const agents = data.agents || [];
  const models = data.models || [];
  const caps = data.capabilities || {};

  return (
    <div>
      <SectionCard
        title="AI Agents & Safe Platform"
        icon={<Bot size={18} />}
        accent="var(--ai-model)"
        subtitle="Available AI agents, models, and platform capabilities"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap', marginBottom: 'var(--space-20)' }}>
            {Object.entries(caps).map(([key, val]) => {
              const tone = val ? 'var(--gain)' : 'var(--loss)';
              return (
                <div key={key} style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
                  padding: '6px 12px', borderRadius: 8,
                  background: 'var(--bg)', border: `1px solid ${tone}44`,
                  fontSize: 'var(--fs-label)',
                }}>
                  {val ? <CheckCircle2 size={14} style={{ color: tone }} /> : <XCircle size={14} style={{ color: tone }} />}
                  <span style={{ color: 'var(--text-strong)', textTransform: 'capitalize' }}>{key.replace(/_/g, ' ')}</span>
                </div>
              );
            })}
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            <KpiTile label="Agents" value={agents.length} icon={<Bot size={20} />} accent="var(--ai-model)" />
            <KpiTile label="Models" value={models.length} icon={<Layers3 size={20} />} accent="var(--accent)" />
            <KpiTile label="Paper Mode" value={data.paper_mode ? 'On' : 'Off'} icon={<FileText size={20} />} accent={data.paper_mode ? 'var(--gain)' : 'var(--warn)'} />
            <KpiTile label="Pending Proposals" value={data.pending_proposals ?? 0} icon={<GitBranch size={20} />} accent="var(--warn)" />
          </div>

          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Agents ({agents.length})
          </h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            {agents.map((a, i) => (
              <div key={i} style={{
                background: 'var(--bg)', borderRadius: 12,
                border: '1px solid var(--border)', padding: 'var(--space-16)',
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                  <Bot size={16} style={{ color: 'var(--ai-model)' }} />
                  <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{a.name || a.id || `Agent ${i + 1}`}</span>
                </div>
                {a.role && <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', fontFamily: 'monospace', marginBottom: 'var(--space-6)' }}>{a.role}</div>}
                {a.description && <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-8)' }}>{a.description}</p>}
                {a.capabilities && a.capabilities.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-4)' }}>
                    {a.capabilities.map((c, j) => (
                      <span key={j} style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: 'var(--surface)', border: '1px solid var(--border)',
                        color: 'var(--text-muted)',
                      }}>{c}</span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Platform Models ({models.length})
          </h4>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 'var(--space-10)' }}>
            {models.map((m, i) => (
              <div key={i} style={{
                display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                padding: '10px 14px', borderRadius: 10,
                background: 'var(--bg)', border: '1px solid var(--border)',
              }}>
                <Cpu size={14} style={{ color: 'var(--accent)' }} />
                <div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{m.name || m.id}</div>
                  {m.role && <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>{m.role}</div>}
                </div>
              </div>
            ))}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Supervisor Tasks Panel ───────────────────────────────────────────────────

function TasksPanel() {
  const tasksQ = useQuery({
    queryKey: ['safe-platform', 'tasks'],
    queryFn: async () => (await safePlatformApi.tasks()).data,
    refetchInterval: 15000,
  });

  const [showCreate, setShowCreate] = useState(false);
  const [prompt, setPrompt] = useState('');
  const [actionMsg, setActionMsg] = useState('');

  const create = async () => {
    if (!prompt.trim()) return;
    try {
      const resp = await safePlatformApi.createTask({ prompt, allow_external_read: false });
      setActionMsg(resp.data.message);
      setPrompt('');
      setShowCreate(false);
      tasksQ.refetch();
    } catch (err) {
      setActionMsg(extractApiError(err, 'Failed to create task'));
    }
  };

  if (tasksQ.isLoading) return <LoadingRows rows={4} />;
  if (tasksQ.isError) return <ErrorState message={extractApiError(tasksQ.error, 'Failed to load tasks')} onRetry={() => tasksQ.refetch()} />;

  const tasks = (tasksQ.data?.items || []) as Array<{
    id?: string; prompt?: string; status?: string;
    requested_agents?: string[]; created_at?: string;
  }>;

  return (
    <div>
      <SectionCard
        title="AI Supervisor Tasks"
        icon={<ListChecks size={18} />}
        accent="var(--ai-model)"
        subtitle="Agent tasks — planning, approval, and execution"
        actions={
          <ActionBtn onClick={() => setShowCreate(!showCreate)} label="New Task" icon={<Zap size={14} />} />
        }
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {actionMsg && <ActionBanner message={actionMsg} ok={false} onDismiss={() => setActionMsg('')} />}

          {showCreate && (
            <div style={{
              marginBottom: 'var(--space-16)', padding: 'var(--space-16)',
              borderRadius: 10, background: 'var(--bg)', border: '1px solid var(--border)',
            }}>
              <div style={{ fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-10)' }}>New Supervisor Task</div>
              <textarea
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder="Describe the task for the AI agents to plan and execute..."
                rows={3}
                style={{
                  width: '100%', resize: 'none', padding: '10px 14px', borderRadius: 8,
                  border: '1px solid var(--border-strong)', background: 'var(--surface)',
                  color: 'var(--text-strong)', fontSize: 'var(--fs-body)', outline: 'none', fontFamily: 'inherit',
                }}
              />
              <div style={{ display: 'flex', gap: 'var(--space-8)', marginTop: 'var(--space-10)' }}>
                <button onClick={create} disabled={!prompt.trim()}
                  style={{
                    padding: '8px 18px', borderRadius: 8, border: 'none',
                    background: 'var(--ai-model)', color: '#fff', fontWeight: 700,
                    cursor: prompt.trim() ? 'pointer' : 'not-allowed', fontSize: 'var(--fs-label)',
                  }}>Create</button>
                <button onClick={() => setShowCreate(false)}
                  style={{
                    padding: '8px 18px', borderRadius: 8, border: '1px solid var(--border)',
                    background: 'var(--surface)', color: 'var(--text-muted)',
                    cursor: 'pointer', fontSize: 'var(--fs-label)',
                  }}>Cancel</button>
              </div>
            </div>
          )}

          {tasks.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No supervisor tasks created yet
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' }}>
              {tasks.map((t, i) => {
                const tone = (t.status === 'completed_reviewable_run' || t.status === 'approved') ? 'var(--gain)'
                  : t.status === 'cancelled' ? 'var(--text-muted)'
                  : t.status === 'awaiting_plan' ? 'var(--warn)' : 'var(--info)';
                return (
                  <div key={i} style={{
                    background: 'var(--bg)', borderRadius: 10,
                    border: `1px solid ${tone}44`, padding: 'var(--space-12)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 'var(--space-10)' }}>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-6)' }}>
                          <span style={{
                            fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                            background: `${tone}22`, color: tone, fontWeight: 600,
                          }}>{t.status || 'unknown'}</span>
                          <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', fontFamily: 'monospace' }}>{t.id?.slice(0, 12)}</span>
                        </div>
                        <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', margin: 0 }}>{t.prompt}</p>
                        {t.requested_agents && t.requested_agents.length > 0 && (
                          <div style={{ display: 'flex', gap: 'var(--space-6)', marginTop: 'var(--space-8)' }}>
                            {t.requested_agents.map((a, j) => (
                              <span key={j} style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>{a}</span>
                            ))}
                          </div>
                        )}
                        {t.created_at && (
                          <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginTop: 'var(--space-6)' }}>
                            {new Date(t.created_at).toLocaleString()}
                          </div>
                        )}
                      </div>
                      <div style={{ display: 'flex', gap: 'var(--space-6)', flexShrink: 0 }}>
                        {t.status === 'awaiting_plan' && (
                          <ActionBtn label="Plan" icon={<Play size={12} />} onClick={() => setActionMsg(`Task ${t.id?.slice(0, 8)} needs planning via the API`)} />
                        )}
                        {t.status === 'planned' && (
                          <ActionBtn label="Approve" icon={<CheckCircle2 size={12} />} onClick={() => setActionMsg(`Approve task ${t.id?.slice(0, 8)}`)} />
                        )}
                        {!['completed_reviewable_run', 'cancelled'].includes(t.status || '') && (
                          <ActionBtn label="Cancel" icon={<Ban size={12} />} onClick={() => setActionMsg(`Cancel task ${t.id?.slice(0, 8)}`)} accent="var(--loss)" />
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Proposals Panel ─────────────────────────────────────────────────────────

function ProposalsPanel() {
  const propQ = useQuery({
    queryKey: ['safe-platform', 'proposals'],
    queryFn: async () => (await safePlatformApi.proposals()).data,
    refetchInterval: 30000,
  });

  const [actionMsg, setActionMsg] = useState('');

  if (propQ.isLoading) return <LoadingRows rows={4} />;
  if (propQ.isError) return <ErrorState message={extractApiError(propQ.error, 'Failed to load proposals')} onRetry={() => propQ.refetch()} />;

  const proposals = (propQ.data?.items || []) as Array<{
    id?: string; title?: string; kind?: string; scope?: string;
    reason?: string; status?: string; created_at?: string;
    required_approvals?: number;
  }>;

  return (
    <div>
      <SectionCard
        title="AI Change Proposals"
        icon={<GitBranch size={18} />}
        accent="var(--ai-model)"
        subtitle="AI-proposed changes requiring human approval"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {actionMsg && <ActionBanner message={actionMsg} ok={false} onDismiss={() => setActionMsg('')} />}

          {proposals.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No proposals pending
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
              {proposals.map((p, i) => {
                const tone = p.status === 'approved' ? 'var(--gain)'
                  : p.status === 'rejected' || p.status === 'expired' ? 'var(--loss)'
                  : 'var(--warn)';
                return (
                  <div key={i} style={{
                    background: 'var(--bg)', borderRadius: 10,
                    border: `1px solid ${tone}44`, padding: 'var(--space-14)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 'var(--space-10)' }}>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                          <span style={{
                            fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                            background: `${tone}22`, color: tone, fontWeight: 600,
                          }}>{p.status || 'pending'}</span>
                          <span style={{
                            fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                            background: 'var(--surface)', color: 'var(--text-muted)',
                          }}>{p.kind || 'change'}</span>
                          {p.required_approvals && (
                            <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>
                              {p.required_approvals} approvals required
                            </span>
                          )}
                        </div>
                        <div style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', marginBottom: 'var(--space-6)' }}>
                          {p.title}
                        </div>
                        {p.scope && <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-4)' }}>Scope: {p.scope}</div>}
                        {p.reason && <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-dim)', margin: 0 }}>{p.reason}</p>}
                        {p.created_at && (
                          <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginTop: 'var(--space-8)' }}>
                            Created: {new Date(p.created_at).toLocaleString()}
                          </div>
                        )}
                      </div>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)', flexShrink: 0 }}>
                        {p.status === 'pending' && (
                          <>
                            <ActionBtn label="Approve" icon={<CheckCircle2 size={12} />} onClick={() => setActionMsg(`Approve proposal ${p.id?.slice(0, 8)} — 2FA required`)} />
                            <ActionBtn label="Reject" icon={<XCircle size={12} />} onClick={() => setActionMsg(`Reject proposal ${p.id?.slice(0, 8)}`)} accent="var(--loss)" />
                            <ActionBtn label="Validate" icon={<ShieldCheck size={12} />} onClick={() => setActionMsg(`Validate proposal ${p.id?.slice(0, 8)} in sandbox`)} />
                          </>
                        )}
                        <ActionBtn label="Details" icon={<ChevronRight size={12} />} onClick={() => setActionMsg(`Proposal ${p.id?.slice(0, 8)}: ${p.title}`)} />
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Diagnostics Panel ───────────────────────────────────────────────────────

function DiagnosticsPanel() {
  const diagQ = useQuery({
    queryKey: ['safe-platform', 'diagnostics'],
    queryFn: async () => (await safePlatformApi.diagnostics()).data,
    refetchInterval: 60000,
  });

  const [running, setRunning] = useState(false);
  const [lastRun, setLastRun] = useState<Record<string, unknown> | null>(null);

  const run = async () => {
    setRunning(true);
    try {
      const resp = await safePlatformApi.runDiagnostics({ scope: 'platform', include_external: false });
      setLastRun(resp.data);
    } catch (err) {
      setLastRun({ error: extractApiError(err, 'Failed to run diagnostics') });
    } finally {
      setRunning(false);
    }
  };

  const graph = diagQ.data as {
    nodes?: Array<{ id: string; label: string; state: string }>;
    edges?: Array<{ from: string; to: string; relationship: string }>;
    status?: string;
  } | null;

  return (
    <div>
      <SectionCard
        title="AI Diagnostics"
        icon={<Crosshair size={18} />}
        accent="var(--ai-model)"
        subtitle="Platform diagnostic graph and run history"
        actions={
          <ActionBtn onClick={run} label={running ? 'Running…' : 'Run Diagnostics'} icon={<Play size={14} />} />
        }
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {diagQ.isLoading ? (
            <LoadingRows rows={3} />
          ) : diagQ.isError ? (
            <ErrorState message={extractApiError(diagQ.error, 'Failed to load diagnostics')} onRetry={() => diagQ.refetch()} />
          ) : (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Platform Graph ({graph?.nodes?.length || 0} nodes)
              </h4>
              <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap', marginBottom: 'var(--space-20)' }}>
                {(graph?.nodes || []).map((n) => {
                  const tone = n.state === 'observable' ? 'var(--gain)'
                    : n.state === 'fail_closed' ? 'var(--loss)'
                    : n.state === 'pending_health_check' ? 'var(--warn)'
                    : 'var(--text-muted)';
                  return (
                    <div key={n.id} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                      padding: '8px 14px', borderRadius: 10,
                      background: 'var(--bg)', border: `1px solid ${tone}44`,
                    }}>
                      <span style={{ width: 8, height: 8, borderRadius: '50%', background: tone }} />
                      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{n.label}</span>
                      <span style={{ fontSize: 'var(--fs-2xs)', color: tone, textTransform: 'capitalize' }}>{n.state}</span>
                    </div>
                  );
                })}
              </div>

              {graph?.edges && graph.edges.length > 0 && (
                <>
                  <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                    Flow
                  </h4>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
                    {graph.edges.map((e, i) => (
                      <div key={i} style={{
                        display: 'flex', alignItems: 'center', gap: 'var(--space-6)',
                        padding: '6px 12px', borderRadius: 8,
                        background: 'var(--bg)', border: '1px solid var(--border)',
                        fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', fontFamily: 'monospace',
                      }}>
                        <span style={{ color: 'var(--text-strong)' }}>{e.from}</span>
                        <ArrowRight size={10} />
                        <span style={{ color: 'var(--text-faint)' }}>{e.relationship}</span>
                        <ArrowRight size={10} />
                        <span style={{ color: 'var(--text-strong)' }}>{e.to}</span>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </>
          )}

          {lastRun && (
            <div style={{
              marginTop: 'var(--space-16)', padding: 'var(--space-16)',
              borderRadius: 10, background: 'var(--bg)', border: '1px solid var(--border)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-10)' }}>
                <RefreshCw size={14} style={{ color: 'var(--ai-model)' }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Last Diagnostic Run</span>
              </div>
              {lastRun.error ? (
                <p style={{ color: 'var(--loss)', fontSize: 'var(--fs-label)' }}>{String(lastRun.error)}</p>
              ) : (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                  <div style={{ display: 'flex', gap: 'var(--space-16)', fontSize: 'var(--fs-label)' }}>
                    <span style={{ color: 'var(--text-muted)' }}>Status: <span style={{ color: 'var(--gain)', fontWeight: 700 }}>{String(lastRun.status || 'complete')}</span></span>
                    <span style={{ color: 'var(--text-muted)' }}>Scope: <span style={{ color: 'var(--text-strong)' }}>{String(lastRun.scope || 'platform')}</span></span>
                  </div>
                  {Array.isArray(lastRun.findings) && lastRun.findings.length > 0 && (
                    <div>
                      <h5 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', marginBottom: 'var(--space-8)' }}>Findings</h5>
                      {(lastRun.findings as Array<{ id?: string; title?: string; severity?: string }>).map((f, i) => {
                        const tone = f.severity === 'warning' ? 'var(--warn)' : 'var(--info)';
                        return (
                          <div key={i} style={{
                            display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                            padding: '8px 12px', borderRadius: 8,
                            background: 'var(--surface)', border: `1px solid ${tone}44`,
                          }}>
                            <span style={{ fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4, background: `${tone}22`, color: tone, fontWeight: 600 }}>{f.severity || 'info'}</span>
                            <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)' }}>{f.title || f.id}</span>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Integrations Panel ──────────────────────────────────────────────────────

function IntegrationsPanel() {
  const intQ = useQuery({
    queryKey: ['safe-platform', 'integrations'],
    queryFn: async () => (await safePlatformApi.integrations()).data,
    refetchInterval: 30000,
  });

  if (intQ.isLoading) return <LoadingRows rows={4} />;
  if (intQ.isError) return <ErrorState message={extractApiError(intQ.error, 'Failed to load integrations')} onRetry={() => intQ.refetch()} />;

  const data = intQ.data || {};
  const items = (data.items || []) as Array<{
    id?: string; name?: string; status?: string;
    description?: string; scopes?: string[];
  }>;

  return (
    <div>
      <SectionCard
        title="AI External Integrations"
        icon={<Link2 size={18} />}
        accent="var(--ai-model)"
        subtitle="External connectors — authorize, revoke, rotate"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <div style={{ marginBottom: 'var(--space-16)' }}>
            <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
              Secret values: <span style={{ color: 'var(--gain)', fontWeight: 700 }}>{data.secret_values || 'never_returned'}</span>
            </span>
            <span style={{ marginLeft: 'var(--space-16)', fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>
              Access: <span style={{ color: 'var(--text-strong)' }}>{data.external_access || 'allowlisted'}</span>
            </span>
          </div>

          {items.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No integrations configured
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 'var(--space-12)' }}>
              {items.map((item, i) => {
                const tone = item.status === 'active' ? 'var(--gain)'
                  : item.status === 'revoked' ? 'var(--loss)'
                  : item.status === 'authorization_required' ? 'var(--warn)'
                  : 'var(--text-muted)';
                return (
                  <div key={i} style={{
                    background: 'var(--bg)', borderRadius: 12,
                    border: `1px solid ${tone}44`, padding: 'var(--space-14)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-8)' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                        <Link2 size={16} style={{ color: tone }} />
                        <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{item.name || item.id}</span>
                      </div>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${tone}22`, color: tone, fontWeight: 600,
                      }}>{item.status || 'unknown'}</span>
                    </div>
                    {item.description && <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-8)' }}>{item.description}</p>}
                    {item.scopes && item.scopes.length > 0 && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-4)', marginBottom: 'var(--space-8)' }}>
                        {item.scopes.map((s, j) => (
                          <span key={j} style={{
                            fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                            background: 'var(--surface)', border: '1px solid var(--border)',
                            color: 'var(--text-muted)', fontFamily: 'monospace',
                          }}>{s}</span>
                        ))}
                      </div>
                    )}
                    <div style={{ display: 'flex', gap: 'var(--space-6)' }}>
                      <ActionBtn label="Authorize" icon={<Unlock size={12} />} onClick={() => {}} />
                      <ActionBtn label="Revoke" icon={<Lock size={12} />} onClick={() => {}} accent="var(--loss)" />
                      <ActionBtn label="Rotate" icon={<RotateCw size={12} />} onClick={() => {}} />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Model Health Panel ──────────────────────────────────────────────────────

function ModelHealthPanel() {
  const healthQ = useQuery({
    queryKey: ['safe-platform', 'model-health'],
    queryFn: async () => (await safePlatformApi.modelHealth()).data,
    refetchInterval: 30000,
  });

  const routesQ = useQuery({
    queryKey: ['safe-platform', 'model-routes'],
    queryFn: async () => (await safePlatformApi.modelRoutes()).data,
    refetchInterval: 30000,
  });

  if (healthQ.isLoading) return <LoadingRows rows={4} />;
  if (healthQ.isError) return <ErrorState message={extractApiError(healthQ.error, 'Failed to load model health')} onRetry={() => healthQ.refetch()} />;

  const health = healthQ.data || {};
  const models = (health.items || []) as Array<{ id?: string; name?: string; role?: string; last_checked?: string | null; provider_call?: string }>;
  const routes = (routesQ.data?.items || []) as Array<{ role?: string; model_id?: string; status?: string; reason?: string }>;

  return (
    <div>
      <SectionCard
        title="AI Model Health & Routing"
        icon={<HeartPulse size={18} />}
        accent="var(--ai-model)"
        subtitle={`Status: ${health.status || 'unknown'}`}
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {health.message && (
            <div style={{
              padding: '10px 14px', borderRadius: 8, marginBottom: 'var(--space-16)',
              background: 'var(--bg)', border: '1px solid var(--border)',
              fontSize: 'var(--fs-label)', color: 'var(--text-muted)',
            }}>{health.message}</div>
          )}

          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Models ({models.length})
          </h4>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
            {models.map((m, i) => (
              <div key={i} style={{
                display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                padding: '10px 14px', borderRadius: 10,
                background: 'var(--bg)', border: '1px solid var(--border)',
              }}>
                <Cpu size={14} style={{ color: 'var(--accent)' }} />
                <div style={{ flex: 1 }}>
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{m.name || m.id}</span>
                  {m.role && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)' }}>{m.role}</span>}
                </div>
                <span style={{
                  fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                  background: m.provider_call === 'not_performed' ? 'var(--warn)22' : 'var(--gain)22',
                  color: m.provider_call === 'not_performed' ? 'var(--warn)' : 'var(--gain)',
                  fontWeight: 600,
                }}>{m.provider_call || 'unknown'}</span>
              </div>
            ))}
          </div>

          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Active Routes ({routes.length})
          </h4>
          {routes.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-16)', color: 'var(--text-muted)' }}>No model routes configured</div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
              {routes.map((r, i) => (
                <div key={i} style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                  padding: '10px 14px', borderRadius: 10,
                  background: 'var(--bg)', border: '1px solid var(--border)',
                }}>
                  <Layers3 size={14} style={{ color: 'var(--ai-model)' }} />
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', minWidth: 100, textTransform: 'capitalize' }}>{r.role}</span>
                  <ArrowRight size={12} style={{ color: 'var(--text-faint)' }} />
                  <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>{r.model_id}</span>
                  <span style={{
                    fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                    background: r.status === 'pending_health_check' ? 'var(--warn)22' : 'var(--gain)22',
                    color: r.status === 'pending_health_check' ? 'var(--warn)' : 'var(--gain)',
                    fontWeight: 600,
                  }}>{r.status || 'active'}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Schedules Panel ─────────────────────────────────────────────────────────

function SchedulesPanel() {
  const schedQ = useQuery({
    queryKey: ['safe-platform', 'schedules'],
    queryFn: async () => (await aiCoreApi.schedules()).data,
    refetchInterval: 60000,
  });

  if (schedQ.isLoading) return <LoadingRows rows={4} />;
  if (schedQ.isError) return <ErrorState message={extractApiError(schedQ.error, 'Failed to load schedules')} onRetry={() => schedQ.refetch()} />;

  const data = schedQ.data as {
    tasks?: Array<{
      key?: string; title?: string; on?: boolean;
      interval_seconds?: number | null; spends_model_calls?: boolean;
      what_it_does?: string;
    }>;
  };
  const items = (data.tasks || []).map((t) => ({
    name: t.key,
    enabled: t.on,
    interval_s: t.interval_seconds ?? undefined,
    spends: t.spends_model_calls,
    description: t.what_it_does,
  }));

  const activeCount = items.filter((s) => s.enabled).length;
  const spendingCount = items.filter((s) => s.spends).length;

  return (
    <div>
      <SectionCard
        title="AI Recurring Schedules"
        icon={<Calendar size={18} />}
        accent="var(--ai-model)"
        subtitle="Every recurring AI task — whether it's on, and whether it spends"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
            <KpiTile label="Total Schedules" value={items.length} icon={<Calendar size={20} />} accent="var(--ai-model)" />
            <KpiTile label="Active" value={activeCount} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
            <KpiTile label="Inactive" value={items.length - activeCount} icon={<CircleDot size={20} />} accent="var(--text-muted)" />
            <KpiTile label="Spending" value={spendingCount} icon={<Coins size={20} />} accent="var(--warn)" />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
            {items.map((s, i) => {
              const tone = s.enabled ? 'var(--gain)' : 'var(--text-muted)';
              return (
                <div key={i} style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                  padding: '10px 14px', borderRadius: 10,
                  background: 'var(--bg)', border: `1px solid ${tone}44`,
                }}>
                  <span style={{ width: 8, height: 8, borderRadius: '50%', background: tone, flexShrink: 0 }} />
                  <div style={{ flex: 1 }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{s.name || `Schedule ${i + 1}`}</span>
                    {s.description && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)' }}>{s.description}</span>}
                  </div>
                  {s.interval_s && (
                    <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', fontFamily: 'monospace' }}>
                      {s.interval_s < 60 ? `${s.interval_s}s` : `${(s.interval_s / 60).toFixed(0)}m`}
                    </span>
                  )}
                  <span style={{
                    fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                    background: s.spends ? 'var(--warn)22' : 'var(--surface)',
                    color: s.spends ? 'var(--warn)' : 'var(--text-muted)',
                    fontWeight: 600,
                  }}>{s.spends ? 'spends' : 'free'}</span>
                  <span style={{
                    fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                    background: `${tone}22`, color: tone, fontWeight: 600,
                  }}>{s.enabled ? 'active' : 'off'}</span>
                </div>
              );
            })}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Memory Panel ────────────────────────────────────────────────────────────

function MemoryPanel() {
  const tiersQ = useQuery({
    queryKey: ['memory', 'tiers'],
    queryFn: async () => (await memoryApi.tiers()).data,
    refetchInterval: 30000,
  });

  const pendingQ = useQuery({
    queryKey: ['memory', 'long-term-pending'],
    queryFn: async () => (await memoryApi.longTermPending()).data,
    refetchInterval: 30000,
  });

  return (
    <div>
      <SectionCard
        title="AI Memory"
        icon={<Database size={18} />}
        accent="var(--ai-model)"
        subtitle="AI persistent memory tiers and long-term proposals"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {tiersQ.isLoading ? (
            <LoadingRows rows={3} />
          ) : tiersQ.isError ? (
            <ErrorState message={extractApiError(tiersQ.error, 'Failed to load memory tiers')} onRetry={() => tiersQ.refetch()} />
          ) : (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Memory Tiers
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
                {Object.entries(tiersQ.data || {}).map(([key, val]) => (
                  <div key={key} style={{
                    background: 'var(--bg)', borderRadius: 10, border: '1px solid var(--border)',
                    padding: 'var(--space-14)',
                  }}>
                    <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', fontFamily: 'monospace', marginBottom: 'var(--space-6)' }}>{key}</div>
                    <div style={{ fontSize: 'var(--fs-body)', fontWeight: 700, color: 'var(--text-strong)' }}>
                      {typeof val === 'number' ? val.toLocaleString() : String(val)}
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          {pendingQ.isLoading ? (
            <LoadingRows rows={3} />
          ) : pendingQ.isError ? (
            <ErrorState message={extractApiError(pendingQ.error, 'Failed to load long-term proposals')} onRetry={() => pendingQ.refetch()} />
          ) : (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Long-Term Proposals
              </h4>
              {Array.isArray(pendingQ.data) && pendingQ.data.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                  {(pendingQ.data as Array<{ id?: string; content?: string; created_at?: string }>).map((p, i) => (
                    <div key={i} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                      padding: '10px 14px', borderRadius: 10,
                      background: 'var(--bg)', border: '1px solid var(--border)',
                    }}>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)' }}>
                          {p.content || p.id || `Proposal ${i + 1}`}
                        </span>
                        {p.created_at && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)' }}>{new Date(p.created_at).toLocaleString()}</span>}
                      </div>
                      <ActionBtn label="Approve" icon={<CheckCircle2 size={12} />} onClick={() => {}} />
                      <ActionBtn label="Reject" icon={<XCircle size={12} />} onClick={() => {}} accent="var(--loss)" />
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ textAlign: 'center', padding: 'var(--space-16)', color: 'var(--text-muted)' }}>
                  No long-term memory proposals pending
                </div>
              )}
            </>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Notices Panel ───────────────────────────────────────────────────────────

function NoticesPanel() {
  const noticesQ = useQuery({
    queryKey: ['ai-notifications', 'list'],
    queryFn: async () => (await aiNoticeApi.list()).data,
    refetchInterval: 30000,
  });

  const policyQ = useQuery({
    queryKey: ['ai-notifications', 'policy'],
    queryFn: async () => (await aiNoticeApi.policy()).data,
    refetchInterval: 60000,
  });

  const watchesQ = useQuery({
    queryKey: ['ai-notifications', 'watches'],
    queryFn: async () => (await aiNoticeApi.watches()).data,
    refetchInterval: 60000,
  });

  return (
    <div>
      <SectionCard
        title="AI Proactive Notices"
        icon={<Bell size={18} />}
        accent="var(--ai-model)"
        subtitle="Risk-threshold notices the AI raised on its own"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {policyQ.data && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Policy
              </h4>
              <div style={{ display: 'flex', gap: 'var(--space-16)', flexWrap: 'wrap', marginBottom: 'var(--space-20)' }}>
                {Object.entries(policyQ.data).map(([key, val]) => (
                  <div key={key} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                    fontSize: 'var(--fs-label)',
                  }}>
                    <span style={{ color: 'var(--text-muted)', textTransform: 'capitalize' }}>{key.replace(/_/g, ' ')}:</span>
                    <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{String(val)}</span>
                  </div>
                ))}
              </div>
            </>
          )}

          {watchesQ.data && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Watches
              </h4>
              {Array.isArray(watchesQ.data) && watchesQ.data.length > 0 ? (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
                  {(watchesQ.data as Array<{ surface_id?: string; threshold?: string }>).map((w, i) => (
                    <span key={i} style={{
                      padding: '6px 12px', borderRadius: 8,
                      background: 'var(--bg)', border: '1px solid var(--border)',
                      fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontFamily: 'monospace',
                    }}>{w.surface_id || w.threshold || `Watch ${i + 1}`}</span>
                  ))}
                </div>
              ) : (
                <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginBottom: 'var(--space-20)' }}>No watches configured</div>
              )}
            </>
          )}

          {noticesQ.isLoading ? (
            <LoadingRows rows={3} />
          ) : noticesQ.isError ? (
            <ErrorState message={extractApiError(noticesQ.error, 'Failed to load notices')} onRetry={() => noticesQ.refetch()} />
          ) : (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Active Notices
              </h4>
              {Array.isArray(noticesQ.data) && noticesQ.data.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                  {(noticesQ.data as Array<{ key?: string; message?: string; severity?: string }>).map((n, i) => {
                    const tone = n.severity === 'critical' ? 'var(--loss)' : n.severity === 'warning' ? 'var(--warn)' : 'var(--info)';
                    return (
                      <div key={i} style={{
                        display: 'flex', alignItems: 'flex-start', gap: 'var(--space-10)',
                        padding: '10px 14px', borderRadius: 10,
                        background: 'var(--bg)', border: `1px solid ${tone}44`,
                      }}>
                        <AlertTriangle size={14} style={{ color: tone, flexShrink: 0, marginTop: 2 }} />
                        <div style={{ flex: 1 }}>
                          <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)' }}>{n.message || n.key}</span>
                          {n.key && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)' }}>{n.key}</span>}
                        </div>
                        <ActionBtn label="Acknowledge" icon={<CheckCircle2 size={12} />} onClick={() => {}} />
                      </div>
                    );
                  })}
                </div>
              ) : (
                <div style={{ textAlign: 'center', padding: 'var(--space-16)', color: 'var(--text-muted)' }}>
                  No active notices
                </div>
              )}
            </>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Presence Panel ──────────────────────────────────────────────────────────

function PresencePanel() {
  const sigQ = useQuery({
    queryKey: ['ai-presence-signals', 'signals'],
    queryFn: async () => (await presenceSignalApi.signals()).data,
    refetchInterval: 15000,
  });

  if (sigQ.isLoading) return <LoadingRows rows={4} />;
  if (sigQ.isError) return <ErrorState message={extractApiError(sigQ.error, 'Failed to load presence signals')} onRetry={() => sigQ.refetch()} />;

  const data = sigQ.data || {};
  const signals = (data.signals || data.items || []) as Array<{
    id?: string; name?: string; value?: string | number;
    status?: string; source?: string; observed_at?: string;
  }>;

  return (
    <div>
      <SectionCard
        title="AI Presence Signals"
        icon={<Radar size={18} />}
        accent="var(--ai-model)"
        subtitle="Live AI presence and awareness signals"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {signals.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No presence signals available
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(280px, 1fr))', gap: 'var(--space-12)' }}>
              {signals.map((s, i) => {
                const tone = s.status === 'active' || s.status === 'healthy' ? 'var(--gain)'
                  : s.status === 'degraded' ? 'var(--warn)'
                  : s.status === 'critical' ? 'var(--loss)'
                  : 'var(--text-muted)';
                return (
                  <div key={i} style={{
                    background: 'var(--bg)', borderRadius: 10,
                    border: `1px solid ${tone}44`, padding: 'var(--space-14)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 'var(--space-8)' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                        <Radar size={14} style={{ color: tone }} />
                        <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>{s.name || s.id || `Signal ${i + 1}`}</span>
                      </div>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${tone}22`, color: tone, fontWeight: 600,
                      }}>{s.status || 'unknown'}</span>
                    </div>
                    {s.value !== undefined && (
                      <div style={{ fontSize: 'var(--fs-body)', color: 'var(--text-strong)', fontWeight: 700, marginBottom: 'var(--space-6)' }}>
                        {String(s.value)}
                      </div>
                    )}
                    {s.source && <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Source: {s.source}</div>}
                    {s.observed_at && <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Observed: {new Date(s.observed_at).toLocaleTimeString()}</div>}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Market Intelligence Panel ───────────────────────────────────────────────

function MarketIntelPanel() {
  const healthQ = useQuery({
    queryKey: ['brain', 'health'],
    queryFn: async () => (await brainIntelligenceApi.health()).data,
    refetchInterval: 30000,
  });

  const statusQ = useQuery({
    queryKey: ['brain', 'status'],
    queryFn: async () => (await brainIntelligenceApi.status()).data,
    refetchInterval: 30000,
  });

  const marketQ = useQuery({
    queryKey: ['brain', 'market-analysis'],
    queryFn: async () => (await brainIntelligenceApi.marketAnalysis()).data,
    refetchInterval: 30000,
  });

  const insightsQ = useQuery({
    queryKey: ['brain', 'insights'],
    queryFn: async () => (await brainIntelligenceApi.insights()).data,
    refetchInterval: 30000,
  });

  return (
    <div>
      <SectionCard
        title="AI Market Intelligence"
        icon={<TrendingUp size={18} />}
        accent="var(--ai-model)"
        subtitle="Brain health, market analysis, and AI trading insights"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
            Brain Health
          </h4>
          {healthQ.isLoading ? (
            <LoadingRows rows={2} />
          ) : healthQ.isError ? (
            <ErrorState message={extractApiError(healthQ.error, 'Failed to load brain health')} onRetry={() => healthQ.refetch()} />
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
              {Object.entries(healthQ.data || {}).map(([key, val]) => (
                <KpiTile
                  key={key}
                  label={key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}
                  value={typeof val === 'number' ? val.toFixed(2) : String(val)}
                  icon={<BrainIcon size={20} />}
                  accent="var(--ai-model)"
                />
              ))}
            </div>
          )}

          {statusQ.data && Object.keys(statusQ.data).length > 0 && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                System Status
              </h4>
              <div style={{ display: 'flex', gap: 'var(--space-16)', flexWrap: 'wrap', marginBottom: 'var(--space-20)' }}>
                {Object.entries(statusQ.data).map(([key, val]) => (
                  <div key={key} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                    fontSize: 'var(--fs-label)',
                  }}>
                    <span style={{ color: 'var(--text-muted)', textTransform: 'capitalize' }}>{key.replace(/_/g, ' ')}:</span>
                    <span style={{ color: val === true || (typeof val === 'string' && (val === 'healthy' || val === 'active')) ? 'var(--gain)' : 'var(--text-muted)', fontWeight: 700 }}>{String(val)}</span>
                  </div>
                ))}
              </div>
            </>
          )}

          {marketQ.isLoading ? (
            <LoadingRows rows={2} />
          ) : marketQ.isError ? (
            <ErrorState message={extractApiError(marketQ.error, 'Failed to load market analysis')} onRetry={() => marketQ.refetch()} />
          ) : marketQ.data ? (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--bg)', border: '1px solid var(--border)',
              marginBottom: 'var(--space-20)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-10)' }}>
                <TrendingUp size={16} style={{ color: 'var(--ai-model)' }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Market Analysis (XAU/USD)</span>
              </div>
              {Array.isArray(marketQ.data) ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                  {(marketQ.data as Array<{ insight?: string; direction?: string; confidence?: number }>).map((item, i) => (
                    <div key={i} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                      fontSize: 'var(--fs-label)',
                    }}>
                      <span style={{ color: item.direction === 'bullish' ? 'var(--gain)' : item.direction === 'bearish' ? 'var(--loss)' : 'var(--text-muted)', fontWeight: 700, minWidth: 60 }}>
                        {(item.direction || 'neutral').toUpperCase()}
                      </span>
                      <span style={{ color: 'var(--text-muted)' }}>{item.insight}</span>
                      {item.confidence !== undefined && (
                        <span style={{ color: 'var(--text-faint)', fontFamily: 'monospace' }}>{item.confidence}</span>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <pre style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', whiteSpace: 'pre-wrap', margin: 0 }}>
                  {JSON.stringify(marketQ.data, null, 2)}
                </pre>
              )}
            </div>
          ) : null}

          {insightsQ.isLoading ? (
            <LoadingRows rows={2} />
          ) : insightsQ.isError ? (
            <ErrorState message={extractApiError(insightsQ.error, 'Failed to load insights')} onRetry={() => insightsQ.refetch()} />
          ) : Array.isArray(insightsQ.data) && insightsQ.data.length > 0 ? (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Trading Insights ({insightsQ.data.length})
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                {(insightsQ.data as Array<{ title?: string; content?: string; confidence?: number; created_at?: string }>).map((ins, i) => (
                  <div key={i} style={{
                    padding: '10px 14px', borderRadius: 10,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <div style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-label)', marginBottom: 'var(--space-4)' }}>
                      {ins.title || `Insight ${i + 1}`}
                    </div>
                    <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', margin: 0 }}>{ins.content}</p>
                    {ins.confidence !== undefined && (
                      <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginTop: 'var(--space-6)' }}>
                        Confidence: {ins.confidence}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Agent Thread Panel ──────────────────────────────────────────────────────

function AgentThreadPanel() {
  const threadQ = useQuery({
    queryKey: ['ai-core', 'agent-thread'],
    queryFn: async () => (await aiCoreApi.agentThread(50)).data,
    refetchInterval: 15000,
  });

  if (threadQ.isLoading) return <LoadingRows rows={5} />;
  if (threadQ.isError) return <ErrorState message={extractApiError(threadQ.error, 'Failed to load agent thread')} onRetry={() => threadQ.refetch()} />;

  const data = threadQ.data;
  const messages = ((data as { messages?: unknown[]; items?: unknown[] })?.messages
    || (data as { items?: unknown[] })?.items
    || []) as Array<{
    id?: string; from_agent?: string; to_agent?: string;
    content?: string; ts?: string; type?: string;
  }>;

  return (
    <div>
      <SectionCard
        title="AI Agent Thread"
        icon={<MessagesSquare size={18} />}
        accent="var(--ai-model)"
        subtitle="What AI specialists handed to each other"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {messages.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No agent thread messages
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
              {messages.map((m, i) => {
                const tone = m.type === 'handoff' ? 'var(--accent)'
                  : m.type === 'result' ? 'var(--gain)'
                  : m.type === 'error' ? 'var(--loss)'
                  : 'var(--info)';
                return (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'flex-start', gap: 'var(--space-10)',
                    padding: '10px 14px', borderRadius: 10,
                    background: 'var(--bg)', border: `1px solid ${tone}44`,
                  }}>
                    <Bot size={14} style={{ color: tone, flexShrink: 0, marginTop: 2 }} />
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-4)' }}>
                        <span style={{ fontSize: 'var(--fs-2xs)', fontWeight: 700, color: 'var(--text-strong)' }}>{m.from_agent || 'agent'}</span>
                        {m.to_agent && (
                          <>
                            <ArrowRight size={10} style={{ color: 'var(--text-faint)' }} />
                            <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>{m.to_agent}</span>
                          </>
                        )}
                        <span style={{
                          fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                          background: `${tone}22`, color: tone, fontWeight: 600,
                        }}>{m.type || 'message'}</span>
                      </div>
                      <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', margin: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {m.content || '(no content)'}
                      </p>
                      {m.ts && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginTop: 'var(--space-4)' }}>{new Date(m.ts).toLocaleString()}</span>}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Defensive Intelligence Panel ────────────────────────────────────────────

function DefensivePanel() {
  const defQ = useQuery({
    queryKey: ['ai-core', 'defensive-intelligence'],
    queryFn: async () => (await aiCoreApi.defensiveIntelligence()).data,
    refetchInterval: 30000,
  });

  if (defQ.isLoading) return <LoadingRows rows={4} />;
  if (defQ.isError) return <ErrorState message={extractApiError(defQ.error, 'Failed to load defensive intelligence')} onRetry={() => defQ.refetch()} />;

  const data = defQ.data || {};

  return (
    <div>
      <SectionCard
        title="AI Defensive Intelligence"
        icon={<Shield size={18} />}
        accent="var(--loss)"
        subtitle="Live, read-only defensive evidence envelope"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {Object.keys(data).length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No defensive intelligence data available
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' }}>
              {Object.entries(data).map(([key, val]) => {
                if (Array.isArray(val)) {
                  return (
                    <div key={key}>
                      <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                        {key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())} ({val.length})
                      </h4>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                        {(val as Array<{ id?: string; title?: string; severity?: string; status?: string }>).map((item, i) => {
                          const tone = item.severity === 'critical' ? 'var(--loss)' : item.severity === 'high' ? 'var(--warn)' : 'var(--info)';
                          return (
                            <div key={i} style={{
                              display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                              padding: '8px 12px', borderRadius: 8,
                              background: 'var(--bg)', border: `1px solid ${tone}44`,
                            }}>
                              <Shield size={14} style={{ color: tone }} />
                              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{item.title || item.id || `Item ${i + 1}`}</span>
                              <span style={{
                                fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                                background: `${tone}22`, color: tone, fontWeight: 600,
                              }}>{item.severity || item.status || 'unknown'}</span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                }
                if (typeof val === 'object' && val !== null) {
                  return (
                    <div key={key} style={{
                      padding: '10px 14px', borderRadius: 10,
                      background: 'var(--bg)', border: '1px solid var(--border)',
                    }}>
                      <div style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'capitalize', marginBottom: 'var(--space-6)' }}>
                        {key.replace(/_/g, ' ')}
                      </div>
                      <pre style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', margin: 0, whiteSpace: 'pre-wrap' }}>
                        {JSON.stringify(val, null, 2)}
                      </pre>
                    </div>
                  );
                }
                return (
                  <div key={key} style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', textTransform: 'capitalize' }}>{key.replace(/_/g, ' ')}</span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>{String(val)}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Review Queue Panel ──────────────────────────────────────────────────────

function ReviewQueuePanel() {
  const reviewQ = useQuery({
    queryKey: ['ai-core', 'review-tasks'],
    queryFn: async () => (await aiCoreApi.reviewTasks()).data,
    refetchInterval: 30000,
  });

  const statusQ = useQuery({
    queryKey: ['ai-core', 'review-status'],
    queryFn: async () => (await aiCoreApi.reviewStatus()).data,
    refetchInterval: 30000,
  });

  if (reviewQ.isLoading) return <LoadingRows rows={4} />;
  if (reviewQ.isError) return <ErrorState message={extractApiError(reviewQ.error, 'Failed to load review tasks')} onRetry={() => reviewQ.refetch()} />;

  const data = reviewQ.data || {};
  const tasks = (data.items || data.tasks || []) as Array<{
    id?: string; title?: string; rationale?: string;
    status?: string; created_at?: string; source?: string;
  }>;

  return (
    <div>
      <SectionCard
        title="AI Review Queue"
        icon={<ClipboardCheck size={18} />}
        accent="var(--ai-model)"
        subtitle="Pending AI review tasks requiring superadmin decision"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {statusQ.data && Object.keys(statusQ.data).length > 0 && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(140px, 1fr))', gap: 'var(--space-12)', marginBottom: 'var(--space-20)' }}>
              {Object.entries(statusQ.data).map(([key, val]) => (
                <KpiTile
                  key={key}
                  label={key.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())}
                  value={typeof val === 'number' ? val.toLocaleString() : String(val)}
                  icon={<ClipboardCheck size={20} />}
                  accent="var(--ai-model)"
                />
              ))}
            </div>
          )}

          {tasks.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No review tasks pending
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-10)' }}>
              {tasks.map((t, i) => {
                const tone = t.status === 'pending' ? 'var(--warn)'
                  : t.status === 'accepted' ? 'var(--gain)'
                  : t.status === 'rejected' ? 'var(--loss)'
                  : 'var(--text-muted)';
                return (
                  <div key={i} style={{
                    background: 'var(--bg)', borderRadius: 10,
                    border: `1px solid ${tone}44`, padding: 'var(--space-14)',
                  }}>
                    <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 'var(--space-10)' }}>
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-6)' }}>
                          <span style={{
                            fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                            background: `${tone}22`, color: tone, fontWeight: 600,
                          }}>{t.status || 'pending'}</span>
                          {t.source && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>{t.source}</span>}
                          {t.created_at && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>{new Date(t.created_at).toLocaleString()}</span>}
                        </div>
                        <div style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', marginBottom: 'var(--space-4)' }}>
                          {t.title}
                        </div>
                        {t.rationale && <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', margin: 0 }}>{t.rationale}</p>}
                      </div>
                      <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)', flexShrink: 0 }}>
                        {t.status === 'pending' && (
                          <>
                            <ActionBtn label="Accept" icon={<CheckCircle2 size={12} />} onClick={() => {}} />
                            <ActionBtn label="Reject" icon={<XCircle size={12} />} onClick={() => {}} accent="var(--loss)" />
                            <ActionBtn label="Defer" icon={<Clock size={12} />} onClick={() => {}} />
                          </>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Vision Panel ────────────────────────────────────────────────────────────

function VisionPanel() {
  const capsQ = useQuery({
    queryKey: ['safe-platform', 'chat-capabilities'],
    queryFn: async () => (await safePlatformApi.chatCapabilities()).data,
    refetchInterval: 60000,
  });

  const [imageData, setImageData] = useState('');
  const [result, setResult] = useState('');
  const [analyzing, setAnalyzing] = useState(false);

  const analyze = async () => {
    if (!imageData) return;
    setAnalyzing(true);
    setResult('');
    try {
      const resp = await safePlatformApi.visionInterpret({
        image_data: imageData,
        media_type: 'image/png',
        prompt: 'Describe what you see in this image in detail.',
      });
      setResult(resp.data?.interpretation || resp.data?.description || JSON.stringify(resp.data, null, 2));
    } catch (err) {
      setResult(`Error: ${extractApiError(err, 'Failed to interpret image')}`);
    } finally {
      setAnalyzing(false);
    }
  };

  const onFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setImageData(reader.result as string);
    reader.readAsDataURL(file);
  };

  return (
    <div>
      <SectionCard
        title="AI Vision Capability"
        icon={<Eye size={18} />}
        accent="var(--ai-model)"
        subtitle="Image understanding via the AI vision chain"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {capsQ.isLoading ? (
            <LoadingRows rows={2} />
          ) : capsQ.isError ? (
            <ErrorState message={extractApiError(capsQ.error, 'Failed to load vision capabilities')} onRetry={() => capsQ.refetch()} />
          ) : (
            <div style={{ marginBottom: 'var(--space-20)' }}>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Vision Status
              </h4>
              {capsQ.data?.images && (
                <div style={{ display: 'flex', gap: 'var(--space-16)', flexWrap: 'wrap' }}>
                  <div style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                    padding: '8px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <Eye size={14} style={{ color: 'var(--ai-model)' }} />
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Understanding:</span>
                    <span style={{
                      fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                      background: (capsQ.data.images as { understanding?: { available?: boolean } })?.understanding?.available ? 'var(--gain)22' : 'var(--loss)22',
                      color: (capsQ.data.images as { understanding?: { available?: boolean } })?.understanding?.available ? 'var(--gain)' : 'var(--loss)',
                      fontWeight: 600,
                    }}>{(capsQ.data.images as { understanding?: { available?: boolean } })?.understanding?.available ? 'Available' : 'Unavailable'}</span>
                  </div>
                  <div style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                    padding: '8px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <Image size={14} style={{ color: 'var(--ai-model)' }} />
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Generation:</span>
                    <span style={{
                      fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                      background: (capsQ.data.images as { generation?: { available?: boolean } })?.generation?.available ? 'var(--gain)22' : 'var(--loss)22',
                      color: (capsQ.data.images as { generation?: { available?: boolean } })?.generation?.available ? 'var(--gain)' : 'var(--loss)',
                      fontWeight: 600,
                    }}>{(capsQ.data.images as { generation?: { available?: boolean } })?.generation?.available ? 'Available' : 'Unavailable'}</span>
                  </div>
                </div>
              )}
              {capsQ.data?.streaming !== undefined && (
                <div style={{ display: 'flex', gap: 'var(--space-16)', flexWrap: 'wrap', marginTop: 'var(--space-10)' }}>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Streaming: <span style={{ color: capsQ.data.streaming ? 'var(--gain)' : 'var(--loss)', fontWeight: 700 }}>{String(capsQ.data.streaming)}</span></div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Voice: <span style={{ color: 'var(--text-strong)', fontWeight: 700 }}>{String(capsQ.data.voice || 'n/a')}</span></div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Delegation: <span style={{ color: capsQ.data.delegation ? 'var(--gain)' : 'var(--loss)', fontWeight: 700 }}>{String(capsQ.data.delegation)}</span></div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Citations: <span style={{ color: capsQ.data.citations ? 'var(--gain)' : 'var(--loss)', fontWeight: 700 }}>{String(capsQ.data.citations)}</span></div>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Tool Trace: <span style={{ color: capsQ.data.tool_trace ? 'var(--gain)' : 'var(--loss)', fontWeight: 700 }}>{String(capsQ.data.tool_trace)}</span></div>
                </div>
              )}
            </div>
          )}

          <div style={{
            padding: 'var(--space-16)', borderRadius: 10,
            background: 'var(--bg)', border: '1px solid var(--border)',
          }}>
            <div style={{ fontWeight: 700, color: 'var(--text-strong)', marginBottom: 'var(--space-10)' }}>Analyze an Image</div>
            <input
              type="file"
              accept="image/*"
              onChange={onFileChange}
              style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', marginBottom: 'var(--space-12)' }}
            />
            {imageData && (
              <div style={{ marginBottom: 'var(--space-12)' }}>
                <img src={imageData} alt="Upload preview" style={{
                  maxWidth: 300, maxHeight: 200, borderRadius: 8,
                  border: '1px solid var(--border)', objectFit: 'contain',
                }} />
              </div>
            )}
            <button
              onClick={analyze}
              disabled={!imageData || analyzing}
              style={{
                padding: '8px 18px', borderRadius: 8, border: 'none',
                background: analyzing || !imageData ? 'var(--raised)' : 'var(--ai-model)',
                color: analyzing || !imageData ? 'var(--text-muted)' : '#fff',
                fontWeight: 700, cursor: analyzing || !imageData ? 'not-allowed' : 'pointer',
                fontSize: 'var(--fs-label)',
              }}
            >
              {analyzing ? 'Analyzing…' : 'Analyze'}
            </button>

            {result && (
              <div style={{
                marginTop: 'var(--space-12)', padding: 'var(--space-14)',
                borderRadius: 10, background: 'var(--surface)', border: '1px solid var(--border)',
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                  <Eye size={14} style={{ color: 'var(--ai-model)' }} />
                  <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Result</span>
                </div>
                <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', whiteSpace: 'pre-wrap', margin: 0 }}>{result}</p>
              </div>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

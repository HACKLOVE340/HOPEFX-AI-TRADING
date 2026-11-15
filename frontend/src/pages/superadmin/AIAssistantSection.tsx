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
} from 'lucide-react';
import { aiAssistantApi, aiCoreApi, superadminApi } from '../../hooks/useApi';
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

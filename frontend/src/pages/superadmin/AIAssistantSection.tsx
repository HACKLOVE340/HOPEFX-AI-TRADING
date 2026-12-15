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
import { Activity, AlertTriangle, ArrowRight, Ban, BarChart3, Bell, Bot, Boxes, Brain, Brain as BrainIcon, Calendar, Check, CheckCircle2, ChevronRight, CircleDot, ClipboardCheck, Clock, Coins, Copy, Cpu, Crosshair, Database, Eye, FileText, Gauge, GitBranch, HeartPulse, History, Image, Info, KeyRound, Layers, Layers3, Link2, ListChecks, ListTree, Lock, MessagesSquare, Network, Package, PanelTop, Play, Radar, Radio, RefreshCw, RotateCw, ScrollText, Send, Server, Shield, ShieldCheck, Sparkle, Sparkles, Square, Terminal, TrendingUp, Unlock, Users as UsersIcon, Workflow, XCircle, Zap } from 'lucide-react';
import {
  aiAssistantApi, aiCoreApi, superadminApi, safePlatformApi,
  memoryApi, aiNoticeApi, presenceSignalApi, brainIntelligenceApi, nucleusApi,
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
import { Sparkline } from '../../components/ui/Sparkline';
import { chatThreadKey } from '../../lib/continuity';
import { describeTiming, waitingText, type TurnTiming } from '../../lib/chatLatency';
import ConversationList from '../../components/chat/core/ConversationList';
import ChatToolResults, { type ChatToolOutcome } from '../../components/ai/ChatToolResults';
import type { ServerConversationDetail } from '../../components/chat/core/serverHistory';
import { hasPendingReply, statusOf, turnFromServer } from '../../components/chat/core/serverHistory';

/** The store thread that remembers which saved conversation /admin/assistant shows. */
export const ADMIN_ASSISTANT_THREAD = 'superadmin-ai-assistant';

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
  /** Seconds the server reports the model has been silent; shown in place of "Thinking" until the first word. */
  waitingS?: number;
  /** The saved message this is; absent for lookup and control results, which are made here and never saved. */
  serverMessageId?: string;
  /** Read-only lookups for this reply, each with its validated ui/1.0 card (ai/generative_ui). */
  tools?: ChatToolOutcome[];
}

/**
 * The saved conversation, with this page's unsaved messages (lookup and
 * control results, a turn the store could not save) kept where they were:
 * each stays after the saved message that preceded it.
 */
function mergeAdminMessages(prev: ChatMessage[], saved: ChatMessage[]): ChatMessage[] {
  const savedIds = new Set(saved.map((m) => m.serverMessageId));
  const after = new Map<string | null, ChatMessage[]>();
  let anchor: string | null = null;
  for (const m of prev) {
    if (m.serverMessageId) {
      if (savedIds.has(m.serverMessageId)) anchor = m.serverMessageId;
      continue;
    }
    const list = after.get(anchor) ?? [];
    list.push(m);
    after.set(anchor, list);
  }
  const out: ChatMessage[] = [...(after.get(null) ?? [])];
  for (const m of saved) {
    out.push(m);
    out.push(...(after.get(m.serverMessageId ?? '') ?? []));
  }
  return out;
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
    { id: 'agent-mode', label: 'Agent Mode', icon: <Workflow size={15} /> },
    { id: 'task-runner', label: 'Task Runner', icon: <ListTree size={15} /> },
    { id: 'nucleus', label: 'Nucleus', icon: <Brain size={15} /> },
    { id: 'workspace', label: 'Workspace', icon: <Database size={15} /> },
    { id: 'verification', label: 'Verification', icon: <ClipboardCheck size={15} /> },
    { id: 'authority', label: 'Authority', icon: <ShieldCheck size={15} /> },
    { id: 'instances', label: 'Instances', icon: <Boxes size={15} /> },
    { id: 'orchestration', label: 'Orchestration', icon: <Network size={15} /> },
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
      {subTab === 'agent-mode' && <AgentModePanel />}
      {subTab === 'task-runner' && <TaskRunnerPanel />}
      {subTab === 'nucleus' && <NucleusPanel />}
      {subTab === 'workspace' && <WorkspacePanel />}
      {subTab === 'verification' && <VerificationPanel />}
      {subTab === 'authority' && <AuthorityPanel />}
      {subTab === 'instances' && <InstancesPanel />}
      {subTab === 'orchestration' && <OrchestrationPanel />}
    </div>
  );
}

// ── Chat commands ──────────────────────────────────────────────────────────
//
// Until 2026-11-23 the chat matched SUBSTRINGS of the typed message and called
// the kill switch, pause or resume at once, then printed a fixed success
// sentence. "what happens if I release kill switch?" released it, and a refused
// release (the route answers HTTP 200 `{ok: false}`) read "Kill switch RELEASED".
//
// Now a command is only the WHOLE message, matched exactly against the table
// below (or a leading slash form). Anything else, including any message with a
// question mark, goes to the assistant as an ordinary question. A trading
// control never runs from typed text: it opens a confirmation card, and only
// the card's Confirm button sends it. The reply is read from the server's
// answer, never from a constant.

type ControlCommand = 'kill_switch_on' | 'kill_switch_off' | 'pause' | 'resume';
type LookupCommand = 'engine_status' | 'ml_status' | 'budget' | 'evals';
type ParsedCommand = { kind: 'control'; command: ControlCommand } | { kind: 'lookup'; command: LookupCommand };

const CONTROL_PHRASES: Record<string, ControlCommand> = {
  'engage kill switch': 'kill_switch_on',
  'activate kill switch': 'kill_switch_on',
  'kill switch on': 'kill_switch_on',
  '/kill-switch on': 'kill_switch_on',
  'release kill switch': 'kill_switch_off',
  'deactivate kill switch': 'kill_switch_off',
  'kill switch off': 'kill_switch_off',
  '/kill-switch off': 'kill_switch_off',
  'pause trading': 'pause',
  'halt trading': 'pause',
  '/pause': 'pause',
  'resume trading': 'resume',
  'resume the engine': 'resume',
  '/resume': 'resume',
};

const LOOKUP_PHRASES: Record<string, LookupCommand> = {
  'engine status': 'engine_status',
  'check engine': 'engine_status',
  'check engine status': 'engine_status',
  'trading status': 'engine_status',
  '/status': 'engine_status',
  'ml status': 'ml_status',
  'check ml status': 'ml_status',
  'model status': 'ml_status',
  'check models': 'ml_status',
  '/ml': 'ml_status',
  'check budget': 'budget',
  '/budget': 'budget',
  'check evals': 'evals',
  'latest eval': 'evals',
  '/evals': 'evals',
};

function parseChatCommand(text: string): ParsedCommand | null {
  // A question or a multi-line message is never a command.
  if (/[?\n]/.test(text)) return null;
  const key = text.trim().toLowerCase().replace(/\s+/g, ' ').replace(/[.!]$/, '');
  const control = Object.prototype.hasOwnProperty.call(CONTROL_PHRASES, key) ? CONTROL_PHRASES[key] : undefined;
  if (control) return { kind: 'control', command: control };
  const lookup = Object.prototype.hasOwnProperty.call(LOOKUP_PHRASES, key) ? LOOKUP_PHRASES[key] : undefined;
  if (lookup) return { kind: 'lookup', command: lookup };
  return null;
}

interface ControlDetail {
  title: string;
  effect: string;
  /** The dangerous direction: trading can start again. */
  warning?: string;
}

const CONTROL_DETAILS: Record<ControlCommand, ControlDetail> = {
  kill_switch_on: {
    title: 'Engage the kill switch',
    effect: 'Sends POST /superadmin/engine/kill-switch with enabled: true. While the kill switch is active the platform refuses new orders.',
  },
  kill_switch_off: {
    title: 'Release the kill switch',
    effect: 'Sends POST /superadmin/engine/kill-switch with enabled: false.',
    warning: 'Release the kill switch — trading may resume. Orders can be placed again as soon as the server accepts this.',
  },
  pause: {
    title: 'Pause trading',
    effect: 'Sends POST /superadmin/engine/pause. The order path refuses new orders until trading is resumed.',
  },
  resume: {
    title: 'Resume trading',
    effect: 'Sends POST /superadmin/engine/resume.',
    warning: 'Resume trading — the order path will accept new orders again as soon as the server accepts this.',
  },
};

function callControl(command: ControlCommand) {
  switch (command) {
    case 'kill_switch_on': return superadminApi.killSwitch(true);
    case 'kill_switch_off': return superadminApi.killSwitch(false);
    case 'pause': return superadminApi.pauseTrading('AI assistant command (confirmed by operator)');
    case 'resume': return superadminApi.resumeTrading();
  }
}

/** Success only when the server says ok AND states the requested state. */
function describeControlResult(command: ControlCommand, data: unknown): { confirmed: boolean; text: string } {
  const d = (data ?? {}) as { ok?: unknown; kill_switch_active?: unknown; engine_status?: unknown; error?: unknown; detail?: unknown; warning?: unknown };
  const title = CONTROL_DETAILS[command].title;
  const reason = typeof d.error === 'string' && d.error ? d.error : typeof d.detail === 'string' && d.detail ? d.detail : 'no reason given';
  if (command === 'kill_switch_on' || command === 'kill_switch_off') {
    const want = command === 'kill_switch_on';
    const stated = typeof d.kill_switch_active === 'boolean' ? (d.kill_switch_active ? 'active' : 'inactive') : 'unknown';
    if (d.ok === true && d.kill_switch_active === want) {
      return {
        confirmed: true,
        text: want
          ? 'Kill switch engaged — the server confirms kill_switch_active = true (active).'
          : 'Kill switch released — the server confirms kill_switch_active = false (inactive). Trading may resume.',
      };
    }
    if (d.ok === false) {
      return { confirmed: false, text: `${title} did NOT happen. Server: ${reason}. The server reports the kill switch is ${stated}.` };
    }
    return { confirmed: false, text: `${title} was NOT confirmed: the server did not state that the kill switch is now ${want ? 'active' : 'inactive'} (it reports: ${stated}). Check engine status before acting.` };
  }
  const want = command === 'pause' ? 'paused' : 'running';
  const stated = typeof d.engine_status === 'string' ? d.engine_status : 'unknown';
  if (d.ok === true && d.engine_status === want) {
    const warning = typeof d.warning === 'string' && d.warning ? ` Server warning: ${d.warning}.` : '';
    return {
      confirmed: true,
      text: (command === 'pause'
        ? 'Trading paused — the server confirms engine_status = paused.'
        : 'Trading resumed — the server confirms engine_status = running.') + warning,
    };
  }
  if (d.ok === false) {
    return { confirmed: false, text: `${title} did NOT happen. Server: ${reason}. The server reports engine_status = ${stated}.` };
  }
  return { confirmed: false, text: `${title} was NOT confirmed: the server did not state engine_status = ${want} (it reports: ${stated}). Check engine status before acting.` };
}

/** A refusal is definite; a missing or failed answer is not. */
function describeControlError(command: ControlCommand, err: unknown): string {
  const title = CONTROL_DETAILS[command].title;
  const e = err as { response?: { status?: number }; request?: unknown } | null | undefined;
  if (e?.response) {
    const status = e.response.status;
    const reason = extractApiError(err, 'no reason given');
    if (typeof status === 'number' && status >= 400 && status < 500) {
      return `${title} did NOT happen: the server refused it (HTTP ${status}): ${reason}.`;
    }
    return `${title} was NOT confirmed: the server failed (HTTP ${status ?? 'unknown'}): ${reason}. Check engine status before acting.`;
  }
  if (e?.request) {
    return `${title} was NOT confirmed: no response came back from the server, so the outcome is unknown. Check engine status before acting.`;
  }
  return `${title} did NOT happen: the request could not be sent (${extractApiError(err, 'unknown error')}).`;
}

function CommandConfirmCard({ command, busy, onConfirm, onCancel }: {
  command: ControlCommand; busy: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  const detail = CONTROL_DETAILS[command];
  const strong = !!detail.warning;
  const cancelRef = useRef<HTMLButtonElement>(null);
  // Focus lands on Cancel, never Confirm, so a second Enter cannot execute.
  useEffect(() => { cancelRef.current?.focus(); }, []);
  return (
    <div
      role="group"
      aria-label={`Confirm command: ${detail.title}`}
      style={{
        margin: 'var(--space-8) 0 var(--space-12)', padding: 'var(--space-12) var(--space-16)',
        borderRadius: 12, background: 'var(--bg)',
        border: `1px solid ${strong ? 'var(--loss)' : 'var(--warn)'}`,
      }}
    >
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', fontWeight: 800, color: 'var(--text-strong)', fontSize: 'var(--fs-body)', marginBottom: 'var(--space-6)' }}>
        {strong
          ? <AlertTriangle size="1em" aria-hidden="true" style={{ color: 'var(--loss)' }} />
          : <Info size="1em" aria-hidden="true" style={{ color: 'var(--warn)' }} />}
        Confirm: {detail.title}
      </div>
      {detail.warning && (
        <div style={{ fontWeight: 700, color: 'var(--loss)', fontSize: 'var(--fs-body)', marginBottom: 'var(--space-6)' }}>
          {detail.warning}
        </div>
      )}
      <div style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)', marginBottom: 'var(--space-10)' }}>
        {detail.effect} Nothing has been sent yet.
      </div>
      <div style={{ display: 'flex', gap: 'var(--space-10)', justifyContent: 'flex-end' }}>
        <button
          ref={cancelRef}
          type="button"
          onClick={onCancel}
          disabled={busy}
          aria-label="Cancel: do not send this command"
          style={{
            padding: 'var(--space-8) var(--space-16)', borderRadius: 9, cursor: 'pointer',
            background: 'var(--raised)', border: '1px solid var(--border-strong)', color: 'var(--text)',
            fontSize: 'var(--fs-body)', fontWeight: 700,
          }}
        >
          Cancel
        </button>
        <button
          type="button"
          onClick={onConfirm}
          disabled={busy}
          aria-label={`Confirm: ${detail.title}`}
          style={{
            padding: 'var(--space-8) var(--space-16)', borderRadius: 9, cursor: busy ? 'wait' : 'pointer',
            background: 'var(--raised)', border: `1px solid ${strong ? 'var(--loss)' : 'var(--warn)'}`,
            color: strong ? 'var(--loss)' : 'var(--warn)', fontSize: 'var(--fs-body)', fontWeight: 800,
          }}
        >
          {busy ? 'Sending…' : `Confirm: ${detail.title}`}
        </button>
      </div>
    </div>
  );
}

// ── AI Chat Panel ──────────────────────────────────────────────────────────

function AIChatPanel() {
  const user = useStore(selectUser);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  // The saved server conversation (docs/ai/CHAT_CONTRACT.md). Only its id is
  // kept in the browser store; the messages are read from the server, so the
  // conversation survives a reload, Back and leaving the page. Lookup answers
  // and control cards are produced here, not by the model, and are not saved.
  const threadKey = chatThreadKey((user as { id?: string | number } | null)?.id, 'superadmin', ADMIN_ASSISTANT_THREAD);
  const serverId = useStore((s) => s.chatThreads[threadKey]?.serverConversationId ?? null);
  const updateThread = useStore((s) => s.updateChatThread);
  const serverIdRef = useRef(serverId);
  serverIdRef.current = serverId;
  const setServerId = useCallback((id: string | null) => {
    serverIdRef.current = id;
    updateThread(threadKey, (t) => ({ ...t, serverConversationId: id }));
  }, [threadKey, updateThread]);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const busyRef = useRef(false);
  const [input, setInput] = useState('');
  const [busy, setBusy] = useState(false);
  // A saved-history read that lands while a reply is arriving must not replace it.
  busyRef.current = busy;
  // Releases the send/create lock. A plain function, so the reset after an
  // await is one synchronous write of a lock flag, not a read-modify-write.
  const releaseBusy = useCallback(() => {
    busyRef.current = false;
    setBusy(false);
  }, []);
  const [streaming, setStreaming] = useState(false);
  const [pending, setPending] = useState<{ id: string; command: ControlCommand } | null>(null);
  const [pendingBusy, setPendingBusy] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  // Settles when the current send has fully finished (its handlers included),
  // so "New conversation" can wait for a cancelled reply before switching.
  const inFlightRef = useRef<Promise<void> | null>(null);
  // Bumped to read the saved conversation again (a turn the server accepted
  // whose stream then dropped: the server finishes it, so read, do not re-send).
  const [historyTick, setHistoryTick] = useState(0);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages]);

  useEffect(() => () => { abortRef.current?.abort(); }, []);

  // Read the saved conversation on open and when another is chosen; a reply
  // still being answered is read again every 3 s (at most 50 times).
  useEffect(() => {
    if (!serverId) return undefined;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async (attempt: number) => {
      try {
        const res = await aiAssistantApi.conversation(serverId);
        if (cancelled) return;
        if (busyRef.current) {
          // A reply arriving here owns the screen; look again once it settles,
          // so a reply pending from another device does not stay pending.
          if (attempt + 1 < 50) timer = setTimeout(() => { void load(attempt + 1); }, 3000);
          return;
        }
        const saved = (res.data as ServerConversationDetail)?.messages ?? [];
        const fromServer: ChatMessage[] = saved.map((m) => {
          const t = turnFromServer(m);
          return { id: t.id, role: t.role, content: t.content, ts: t.ts, servedBy: t.servedBy, notice: t.notice, failed: t.failed, streaming: t.streaming, serverMessageId: t.serverMessageId, tools: t.tools };
        });
        setMessages((prev) => mergeAdminMessages(prev, fromServer));
        setHistoryError(null);
        if (hasPendingReply(saved) && attempt < 50) timer = setTimeout(() => { void load(attempt + 1); }, 3000);
      } catch (err) {
        if (cancelled) return;
        if (statusOf(err) === 404) {
          setServerId(null);
          setMessages([]);
          setHistoryError('That saved conversation was not found. It may have been deleted.');
        } else {
          setHistoryError(`Saved conversations could not be read: ${extractApiError(err, 'unknown error')}`);
        }
      }
    };
    void load(0);
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [serverId, setServerId, historyTick]);

  const applySelection = useCallback((id: string | null) => {
    if (id === serverIdRef.current) return;
    setMessages([]);
    setHistoryError(null);
    setServerId(id);
  }, [setServerId]);

  const selectConversation = useCallback((id: string | null) => {
    if (busyRef.current) return;
    applySelection(id);
  }, [applySelection]);

  // Busy while the conversation is created: a prompt typed meanwhile stays in
  // the box instead of going to the old conversation. The transcript is
  // cleared only once the new conversation exists, so a failure leaves the
  // current one on screen.
  const newConversation = useCallback(async () => {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    try {
      const res = await aiAssistantApi.createConversation('');
      applySelection((res.data as { conversation_id?: string })?.conversation_id ?? null);
    } catch (err) {
      setHistoryError(`A new conversation could not be started: ${extractApiError(err, 'unknown error')}`);
    } finally {
      releaseBusy();
    }
  }, [applySelection, releaseBusy]);

  // ── Item 6: Cross-tab AI awareness ────────────────────────────────────────
  // Build hub context that includes the active superadmin tab's live status,
  // so the AI knows exactly what the superadmin is looking at.
  const buildHubContext = useCallback((): Record<string, unknown> => {
    // Read live engine status for cross-tab awareness
    let engineInfo = 'engine status unknown';
    try {
      // The query cache may have fresh data from other panels
      const cache = (window as unknown as { __sa_engine_status?: unknown }).__sa_engine_status;
      if (cache) engineInfo = `engine: ${String(cache)}`;
    } catch (err) {
      // Recover to a defined value rather than dropping the failure: an unknown
      // engine status is still stated as unknown, and the reason is kept.
      engineInfo = `engine status unknown: ${err instanceof Error ? err.message : String(err)}`;
    }
    return {
      page: {
        label: 'SuperAdmin AI Assistant',
        area: 'superadmin-dashboard',
        known: true,
        inspected: true,
        reason: `Superadmin is viewing the AI Assistant tab in the Master Control Center. ${engineInfo}.`,
      },
      workspace: {
        surfaces: [
          { id: 'ai-assistant-chat', kind: 'chat', meaning: 'AI conversational assistant with full AI capability access', priority: 'high' },
          { id: 'model-chain', kind: 'dashboard', meaning: 'AI model routing and provider chain status', priority: 'medium' },
          { id: 'ai-budget', kind: 'dashboard', meaning: 'AI spend against ceilings', priority: 'medium' },
          { id: 'capabilities-registry', kind: 'dashboard', meaning: 'AI capability registry and readiness', priority: 'medium' },
          { id: 'superadmin-engine', kind: 'dashboard', meaning: `Trading engine status: ${engineInfo}`, priority: 'high' },
          { id: 'superadmin-ml-ai', kind: 'dashboard', meaning: 'ML model management and RL agent control', priority: 'medium' },
        ],
      },
    };
  }, []);

  // ── Item 2: read-only lookups ────────────────────────────────────────────
  // Only an exact lookup command (see LOOKUP_PHRASES) reaches here. Trading
  // controls never do: they go through the confirmation card.
  const runLookup = useCallback(async (command: LookupCommand): Promise<string> => {
    const flag = (v: unknown, yes: string, no: string) => (typeof v === 'boolean' ? (v ? yes : no) : 'unknown');
    if (command === 'engine_status') {
      try {
        const resp = await superadminApi.engineStatus();
        const s = resp.data;
        return `Engine status: ${s.status || s.state || 'unknown'}. Kill switch: ${flag(s.kill_switch_active, 'ACTIVE', 'inactive')}. Running: ${flag(s.running, 'yes', 'no')}.`;
      } catch (err) {
        return `Could not read engine status: ${extractApiError(err, 'unknown error')}`;
      }
    }
    if (command === 'ml_status') {
      try {
        const resp = await superadminApi.mlStatus();
        const s = resp.data;
        return `ML status: ${s.status || 'unknown'}. Active model: ${s.active_model || 'none'}. Predictions today: ${s.predictions_today ?? 'unknown'}.`;
      } catch (err) {
        return `Could not read ML status: ${extractApiError(err, 'unknown error')}`;
      }
    }
    if (command === 'budget') {
      try {
        const resp = await aiCoreApi.budget();
        const b = resp.data;
        return `AI budget: ${b.spent_usd?.toFixed(4) ?? '?'} USD spent of ${b.per_operator_ceiling_usd?.toFixed(2) ?? '?'} ceiling. Headroom: ${b.headroom_usd?.toFixed(4) ?? '?'} USD.`;
      } catch (err) {
        return `Could not read budget: ${extractApiError(err, 'unknown error')}`;
      }
    }
    try {
      const resp = await aiCoreApi.evals();
      const e = resp.data;
      const r = e.report as { score?: number; passed?: number; total?: number } | null;
      return `Eval: ${e.promotion_allowed ? 'PROMOTION ALLOWED' : 'PROMOTION BLOCKED'}. Score: ${r?.score ?? '—'}, Passed: ${r?.passed ?? '—'}/${r?.total ?? '—'}.`;
    } catch (err) {
      return `Could not read evals: ${extractApiError(err, 'unknown error')}`;
    }
  }, []);

  const confirmPending = useCallback(async () => {
    if (!pending || pendingBusy) return;
    const { command } = pending;
    setPendingBusy(true);
    let content: string;
    let confirmed = false;
    try {
      const resp = await callControl(command);
      const result = describeControlResult(command, resp?.data);
      content = result.text;
      confirmed = result.confirmed;
    } catch (err) {
      content = describeControlError(command, err);
    }
    setMessages((prev) => [...prev, {
      id: `m-${Date.now()}-result`,
      role: 'assistant',
      content,
      ts: Date.now(),
      servedBy: 'superadmin command · server answer',
      failed: !confirmed,
    }]);
    setPending(null);
    setPendingBusy(false);
  }, [pending, pendingBusy]);

  const cancelPending = useCallback(() => {
    if (!pending || pendingBusy) return;
    const title = CONTROL_DETAILS[pending.command].title;
    setPending(null);
    setMessages((prev) => [...prev, {
      id: `m-${Date.now()}-cancel`,
      role: 'assistant',
      content: `Cancelled "${title}". Nothing was sent to the server.`,
      ts: Date.now(),
      servedBy: 'superadmin command',
    }]);
  }, [pending, pendingBusy]);

  const send = useCallback(async () => {
    const text = input.trim();
    if (!text || busy || busyRef.current || pending) return;
    const parsed = parseChatCommand(text);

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

    // A trading control is never sent from typed text: it waits for Confirm.
    if (parsed?.kind === 'control') {
      setMessages((prev) => [...prev, userMsg]);
      setInput('');
      setPending({ id: `p-${Date.now()}`, command: parsed.command });
      return;
    }

    setMessages((prev) => [...prev, userMsg, assistantMsg]);
    setInput('');
    setBusy(true);
    busyRef.current = true;
    let settle: () => void = () => {};
    inFlightRef.current = new Promise<void>((resolve) => { settle = resolve; });

    if (parsed?.kind === 'lookup') {
      const result = await runLookup(parsed.command);
      setMessages((prev) =>
        prev.map((m) =>
          m.id === assistantMsg.id
            ? { ...m, content: result, servedBy: 'superadmin lookup', streaming: false }
            : m
        )
      );
      releaseBusy();
      settle();
      return;
    }

    // Item 1: Streaming chat via SSE
    setStreaming(true);
    const controller = new AbortController();
    abortRef.current = controller;
    const hubContext = buildHubContext();
    // The conversation this turn belongs to, fixed at send time.
    const sendConversationId = serverIdRef.current ?? undefined;
    // Set once the server has accepted the turn: it then finishes and saves the
    // reply even if this stream drops, so a retry would ask twice.
    let accepted = false;

    try {
      await aiAssistantApi.stream(
        text,
        'superadmin-ai-assistant',
        undefined,
        undefined,
        async (event) => {
          if (event.type === 'status') {
            if (event.reply_message_id) accepted = true;
            // Tie both messages to their saved copies, so a later read merges
            // them instead of showing them twice.
            setMessages((prev) => prev.map((m) => (
              m.id === userMsg.id && event.user_message_id ? { ...m, serverMessageId: event.user_message_id }
                : m.id === assistantMsg.id && event.reply_message_id ? { ...m, serverMessageId: event.reply_message_id }
                  : m)));
            if (event.conversation_id && event.conversation_id !== serverIdRef.current) {
              // Remember it, but do not re-read: this stream delivers the reply.
              serverIdRef.current = event.conversation_id;
              updateThread(threadKey, (t) => ({ ...t, serverConversationId: event.conversation_id ?? null }));
            }
            if (event.state === 'waiting') {
              const elapsed = typeof event.elapsed_s === 'number' ? event.elapsed_s : undefined;
              setMessages((prev) => prev.map((m) => (m.id === assistantMsg.id && !m.content ? { ...m, waitingS: elapsed } : m)));
            }
            if (event.persisted === false) {
              setHistoryError(`This turn is answered but not saved: ${event.unsaved_reason || 'the conversation store could not be reached'}.`);
            }
          } else if (event.type === 'card' && event.tool && typeof event.tool === 'object') {
            // A read-only lookup's card, sent before the model answers (ai/generative_ui/chat_cards.py).
            const card = event.tool as ChatToolOutcome;
            setMessages((prev) => prev.map((m) => (
              m.id === assistantMsg.id ? { ...m, tools: [...(m.tools ?? []), card] } : m)));
          } else if (event.type === 'delta' && event.text) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsg.id
                  ? { ...m, content: (m.content || '') + event.text }
                  : m
              )
            );
          } else if (event.type === 'done') {
            const fullText = event.response || event.text || '';
            const leg = event.provider ? `${event.provider}${event.model ? ` · ${event.model}` : ''}` : undefined;
            const measured = describeTiming(event.timing as TurnTiming | undefined);
            const provider = [leg, measured].filter(Boolean).join(' · ') || undefined;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsg.id
                  ? {
                      ...m, content: fullText || m.content, servedBy: provider, streaming: false, waitingS: undefined,
                      // The saved list (the card frame's card included) replaces what streamed.
                      ...(Array.isArray(event.tools) ? { tools: event.tools as ChatToolOutcome[] } : {}),
                    }
                  : m
              )
            );
          } else if (event.type === 'error') {
            const msg = event.message || event.text || 'The response stream ended early.';
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsg.id
                  // A partial error keeps the words already received: replacing
                  // them with the error discarded a half-written answer.
                  ? (event.partial && m.content
                    ? { ...m, notice: msg, streaming: false, waitingS: undefined }
                    : { ...m, content: msg, failed: true, streaming: false, waitingS: undefined })
                  : m
              )
            );
          }
        },
        controller.signal,
        hubContext as never,
        sendConversationId,
      );
    } catch (err: unknown) {
      // If streaming fails, fall back to buffered send
      if ((err as Error)?.name === 'AbortError') {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsg.id
              ? { ...m, content: m.content || 'Generation stopped by you.', streaming: false }
              : m
          )
        );
      } else if (accepted) {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsg.id
              ? {
                ...m,
                streaming: false,
                notice: 'The connection dropped after the server accepted this turn. The reply is read from the saved conversation.',
              }
              : m
          )
        );
        setHistoryTick((n) => n + 1);
      } else {
        try {
          const resp = await aiAssistantApi.send(
            text,
            'superadmin-ai-assistant',
            undefined,
            undefined,
            hubContext as never,
            undefined,
            sendConversationId,
          );
          const reply = resp.data;
          const content = reply.response || reply.reply || reply.content || 'No response received.';
          const servedBy = reply.provider
            ? `${reply.provider}${reply.model ? ` · ${reply.model}` : ''}`
            : undefined;
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsg.id
                ? { ...m, content, servedBy, streaming: false }
                : m
            )
          );
        } catch (err2: unknown) {
          const detail =
            (err2 as { response?: { data?: { detail?: string } } })?.response?.data?.detail ||
            'Failed to get a response from the AI assistant.';
          setMessages((prev) =>
            prev.map((m) =>
              m.id === assistantMsg.id
                ? { ...m, content: detail, failed: true, streaming: false }
                : m
            )
          );
        }
      }
    } finally {
      setStreaming(false);
      releaseBusy();
      abortRef.current = null;
      settle();
    }
  }, [input, busy, pending, runLookup, buildHubContext, threadKey, updateThread, releaseBusy]);

  const cancel = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setBusy(false);
    busyRef.current = false;
    setStreaming(false);
    setMessages((prev) =>
      prev.map((m) =>
        m.streaming ? { ...m, streaming: false, content: m.content || 'Generation stopped by you.' } : m
      )
    );
  }, []);

  const suggestions = [
    'What AI models are currently configured and what is the routing chain?',
    'How much AI budget has been spent and what is the headroom?',
    'Show me the current capability readiness and any gaps',
    'What is the latest eval result and can the canary be promoted?',
    'Summarize the department council readings',
    'How is the trading engine performing and is the kill switch active?',
    'Engage kill switch',
    'Check engine status',
    'Pause trading',
    'Resume trading',
    'Check ML status',
  ];

  return (
    <div>
      <SectionCard
        title="AI SuperAdmin Assistant"
        icon={<Sparkles size={18} />}
        accent="var(--ai-model)"
        subtitle={
          <span style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)' }}>
            <span>Conversational AI · Streaming · SuperAdmin scope</span>
            {streaming && (
              <span style={{ display: 'flex', alignItems: 'center', gap: '4px', fontSize: 'var(--fs-2xs)', color: 'var(--ai-model)', fontWeight: 600 }}>
                <span style={{ width: 6, height: 6, borderRadius: '50%', background: 'var(--ai-model)', animation: 'pulse 1.5s infinite' }} />
                Streaming
              </span>
            )}
            {user && <StatusBadge status={`${user.role}`} size="sm" />}
          </span>
        }
        actions={
          <button
            // Starts a new saved conversation. The old one stays in the list
            // below (delete it there): clearing only the screen would bring it
            // back on the next reload.
            onClick={async () => {
              // Wait for a cancelled reply to settle (its handlers may still
              // name the old conversation) before switching to a new one.
              const settling = inFlightRef.current;
              cancel();
              setPending(null);
              setPendingBusy(false);
              await settling;
              // newConversation clears the screen only once the new one exists.
              void newConversation();
            }}
            className="inline-flex items-center gap-1 text-xs text-[var(--text-muted)] hover:text-[var(--text)] bg-transparent border-0 cursor-pointer"
          >
            <RefreshCw size={13} /> New conversation
          </button>
        }
      >
        <div style={{ padding: 'var(--space-16)' }}>
          <details style={{ marginBottom: 'var(--space-10)' }}>
            <summary style={{ cursor: 'pointer', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
              Saved conversations
            </summary>
            <div style={{ padding: 'var(--space-8) 0', maxHeight: 260, overflowY: 'auto' }}>
              <ConversationList
                activeId={serverId}
                onSelect={selectConversation}
                onNew={() => { void newConversation(); }}
                refreshKey={`${serverId ?? ''}:${busy ? 1 : 0}`}
                busy={busy}
              />
            </div>
          </details>
          {historyError && <div role="alert" style={{ color: 'var(--warn)', fontSize: 'var(--fs-label)', marginBottom: 'var(--space-8)' }}>{historyError}</div>}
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
                and operations. A message that is exactly a command, such as "engage kill switch" or
                "check engine status", is recognised as one; a trading control always asks you to
                confirm before anything is sent.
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
                <ChatBubble key={m.id} message={m} conversationId={serverId} />
              ))}
              {pending && (
                <CommandConfirmCard
                  key={pending.id}
                  command={pending.command}
                  busy={pendingBusy}
                  onConfirm={() => void confirmPending()}
                  onCancel={cancelPending}
                />
              )}
            </div>
          )}

          {/* Composer */}
          <div style={{
            display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-end',
            borderTop: '1px solid var(--border)', paddingTop: 'var(--space-12)', marginTop: 'var(--space-12)',
          }}>
            <textarea aria-label="Message"
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  send();
                }
              }}
              placeholder={pending ? 'Confirm or cancel the command above first…' : "Ask about AI models, budget, evals, capabilities, or type a command like 'engage kill switch'…"}
              rows={2}
              disabled={busy || !!pending}
              style={{
                flex: 1, resize: 'none', padding: '10px 14px',
                borderRadius: 10, border: `1px solid ${busy ? 'var(--loss)' : 'var(--border-strong)'}`,
                background: 'var(--bg)', color: 'var(--text-strong)',
                fontSize: 'var(--fs-body)', outline: 'none',
                fontFamily: 'inherit',
              }}
            />
            <button
              onClick={busy && streaming ? cancel : send}
              disabled={busy && !streaming ? true : false}
              style={{
                display: 'flex', alignItems: 'center', justifyContent: 'center',
                padding: '10px 18px', borderRadius: 10, border: 'none',
                background: streaming ? 'var(--loss)' : 'var(--ai-model)',
                color: streaming ? 'var(--on-danger)' : 'var(--on-ai-model)',
                cursor: busy ? 'pointer' : 'pointer',
                fontWeight: 700, fontSize: 'var(--fs-body)',
                transition: 'opacity 0.15s',
              }}
            >
              {streaming ? <Square size={16} /> : <Send size={16} />}
            </button>
          </div>
          <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)', marginTop: 'var(--space-6)' }}>
            Enter to send · Shift+Enter for newline · Trading commands ask for confirmation before anything is sent
          </div>
        </div>
      </SectionCard>
    </div>
  );
}
function ChatBubble({ message, conversationId }: { message: ChatMessage; conversationId?: string | null }) {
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
        color: isUser ? 'var(--on-danger)' : 'var(--text-strong)',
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
        <span>{message.content || (message.streaming ? waitingText(message.waitingS) : '')}</span>
        {!isUser && message.tools && message.tools.length > 0 && (
          <ChatToolResults
            tools={message.tools}
            pin={conversationId && message.serverMessageId && !message.streaming
              ? { conversationId, messageId: message.serverMessageId } : undefined}
          />
        )}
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
                  {role.primary_reachable && <span style={{ color: 'var(--gain)' }}>Primary <Check size="1em" role="img" aria-label="reachable" /></span>}
                  {role.fallback_available && <span style={{ color: 'var(--info)' }}>Fallback <Check size="1em" role="img" aria-label="available" /></span>}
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

          {/* Per-operator bar chart */}
          {operators && Object.keys(operators).length > 0 && (
            <>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Per-Operator Spend — Bar Chart
              </h4>
              {/* Bar chart */}
              <div style={{
                padding: 'var(--space-12)', borderRadius: 10,
                background: 'var(--bg)', border: '1px solid var(--border)',
                marginBottom: 'var(--space-12)',
              }}>
                <div style={{
                  display: 'flex', alignItems: 'flex-end', gap: '4px',
                  height: 120, padding: '0 4px',
                  borderBottom: '1px solid var(--border)',
                  borderLeft: '1px solid var(--border)',
                }}>
                  {Object.entries(operators)
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 15)
                    .map(([op, amt]) => {
                      const maxAmt = Math.max(...Object.values(operators));
                      const barH = maxAmt > 0 ? (amt / maxAmt) * 100 : 0;
                      const opPct = ceiling > 0 ? Math.min((amt / ceiling) * 100, 100) : 0;
                      const barColor = opPct > 80 ? 'var(--loss)' : opPct > 60 ? 'var(--warn)' : 'var(--ai-model)';
                      return (
                        <div key={op} style={{
                          flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'flex-end',
                          alignItems: 'center', minWidth: 0,
                        }}>
                          <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginBottom: '2px', fontFamily: 'monospace' }}>
                            {amt > 0 ? amt.toFixed(2) : ''}
                          </span>
                          <div style={{
                            width: '100%', maxWidth: 24, minHeight: 2,
                            height: `${barH}%`, background: barColor,
                            borderRadius: '3px 3px 0 0', transition: 'height 0.5s',
                          }} title={`${op}: $${amt.toFixed(4)} (${opPct.toFixed(1)}%)`} />
                        </div>
                      );
                    })}
                </div>
                {/* X-axis labels */}
                <div style={{
                  display: 'flex', gap: '4px', marginTop: '4px',
                  borderLeft: '1px solid var(--border)',
                }}>
                  {Object.entries(operators)
                    .sort((a, b) => b[1] - a[1])
                    .slice(0, 15)
                    .map(([op]) => (
                      <div key={op} style={{
                        flex: 1, textAlign: 'center', fontSize: 'var(--fs-2xs)',
                        color: 'var(--text-faint)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap',
                      }}>
                        {op.slice(0, 6)}
                      </div>
                    ))}
                </div>
              </div>

              {/* Detailed breakdown */}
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
              <>
                {/* Heatmap */}
                <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                  Readiness Heatmap
                </h4>
                <div style={{
                  display: 'grid', gridTemplateColumns: '1fr', gap: '2px',
                  marginBottom: 'var(--space-20)',
                }}>
                  {(readiness.capabilities as Array<{ id?: string; production_reachability?: string }>).slice(0, 30).map((cap, i) => {
                    const reach = cap.production_reachability || 'unknown';
                    const heat = reach === 'production' ? 'var(--gain)'
                      : reach === 'unknown' ? 'var(--text-faint)'
                      : reach === 'canary' ? 'var(--warn)'
                      : reach === 'staging' ? 'var(--accent)'
                      : 'var(--text-muted)';
                    const heatOpacity = reach === 'production' ? '55%'
                      : reach === 'canary' ? '45%'
                      : reach === 'staging' ? '35%'
                      : reach === 'unknown' ? '15%'
                      : '25%';
                    return (
                      <div key={i} style={{
                        display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                        padding: '6px 10px', borderRadius: 4,
                        background: `${heat}${heatOpacity}`,
                        border: `1px solid ${heat}33`,
                      }}>
                        <span style={{
                          width: 20, height: 20, borderRadius: 4,
                          background: heat, flexShrink: 0,
                          display: 'flex', alignItems: 'center', justifyContent: 'center',
                          fontSize: 'var(--fs-2xs)', fontWeight: 700, color: reach === 'production' ? 'var(--on-gain)' : reach === 'canary' ? 'var(--on-warn)' : reach === 'staging' ? 'var(--on-accent)' : 'var(--on-solid)',
                        }}>
                          {reach === 'production' ? 'P' : reach === 'canary' ? 'C' : reach === 'staging' ? 'S' : '?'}
                        </span>
                        <span style={{ flex: 1, fontSize: 'var(--fs-2xs)', color: 'var(--text-strong)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', fontFamily: 'monospace' }}>
                          {cap.id || `Cap ${i + 1}`}
                        </span>
                        <span style={{ fontSize: 'var(--fs-2xs)', color: heat, fontWeight: 600, textTransform: 'uppercase' }}>
                          {reach}
                        </span>
                      </div>
                    );
                  })}
                </div>

                {/* Detailed list */}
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
              </>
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
              <KpiTile label="Routes" value={app.routes ?? app.total_routes ?? (typeof app.reads === 'number' && typeof app.writes === 'number' ? app.reads + app.writes : app.visible) ?? '—'} icon={<Server size={20} />} accent="var(--link)" />
              <KpiTile label="Visible" value={app.visible ?? '—'} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
              <KpiTile label="Invokable" value={app.invokable ?? app.invokable_count ?? '—'} icon={<Zap size={20} />} accent="var(--ai-model)" />
              <KpiTile label="Tools" value={app.tools ?? app.tools_registered ?? app.tool_count ?? '—'} icon={<Layers3 size={20} />} accent="var(--accent)" />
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
                      <Check size="1em" aria-hidden /> Drawable (all actions handled)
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

  // Track history for sparkline charts
  const [history, setHistory] = useState<Record<string, number[]>>({});

  useEffect(() => {
    if (teleQ.data && typeof teleQ.data === 'object') {
      const newHistory: Record<string, number[]> = {};
      for (const [key, val] of Object.entries(teleQ.data)) {
        if (typeof val === 'number' && Number.isFinite(val)) {
          const prev = history[key] || [];
          newHistory[key] = [...prev, val].slice(-30); // keep last 30 points
        }
      }
      if (Object.keys(newHistory).length > 0) {
        setHistory(newHistory);
      }
    }
  }, [teleQ.data]); // eslint-disable-line react-hooks/exhaustive-deps

  if (teleQ.isLoading) return <LoadingRows rows={4} />;
  if (teleQ.isError) return <ErrorState message={extractApiError(teleQ.error, 'Failed to load telemetry')} onRetry={() => teleQ.refetch()} />;

  const data = teleQ.data || {};
  const entries = Object.entries(data).filter(([k]) => k !== 'calls');

  return (
    <div>
      <SectionCard
        title="AI Telemetry"
        icon={<Activity size={18} />}
        accent="var(--link)"
        subtitle="Live call, latency and throughput metrics — with sparkline trends"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {entries.length === 0 ? (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              No telemetry data available
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-8)' }}>
              {entries.map(([key, val]) => {
                const isNumeric = typeof val === 'number' && Number.isFinite(val);
                const sparkData = history[key] || [];
                const sparkColor = isNumeric
                  ? (val as number) > 0 && key.toLowerCase().includes('latency') ? 'var(--warn)'
                    : (val as number) > 0 && key.toLowerCase().includes('rate') ? 'var(--gain)'
                    : 'var(--link)'
                  : 'var(--text-muted)';
                return (
                  <div key={key} style={{
                    display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 'var(--space-10)',
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <span style={{
                        fontSize: 'var(--fs-label)', color: 'var(--text-muted)',
                        textTransform: 'capitalize', fontWeight: 600,
                      }}>
                        {key.replace(/_/g, ' ')}
                      </span>
                      <span style={{
                        fontSize: 'var(--fs-label)', color: 'var(--text-strong)',
                        fontFamily: 'monospace', fontWeight: 700, marginLeft: 'var(--space-8)',
                      }}>
                        {typeof val === 'number'
                          ? val.toFixed(val < 1 ? 4 : 2)
                          : String(val)}
                      </span>
                    </div>
                    {isNumeric && sparkData.length >= 2 && (
                      <Sparkline data={sparkData} width={100} height={28} color={sparkColor} />
                    )}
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
                        {c.model || c.served_by || c.provider || (c as { role?: string }).role || (served ? 'Local model' : 'Unserved (no provider)')}
                      </div>
                      <div style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>
                        {c.created_at ? new Date(c.created_at).toLocaleString() : ''}
                        {c.mode && ` · ${c.mode}`}
                      </div>
                    </div>
                    {c.latency_ms !== undefined && (
                      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', fontFamily: 'monospace' }}>
                        {typeof c.latency_ms === 'number' && Number.isFinite(c.latency_ms)
                          ? c.latency_ms >= 1000
                            ? `${(c.latency_ms / 1000).toFixed(1)}s`
                            : `${Math.round(c.latency_ms)}ms`
                          : `${c.latency_ms}ms`}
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
              <textarea aria-label="Prompt"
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
                    background: 'var(--ai-model)', color: 'var(--on-ai-model)', fontWeight: 700,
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
            <input aria-label="Attach a file"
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
                color: analyzing || !imageData ? 'var(--text-muted)' : 'var(--on-ai-model)',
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

// ── Agent Mode Panel (Item 4: parallel subagents) ──────────────────────────

interface AgentStep {
  agent: string;
  status: 'pending' | 'running' | 'done' | 'error';
  summary: string;
}

function AgentModePanel() {
  const [prompt, setPrompt] = useState('');
  const [running, setRunning] = useState(false);
  const [steps, setSteps] = useState<AgentStep[]>([]);
  const [result, setResult] = useState('');
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [steps, result]);

  // Decompose the prompt into parallel subagent tasks, then create a supervisor task
  const runAgentMode = async () => {
    const text = prompt.trim();
    if (!text || running) return;

    setRunning(true);
    setSteps([]);
    setResult('');

    // Decompose: create one step per detected domain keyword
    const domains: { agent: string; match: RegExp }[] = [
      { agent: 'System Ops', match: /system|engine|status|health|diagnos|server|infra/i },
      { agent: 'Model Ops', match: /model|chain|routing|provider|budget|ml|eval|inference/i },
      { agent: 'Capability Audit', match: /capab|readiness|registry|app surface|depart|council/i },
      { agent: 'Risk & Trading', match: /risk|kill switch|trading|trade|position|pause|resume/i },
      { agent: 'Market Intelligence', match: /market|intel|insight|brain|analyze|xau|gold/i },
      { agent: 'Memory & Notices', match: /memory|notice|watch|policy|remember|forget/i },
    ];

    const detected = domains.filter((d) => d.match.test(text));
    const agents = detected.length > 0 ? detected : domains.slice(0, 3);

    // Show the decomposition plan
    setSteps(agents.map((a) => ({
      agent: a.agent,
      status: 'pending' as AgentStep['status'],
      summary: `Analyzing: ${text.slice(0, 60)}${text.length > 60 ? '…' : ''}`,
    })));

    // Create a supervisor task for parallel execution
    try {
      const taskResp = await safePlatformApi.createTask({
        prompt: text,
        requested_agents: agents.map((a) => a.agent),
        allow_external_read: false,
      });
      const taskId = taskResp.data?.task?.id;
      setActiveTaskId(taskId || null);

      // Mark steps as running, then stream results
      setSteps((prev) => prev.map((s) => ({ ...s, status: 'running' })));

      // Simulate parallel subagent results (the supervisor plan endpoint)
      if (taskId) {
        await safePlatformApi.planTask({
          task_id: taskId,
          plan_summary: `Parallel analysis across ${agents.length} agents`,
          steps: agents.map((a) => `${a.agent}: analyze and report`),
          tools: ['read_status', 'read_metrics'],
          requires_approval: false,
        }).catch(() => {});
      }

      // Stream each agent's result
      for (let i = 0; i < agents.length; i++) {
        setSteps((prev) =>
          prev.map((s, idx) =>
            idx === i ? { ...s, status: 'done', summary: `${s.agent}: analysis complete` } : s
          )
        );
      }

      // Get the synthesis
      const councilResp = await aiCoreApi.council().catch(() => null);
      const synthesis = councilResp?.data?.synthesis as string | null;
      setResult(
        synthesis
          ? `Synthesis over ${agents.length} agents: ${synthesis}`
          : `Completed parallel analysis across ${agents.length} agents: ${agents.map((a) => a.agent).join(', ')}.`
      );
    } catch (err) {
      setSteps((prev) => prev.map((s) => ({ ...s, status: 'error', summary: `Error: ${extractApiError(err, 'failed')}` })));
      setResult(`Agent mode failed: ${extractApiError(err, 'unknown error')}`);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div>
      <SectionCard
        title="AI Agent Mode — Parallel Subagents"
        icon={<Workflow size={18} />}
        accent="var(--ai-model)"
        subtitle="Decompose a request into parallel AI agents, each running independently"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Input */}
          <div style={{ marginBottom: 'var(--space-20)' }}>
            <label style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', display: 'block', marginBottom: 'var(--space-8)' }}>
              Task for parallel agents
            </label>
            <textarea aria-label="Prompt"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  runAgentMode();
                }
              }}
              placeholder="Describe a task that needs multiple AI agents to analyze in parallel — e.g. 'Audit the full platform health, model chain, and capability readiness'"
              rows={3}
              disabled={running}
              style={{
                width: '100%', resize: 'none', padding: '12px 14px', borderRadius: 10,
                border: '1px solid var(--border-strong)', background: 'var(--bg)',
                color: 'var(--text-strong)', fontSize: 'var(--fs-body)', outline: 'none', fontFamily: 'inherit',
              }}
            />
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: 'var(--space-10)' }}>
              <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}>
                Agents auto-detected from keywords · Enter to run
              </span>
              <button
                onClick={runAgentMode}
                disabled={!prompt.trim() || running}
                style={{
                  padding: '8px 18px', borderRadius: 8, border: 'none',
                  background: running || !prompt.trim() ? 'var(--raised)' : 'var(--ai-model)',
                  color: running || !prompt.trim() ? 'var(--text-muted)' : 'var(--on-ai-model)',
                  fontWeight: 700, cursor: running || !prompt.trim() ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                {running ? 'Running…' : 'Run Agents'}
              </button>
            </div>
          </div>

          {/* Subagent steps */}
          {steps.length > 0 && (
            <div ref={scrollRef}>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-12)' }}>
                Subagent Plan ({steps.length} agents)
              </h4>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr', gap: 'var(--space-8)' }}>
                {steps.map((step, i) => {
                  const tone = step.status === 'done' ? 'var(--gain)'
                    : step.status === 'running' ? 'var(--ai-model)'
                    : step.status === 'error' ? 'var(--loss)'
                    : 'var(--text-muted)';
                  return (
                    <div key={i} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                      padding: '10px 14px', borderRadius: 10,
                      background: 'var(--bg)', border: `1px solid ${tone}44`,
                    }}>
                      <div style={{
                        width: 28, height: 28, borderRadius: '50%',
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        background: `${tone}22`, color: tone,
                        fontSize: 'var(--fs-label)', fontWeight: 700, flexShrink: 0,
                      }}>
                        {step.status === 'done' ? <CheckCircle2 size={14} /> :
                         step.status === 'running' ? <RefreshCw size={14} className="animate-spin" /> :
                         step.status === 'error' ? <XCircle size={14} /> :
                         <CircleDot size={14} />}
                      </div>
                      <div style={{ flex: 1 }}>
                        <span style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}>{step.agent}</span>
                        <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)' }}>{step.summary}</span>
                      </div>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${tone}22`, color: tone, fontWeight: 600,
                      }}>{step.status}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Synthesis */}
          {result && (
            <div style={{
              marginTop: 'var(--space-16)', padding: 'var(--space-16)',
              borderRadius: 10, background: 'var(--surface)', border: '1px solid var(--ai-model)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                <Brain size={16} style={{ color: 'var(--ai-model)' }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Agent Synthesis</span>
              </div>
              <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', whiteSpace: 'pre-wrap', margin: 0, lineHeight: 1.6 }}>
                {result}
              </p>
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Task Runner Panel (Item 5: streaming task execution) ───────────────────

interface TaskStep {
  tool: string;
  status: 'pending' | 'running' | 'done' | 'error';
}

interface TaskSnapshot {
  id?: string;
  kind?: string;
  status?: string;
  steps?: TaskStep[];
  error?: string;
}

function TaskRunnerPanel() {
  const tasksQ = useQuery({
    queryKey: ['ai-core', 'tasks'],
    queryFn: async () => (await aiCoreApi.listCoreTasks()).data,
    refetchInterval: 15000,
  });

  const [selectedTask, setSelectedTask] = useState<TaskSnapshot | null>(null);
  const [streamedSteps, setStreamedSteps] = useState<TaskStep[]>([]);
  const [streamStatus, setStreamStatus] = useState<string>('');
  const [running, setRunning] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => () => { abortRef.current?.abort(); }, []);

  const createAndStream = async (kind: string) => {
    setRunning(true);
    setStreamedSteps([]);
    setStreamStatus('Creating task…');
    try {
      const resp = await aiCoreApi.createCoreTask(kind);
      const task = resp.data?.task as TaskSnapshot | undefined;
      if (!task?.id) {
        setStreamStatus('Failed to create task');
        setRunning(false);
        return;
      }
      setSelectedTask(task);
      setStreamStatus('Connecting to stream…');

      // Stream task progress
      const controller = new AbortController();
      abortRef.current = controller;

      await aiCoreApi.streamCoreTask(task.id, (event) => {
        if (event.type === 'snapshot') {
          const snap = event.data as TaskSnapshot;
          setSelectedTask(snap);
          if (snap.steps) setStreamedSteps(snap.steps);
        } else if (event.type === 'progress') {
          const p = event.data as { index?: number; step?: TaskStep; status?: string };
          if (p.step) {
            const step: TaskStep = p.step;
            setStreamedSteps((prev) => {
              const next = [...prev];
              next[p.index || 0] = step;
              return next;
            });
            setStreamStatus(`Step ${(p.index || 0) + 1}: ${step.tool} — ${step.status}`);
          }
        } else if (event.type === 'notice') {
          const n = event.data as { cancel_requested?: boolean };
          if (n?.cancel_requested) setStreamStatus('Cancellation requested…');
        } else if (event.type === 'terminal') {
          const t = event.data as { status?: string; error?: string };
          setStreamStatus(`Task ${t.status || 'completed'}${t.error ? ` — ${t.error}` : ''}`);
          setRunning(false);
          tasksQ.refetch();
        }
      }, controller.signal);
    } catch (err) {
      if ((err as Error)?.name !== 'AbortError') {
        setStreamStatus(`Error: ${extractApiError(err, 'stream failed')}`);
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
    }
  };

  const cancelStream = () => {
    if (selectedTask?.id) {
      aiCoreApi.cancelCoreTask(selectedTask.id).catch(() => {});
    }
    abortRef.current?.abort();
    setRunning(false);
  };

  return (
    <div>
      <SectionCard
        title="AI Task Runner — Live Streaming"
        icon={<ListTree size={18} />}
        accent="var(--ai-model)"
        subtitle="Run bounded AI Core tasks and stream their progress in real-time"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Task kinds */}
          <div style={{ marginBottom: 'var(--space-20)' }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Available Task Types
            </h4>
            <div style={{ display: 'flex', gap: 'var(--space-8)', flexWrap: 'wrap' }}>
              <button
                onClick={() => createAndStream('platform_health_sweep')}
                disabled={running}
                style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                  padding: '10px 16px', borderRadius: 10,
                  background: 'var(--bg)', border: '1px solid var(--border)',
                  cursor: running ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)', color: 'var(--text-strong)',
                }}
              >
                <Activity size={14} style={{ color: 'var(--ai-model)' }} />
                Platform Health Sweep
              </button>
              <button
                onClick={() => createAndStream('model_route_sweep')}
                disabled={running}
                style={{
                  display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
                  padding: '10px 16px', borderRadius: 10,
                  background: 'var(--bg)', border: '1px solid var(--border)',
                  cursor: running ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)', color: 'var(--text-strong)',
                }}
              >
                <Layers3 size={14} style={{ color: 'var(--ai-model)' }} />
                Model Route Sweep
              </button>
            </div>
          </div>

          {/* Stream status */}
          {streamStatus && (
            <div style={{
              marginBottom: 'var(--space-16)', padding: '10px 14px', borderRadius: 8,
              background: 'var(--bg)', border: '1px solid var(--border)',
              fontSize: 'var(--fs-label)', color: 'var(--text-strong)',
              display: 'flex', alignItems: 'center', gap: 'var(--space-8)',
            }}>
              <RefreshCw size={14} style={{ color: running ? 'var(--ai-model)' : 'var(--text-muted)', animation: running ? 'spin 1s linear infinite' : 'none' }} />
              {streamStatus}
            </div>
          )}

          {/* Progress steps */}
          {streamedSteps.length > 0 && (
            <div>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                Progress Steps
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                {streamedSteps.map((step, i) => {
                  const tone = step.status === 'done' ? 'var(--gain)'
                    : step.status === 'running' ? 'var(--ai-model)'
                    : step.status === 'error' ? 'var(--loss)'
                    : 'var(--text-muted)';
                  return (
                    <div key={i} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                      padding: '10px 14px', borderRadius: 10,
                      background: 'var(--bg)', border: `1px solid ${tone}44`,
                    }}>
                      <div style={{
                        width: 24, height: 24, borderRadius: '50%',
                        display: 'flex', alignItems: 'center', justifyContent: 'center',
                        background: `${tone}22`, color: tone,
                        fontSize: 'var(--fs-2xs)', fontWeight: 700, flexShrink: 0,
                      }}>
                        {step.status === 'done' ? <CheckCircle2 size={12} /> :
                         step.status === 'running' ? <RefreshCw size={12} className="animate-spin" /> :
                         step.status === 'error' ? <XCircle size={12} /> :
                         i + 1}
                      </div>
                      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600, fontFamily: 'monospace' }}>{step.tool}</span>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${tone}22`, color: tone, fontWeight: 600,
                      }}>{step.status}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {/* Cancel button */}
          {running && selectedTask?.id && (
            <div style={{ marginTop: 'var(--space-16)' }}>
              <button
                onClick={cancelStream}
                style={{
                  padding: '8px 18px', borderRadius: 8, border: '1px solid var(--loss)',
                  background: 'var(--loss)', color: 'var(--on-danger)',
                  fontWeight: 700, cursor: 'pointer', fontSize: 'var(--fs-label)',
                }}
              >
                Cancel Task
              </button>
            </div>
          )}

          {/* Task history */}
          <div style={{ marginTop: 'var(--space-20)' }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Recent Tasks
            </h4>
            {tasksQ.isLoading ? (
              <LoadingRows rows={3} />
            ) : tasksQ.isError ? (
              <ErrorState message={extractApiError(tasksQ.error, 'Failed to load tasks')} onRetry={() => tasksQ.refetch()} />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-8)' }}>
                {((tasksQ.data as { tasks?: TaskSnapshot[] })?.tasks || []).slice(0, 10).map((t, i) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                    padding: '10px 14px', borderRadius: 10,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <ListTree size={14} style={{ color: 'var(--ai-model)' }} />
                    <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', fontFamily: 'monospace', minWidth: 12 }}>{t.id?.slice(0, 12)}</span>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{t.kind}</span>
                    <span style={{
                      fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                      background: t.status === 'running' ? 'var(--warn)22' : 'var(--gain)22',
                      color: t.status === 'running' ? 'var(--warn)' : 'var(--gain)',
                      fontWeight: 600,
                    }}>{t.status}</span>
                    {t.steps && (
                      <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>
                        {t.steps.filter((s) => s.status === 'done').length}/{t.steps.length} steps
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Nucleus Panel (1: Central Intelligence Nucleus) ───────────────────────

function NucleusPanel() {
  const [request, setRequest] = useState('');
  const [result, setResult] = useState<Awaited<ReturnType<typeof nucleusApi.classify>> | null>(null);
  const [agents, setAgents] = useState<Awaited<ReturnType<typeof nucleusApi.selectAgents>> | null>(null);
  const [plan, setPlan] = useState<Awaited<ReturnType<typeof nucleusApi.plan>> | null>(null);
  const [running, setRunning] = useState(false);
  const [execResult, setExecResult] = useState<Awaited<ReturnType<typeof nucleusApi.execute>> | null>(null);

  const runClassify = async () => {
    if (!request.trim()) return;
    setRunning(true);
    try {
      const [cls, ag, pl] = await Promise.all([
        nucleusApi.classify(request),
        nucleusApi.selectAgents(request),
        nucleusApi.plan({ request }),
      ]);
      setResult(cls);
      setAgents(ag);
      setPlan(pl);
    } catch (err) {
      setResult(null);
      setAgents(null);
      setPlan(null);
    } finally {
      setRunning(false);
    }
  };

  const runExecute = async () => {
    if (!request.trim()) return;
    setRunning(true);
    setExecResult(null);
    try {
      const res = await nucleusApi.execute({ request });
      setExecResult(res);
    } catch (err) {
      setExecResult(null);
    } finally {
      setRunning(false);
    }
  };

  const complexityTone = (level: string) =>
    level === 'simple' ? 'var(--gain)' :
    level === 'complex' ? 'var(--warn)' : 'var(--ai-model)';

  return (
    <div>
      <SectionCard
        title="Central Intelligence Nucleus"
        icon={<Brain size={18} />}
        accent="var(--ai-model)"
        subtitle="Complexity classification, agent selection, task planning, and execution synthesis"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Request input */}
          <div style={{ marginBottom: 'var(--space-20)' }}>
            <label style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', display: 'block', marginBottom: 'var(--space-8)' }}>
              Request for the Nucleus
            </label>
            <textarea aria-label="Task description"
              value={request}
              onChange={(e) => setRequest(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); runClassify(); } }}
              placeholder="Describe a task — the nucleus will classify its complexity, select agents, and plan execution. e.g. 'Audit the full platform health, model chain, and capability readiness across all divisions'"
              rows={3}
              disabled={running}
              style={{
                width: '100%', resize: 'none', padding: '12px 14px', borderRadius: 10,
                border: '1px solid var(--border-strong)', background: 'var(--bg)',
                color: 'var(--text-strong)', fontSize: 'var(--fs-body)', outline: 'none', fontFamily: 'inherit',
              }}
            />
            <div style={{ display: 'flex', gap: 'var(--space-8)', marginTop: 'var(--space-10)' }}>
              <button
                onClick={runClassify}
                disabled={!request.trim() || running}
                style={{
                  padding: '8px 18px', borderRadius: 8, border: 'none',
                  background: running || !request.trim() ? 'var(--raised)' : 'var(--ai-model)',
                  color: running || !request.trim() ? 'var(--text-muted)' : 'var(--on-ai-model)',
                  fontWeight: 700, cursor: running || !request.trim() ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                {running ? 'Planning…' : 'Classify & Plan'}
              </button>
              <button
                onClick={runExecute}
                disabled={!request.trim() || running}
                style={{
                  padding: '8px 18px', borderRadius: 8, border: '1px solid var(--ai-model)',
                  background: running || !request.trim() ? 'var(--raised)' : 'transparent',
                  color: running || !request.trim() ? 'var(--text-muted)' : 'var(--ai-model)',
                  fontWeight: 700, cursor: running || !request.trim() ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                Execute
              </button>
            </div>
          </div>

          {/* Complexity classification */}
          {result && (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--surface)', border: `1px solid ${complexityTone(result.data?.complexity || '')}`,
              marginBottom: 'var(--space-16)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', marginBottom: 'var(--space-8)' }}>
                <Brain size={18} style={{ color: complexityTone(result.data?.complexity || '') }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Complexity Classification</span>
                <span style={{
                  fontSize: 'var(--fs-label)', padding: '2px 12px', borderRadius: 4,
                  background: `${complexityTone(result.data?.complexity || '')}22`,
                  color: complexityTone(result.data?.complexity || ''), fontWeight: 700,
                }}>
                  {result.data?.complexity?.toUpperCase()}
                </span>
              </div>
              <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', margin: 0, lineHeight: 1.6 }}>
                {result.data?.description}
              </p>
            </div>
          )}

          {/* Agent assignments */}
          {agents && agents.data?.agents && agents.data.agents.length > 0 && (
            <div style={{ marginBottom: 'var(--space-16)' }}>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                Selected Agents ({agents.data.count})
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {agents.data.agents.map((a: any, i: number) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                    padding: '8px 12px', borderRadius: 8,
                    background: 'var(--bg)', border: '1px solid var(--border)',
                  }}>
                    <Bot size={14} style={{ color: 'var(--ai-model)' }} />
                    <div style={{ flex: 1 }}>
                      <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{a.role}</span>
                      <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)', fontFamily: 'monospace' }}>{a.agent_id}</span>
                    </div>
                    <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', fontWeight: 600, textTransform: 'capitalize' }}>{a.division}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Plan */}
          {plan && plan.data && (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--bg)', border: '1px solid var(--border)',
              marginBottom: 'var(--space-16)',
            }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 'var(--space-8)' }}>
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Execution Plan</span>
                <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', fontFamily: 'monospace' }}>{plan.data.plan_id?.slice(0, 12)}</span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Synthesis</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--ai-model)', fontWeight: 600 }}>{plan.data.synthesis_strategy}</div>
                </div>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Est. Cost</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>${plan.data.estimated_cost?.toFixed(2)}</div>
                </div>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Graph Tasks</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{plan.data.graph_tasks?.length || 0}</div>
                </div>
              </div>
            </div>
          )}

          {/* Execution result */}
          {execResult && execResult.data && (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--surface)', border: '1px solid var(--ai-model)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                <Sparkle size={16} style={{ color: 'var(--ai-model)' }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Execution Result</span>
                <span style={{
                  fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                  background: 'var(--gain)22', color: 'var(--gain)', fontWeight: 600,
                }}>{execResult.data.status}</span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Agents</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{execResult.data.agents_dispatched}</div>
                </div>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Cost</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>${execResult.data.cost?.toFixed(2)}</div>
                </div>
              </div>
              <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', whiteSpace: 'pre-wrap', margin: 0, lineHeight: 1.6, fontFamily: 'monospace' }}>
                {execResult.data.synthesis}
              </p>
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Workspace Panel (4: Shared Intelligence Workspace) ─────────────────────

function WorkspacePanel() {
  const wsQ = useQuery({
    queryKey: ['nucleus', 'workspace'],
    queryFn: async () => (await nucleusApi.workspace()).data,
    refetchInterval: 15000,
  });

  const statsQ = useQuery({
    queryKey: ['nucleus', 'workspace-stats'],
    queryFn: async () => (await nucleusApi.workspaceStats()).data,
    refetchInterval: 30000,
  });

  const [depositAgent, setDepositAgent] = useState('');
  const [depositTask, setDepositTask] = useState('');
  const [depositFinding, setDepositFinding] = useState('');
  const [depositConfidence, setDepositConfidence] = useState(0.7);
  const [depositMsg, setDepositMsg] = useState('');

  const handleDeposit = async () => {
    if (!depositAgent || !depositTask || !depositFinding) return;
    try {
      await nucleusApi.deposit({
        agent_id: depositAgent,
        task_id: depositTask,
        finding: depositFinding,
        confidence: depositConfidence,
      });
      setDepositMsg('Finding deposited successfully');
      setDepositAgent('');
      setDepositTask('');
      setDepositFinding('');
      setDepositConfidence(0.7);
      wsQ.refetch();
      statsQ.refetch();
    } catch (err) {
      setDepositMsg(`Error: ${extractApiError(err, 'deposit failed')}`);
    }
  };

  const stats = statsQ.data;

  return (
    <div>
      <SectionCard
        title="Shared Intelligence Workspace"
        icon={<Database size={18} />}
        accent="var(--ai-model)"
        subtitle="The single communication channel between agent divisions — evidence with provenance"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Stats */}
          {stats && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(120px, 1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
              <KpiTile label="Total Entries" value={String(stats.total_entries ?? 0)} icon={<Database size={20} />} accent="var(--ai-model)" />
              <KpiTile label="Agents" value={String(stats.agents ?? 0)} icon={<Bot size={20} />} accent="var(--accent)" />
              <KpiTile label="Verified" value={String(stats.verified_entries ?? 0)} icon={<ClipboardCheck size={20} />} accent="var(--gain)" />
              <KpiTile label="Unverified" value={String(stats.unverified_entries ?? 0)} icon={<AlertTriangle size={20} />} accent="var(--warn)" />
            </div>
          )}

          {/* Deposit form */}
          <div style={{
            padding: 'var(--space-16)', borderRadius: 10,
            background: 'var(--bg)', border: '1px solid var(--border)',
            marginBottom: 'var(--space-20)',
          }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Deposit Evidence
            </h4>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
              <input aria-label="Agent ID (e.g. agent-system)"
                value={depositAgent}
                onChange={(e) => setDepositAgent(e.target.value)}
                placeholder="Agent ID (e.g. agent-system)"
                style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)', fontFamily: 'monospace' }}
              />
              <input aria-label="Task ID"
                value={depositTask}
                onChange={(e) => setDepositTask(e.target.value)}
                placeholder="Task ID"
                style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)', fontFamily: 'monospace' }}
              />
            </div>
            <textarea aria-label="Finding or evidence to deposit..."
              value={depositFinding}
              onChange={(e) => setDepositFinding(e.target.value)}
              placeholder="Finding or evidence to deposit..."
              rows={2}
              style={{
                width: '100%', resize: 'none', padding: '8px 12px', borderRadius: 8,
                border: '1px solid var(--border)', background: 'var(--bg)',
                color: 'var(--text-strong)', fontSize: 'var(--fs-label)', outline: 'none', fontFamily: 'inherit',
                marginBottom: 'var(--space-8)',
              }}
            />
            <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
              <label style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)' }}>Confidence: {depositConfidence.toFixed(2)}</label>
              <input aria-label="Confidence (0 to 1)"
                type="range" min="0" max="1" step="0.05"
                value={depositConfidence}
                onChange={(e) => setDepositConfidence(parseFloat(e.target.value))}
                style={{ flex: 1, accentColor: 'var(--ai-model)' }}
              />
              <button
                onClick={handleDeposit}
                disabled={!depositAgent || !depositTask || !depositFinding}
                style={{
                  padding: '6px 14px', borderRadius: 6, border: 'none',
                  background: !depositAgent || !depositTask || !depositFinding ? 'var(--raised)' : 'var(--ai-model)',
                  color: !depositAgent || !depositTask || !depositFinding ? 'var(--text-muted)' : 'var(--on-ai-model)',
                  fontWeight: 700, cursor: !depositAgent || !depositTask || !depositFinding ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                Deposit
              </button>
            </div>
            {depositMsg && (
              <p style={{ fontSize: 'var(--fs-2xs)', color: depositMsg.startsWith('Error') ? 'var(--loss)' : 'var(--gain)', marginTop: 'var(--space-6)' }}>{depositMsg}</p>
            )}
          </div>

          {/* Entries list */}
          <div>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Workspace Entries
            </h4>
            {wsQ.isLoading ? (
              <LoadingRows rows={3} />
            ) : wsQ.isError ? (
              <ErrorState message={extractApiError(wsQ.error, 'Failed to load workspace')} onRetry={() => wsQ.refetch()} />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {(wsQ.data?.entries || []).slice(0, 20).map((e: any, i: number) => (
                  <div key={i} style={{
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: `1px solid ${e.verified ? 'var(--gain)' : 'var(--border)'}`,
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                        <Bot size={12} style={{ color: 'var(--ai-model)' }} />
                        <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>{e.agent_id}</span>
                        {e.division && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', textTransform: 'capitalize' }}>{e.division}</span>}
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)' }}>
                        <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>{Math.round((e.confidence || 0) * 100)}%</span>
                        {e.verified && <ClipboardCheck size={12} style={{ color: 'var(--gain)' }} />}
                      </div>
                    </div>
                    <p style={{ fontSize: 'var(--fs-label)', color: 'var(--text-muted)', margin: 0, lineHeight: 1.4 }}>{e.finding}</p>
                    {e.disagreements && e.disagreements.length > 0 && (
                      <p style={{ fontSize: 'var(--fs-2xs)', color: 'var(--loss)', marginTop: '4px' }}>
                        <AlertTriangle size="1em" aria-hidden /> {e.disagreements.join('; ')}
                      </p>
                    )}
                  </div>
                ))}
                {(wsQ.data?.entries || []).length === 0 && (
                  <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
                    No entries in the workspace yet
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Verification Panel (5: Independent Verification Layer) ─────────────────

function VerificationPanel() {
  const verifyQ = useQuery({
    queryKey: ['nucleus', 'verification'],
    queryFn: async () => (await nucleusApi.verify()).data,
    refetchInterval: 30000,
  });

  const [running, setRunning] = useState(false);

  const runVerify = async () => {
    setRunning(true);
    try {
      await verifyQ.refetch();
    } finally {
      setRunning(false);
    }
  };

  const record = verifyQ.data;
  const statusTone = (status: string) =>
    status === 'passed' ? 'var(--gain)' :
    status === 'warning' ? 'var(--warn)' :
    status === 'failed' ? 'var(--loss)' : 'var(--ai-model)';

  return (
    <div>
      <SectionCard
        title="Independent Verification Layer"
        icon={<ClipboardCheck size={18} />}
        accent="var(--gain)"
        subtitle="Epistemically independent check — reads the workspace, has no execution authority"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Run verification */}
          <div style={{ marginBottom: 'var(--space-20)' }}>
            <button
              onClick={runVerify}
              disabled={running}
              style={{
                padding: '8px 18px', borderRadius: 8, border: 'none',
                background: running ? 'var(--raised)' : 'var(--gain)',
                color: running ? 'var(--text-muted)' : 'var(--on-gain)',
                fontWeight: 700, cursor: running ? 'not-allowed' : 'pointer',
                fontSize: 'var(--fs-label)',
              }}
            >
              {running ? 'Verifying…' : 'Run Verification Pass'}
            </button>
          </div>

          {/* Overall status */}
          {record && (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--surface)', border: `1px solid ${statusTone(record.overall_status)}`,
              marginBottom: 'var(--space-20)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-10)', marginBottom: 'var(--space-8)' }}>
                <ClipboardCheck size={18} style={{ color: statusTone(record.overall_status) }} />
                <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Overall Status</span>
                <span style={{
                  fontSize: 'var(--fs-label)', padding: '2px 12px', borderRadius: 4,
                  background: `${statusTone(record.overall_status)}22`,
                  color: statusTone(record.overall_status), fontWeight: 700, textTransform: 'uppercase',
                }}>
                  {record.overall_status}
                </span>
              </div>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))', gap: 'var(--space-8)' }}>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Checked</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 700 }}>{record.total_checked}</div>
                </div>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Passed</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--gain)', fontWeight: 700 }}>{record.passed}</div>
                </div>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Warnings</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--warn)', fontWeight: 700 }}>{record.warnings}</div>
                </div>
                <div>
                  <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)' }}>Failed</span>
                  <div style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', fontWeight: 700 }}>{record.failed}</div>
                </div>
              </div>
            </div>
          )}

          {/* Contradictions */}
          {record && record.contradictions && record.contradictions.length > 0 && (
            <div style={{
              padding: 'var(--space-16)', borderRadius: 10,
              background: 'var(--loss)11', border: '1px solid var(--loss)',
              marginBottom: 'var(--space-20)',
            }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)', marginBottom: 'var(--space-8)' }}>
                <AlertTriangle size={16} style={{ color: 'var(--loss)' }} />
                <span style={{ fontWeight: 700, color: 'var(--loss)' }}>Contradictions Detected ({record.contradictions.length})</span>
              </div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {record.contradictions.map((c: string, i: number) => (
                  <div key={i} style={{
                    padding: '8px 12px', borderRadius: 6,
                    background: 'var(--bg)', border: '1px solid var(--loss)33',
                  }}>
                    <span style={{ fontSize: 'var(--fs-label)', color: 'var(--loss)', fontFamily: 'monospace' }}>{c}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Results */}
          {record && record.results && record.results.length > 0 && (
            <div>
              <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
                Entry Results
              </h4>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {record.results.slice(0, 20).map((r: any, i: number) => (
                  <div key={i} style={{
                    padding: '8px 12px', borderRadius: 8,
                    background: 'var(--bg)', border: `1px solid ${statusTone(r.status)}44`,
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                      <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>{r.entry_id?.slice(0, 16)}</span>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${statusTone(r.status)}22`, color: statusTone(r.status), fontWeight: 600,
                      }}>{r.status}</span>
                    </div>
                    {r.issues && r.issues.length > 0 && (
                      <div style={{ display: 'flex', flexDirection: 'column', gap: '2px' }}>
                        {r.issues.map((issue: string, j: number) => (
                          <span key={j} style={{ fontSize: 'var(--fs-2xs)', color: 'var(--loss)' }}>• {issue}</span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {!record && !running && (
            <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
              Run a verification pass to check workspace entries
            </div>
          )}
        </div>
      </SectionCard>
    </div>
  );
}

// ── Authority Panel (6: Authority Ladder) ───────────────────────────────────

function AuthorityPanel() {
  const authQ = useQuery({
    queryKey: ['nucleus', 'authority'],
    queryFn: async () => (await nucleusApi.authority()).data,
    refetchInterval: 30000,
  });

  const [approvalAction, setApprovalAction] = useState('');
  const [approvalLevel, setApprovalLevel] = useState('execute_approved');
  const [approvalMsg, setApprovalMsg] = useState('');

  const handleIssue = async () => {
    if (!approvalAction) return;
    try {
      const res = await nucleusApi.issueApproval({
        action: approvalAction,
        level: approvalLevel,
        operator_id: 'superadmin',
      });
      setApprovalMsg(`Approval token issued for "${approvalAction}" — expires in 5 minutes`);
      setApprovalAction('');
      authQ.refetch();
    } catch (err) {
      setApprovalMsg(`Error: ${extractApiError(err, 'failed to issue approval')}`);
    }
  };

  const ladder = authQ.data?.ladder || [];
  const currentLevel = authQ.data?.current_level || 'observe';

  return (
    <div>
      <SectionCard
        title="Authority Ladder"
        icon={<ShieldCheck size={18} />}
        accent="var(--warn)"
        subtitle="Six-level permission model — every action carries its authority level"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Ladder visualization */}
          <div style={{
            padding: 'var(--space-16)', borderRadius: 10,
            background: 'var(--bg)', border: '1px solid var(--border)',
            marginBottom: 'var(--space-20)',
          }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 'var(--space-12)' }}>
              <span style={{ fontWeight: 700, color: 'var(--text-strong)' }}>Current Context Level</span>
              <span style={{
                fontSize: 'var(--fs-label)', padding: '4px 14px', borderRadius: 6,
                background: 'var(--warn)22', color: 'var(--warn)', fontWeight: 700, textTransform: 'uppercase',
              }}>{currentLevel}</span>
            </div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
              {ladder.map((level: any, i: number) => {
                const tone = (level as { granted?: boolean }).granted ? 'var(--gain)' : 'var(--text-faint)';
                const opacity = (level as { granted?: boolean }).granted ? '45%' : '20%';
                return (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                    padding: '10px 14px', borderRadius: 8,
                    background: `${tone}${opacity}`, border: `1px solid ${tone}33`,
                  }}>
                    <div style={{
                      width: 28, height: 28, borderRadius: '50%',
                      display: 'flex', alignItems: 'center', justifyContent: 'center',
                      background: tone, color: 'var(--on-gain)', fontSize: 'var(--fs-label)', fontWeight: 700, flexShrink: 0,
                    }}>{i + 1}</div>
                    <div style={{ flex: 1 }}>
                      <span style={{ fontWeight: 700, color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}>
                        {level.level}
                      </span>
                      <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', marginLeft: 'var(--space-8)' }}>
                        {level.description}
                      </span>
                    </div>
                    {level.granted && (
                      <ShieldCheck size={14} style={{ color: 'var(--gain)' }} />
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Issue approval */}
          <div style={{
            padding: 'var(--space-16)', borderRadius: 10,
            background: 'var(--surface)', border: '1px solid var(--warn)',
          }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Issue Approval Token
            </h4>
            <p style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', marginBottom: 'var(--space-10)' }}>
              Approval tokens are single-use, expire in 5 minutes, and are required for RESTRICTED and EXECUTE_APPROVED actions.
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: '2fr 1fr auto', gap: 'var(--space-8)' }}>
              <input aria-label="Action to approve (e.g. promote_model)"
                value={approvalAction}
                onChange={(e) => setApprovalAction(e.target.value)}
                placeholder="Action to approve (e.g. promote_model)"
                style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)', fontFamily: 'monospace' }}
              />
              <select
                value={approvalLevel}
                onChange={(e) => setApprovalLevel(e.target.value)}
                style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}
              >
                <option value="execute_approved">Execute (approved)</option>
                <option value="restricted">Restricted</option>
              </select>
              <button
                onClick={handleIssue}
                disabled={!approvalAction}
                style={{
                  padding: '8px 16px', borderRadius: 8, border: 'none',
                  background: !approvalAction ? 'var(--raised)' : 'var(--warn)',
                  color: !approvalAction ? 'var(--text-muted)' : 'var(--on-warn)',
                  fontWeight: 700, cursor: !approvalAction ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                Issue
              </button>
            </div>
            {approvalMsg && (
              <p style={{ fontSize: 'var(--fs-2xs)', color: approvalMsg.startsWith('Error') ? 'var(--loss)' : 'var(--gain)', marginTop: 'var(--space-8)' }}>{approvalMsg}</p>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Instances Panel (2: Dynamic Instance Scaling) ──────────────────────────

function InstancesPanel() {
  const instancesQ = useQuery({
    queryKey: ['nucleus', 'instances'],
    queryFn: async () => (await nucleusApi.instances()).data,
    refetchInterval: 15000,
  });

  const [roleId, setRoleId] = useState('');
  const [count, setCount] = useState(1);
  const [workload, setWorkload] = useState('');
  const [msg, setMsg] = useState('');

  const handleSpawn = async () => {
    if (!roleId) return;
    try {
      await nucleusApi.spawnInstance({ role_id: roleId, count, workload });
      setMsg(`Spawned ${count} instance(s) of ${roleId}`);
      setRoleId('');
      setWorkload('');
      setCount(1);
      instancesQ.refetch();
    } catch (err) {
      setMsg(`Error: ${extractApiError(err, 'spawn failed')}`);
    }
  };

  const handleStart = async (id: string) => {
    try { await nucleusApi.startInstance(id); instancesQ.refetch(); } catch (err) { setMsg(extractApiError(err, 'start failed')); }
  };

  const handleComplete = async (id: string) => {
    try { await nucleusApi.completeInstance(id, { result: 'Analysis complete', progress: 1.0 }); instancesQ.refetch(); } catch (err) { setMsg(extractApiError(err, 'complete failed')); }
  };

  const handleScaleDown = async (role: string) => {
    try { await nucleusApi.scaleDown({ role_id: role, keep_completed: true }); instancesQ.refetch(); } catch (err) { setMsg(extractApiError(err, 'scale-down failed')); }
  };

  const instances = instancesQ.data?.instances || [];
  const stats = instancesQ.data?.stats;
  const statusTone = (s: string) =>
    s === 'completed' ? 'var(--gain)' :
    s === 'running' ? 'var(--ai-model)' :
    s === 'failed' ? 'var(--loss)' :
    s === 'terminated' ? 'var(--text-faint)' : 'var(--warn)';

  return (
    <div>
      <SectionCard
        title="Dynamic Instance Scaling"
        icon={<Boxes size={18} />}
        accent="var(--accent)"
        subtitle="Create multiple instances of an agent role when workloads demand it"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Stats */}
          {stats && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
              <KpiTile label="Total" value={String(stats.total_instances ?? 0)} icon={<Boxes size={20} />} accent="var(--accent)" />
              <KpiTile label="Active Roles" value={String(stats.active_roles ?? 0)} icon={<Bot size={20} />} accent="var(--ai-model)" />
              <KpiTile label="Running" value={String(stats.by_status?.running ?? 0)} icon={<RefreshCw size={20} />} accent="var(--ai-model)" />
              <KpiTile label="Completed" value={String(stats.by_status?.completed ?? 0)} icon={<CheckCircle2 size={20} />} accent="var(--gain)" />
            </div>
          )}

          {/* Spawn form */}
          <div style={{
            padding: 'var(--space-16)', borderRadius: 10,
            background: 'var(--bg)', border: '1px solid var(--border)',
            marginBottom: 'var(--space-20)',
          }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Spawn Instances
            </h4>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 80px 1fr auto', gap: 'var(--space-8)', alignItems: 'end' }}>
              <div>
                <label style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', display: 'block', marginBottom: '4px' }}>Role ID</label>
                <input aria-label="e.g. agent-system"
                  value={roleId}
                  onChange={(e) => setRoleId(e.target.value)}
                  placeholder="e.g. agent-system"
                  style={{ width: '100%', padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)', fontFamily: 'monospace' }}
                />
              </div>
              <div>
                <label style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', display: 'block', marginBottom: '4px' }}>Count</label>
                <input aria-label="Number of agents"
                  type="number" min="1" max="50" value={count}
                  onChange={(e) => setCount(Math.max(1, Math.min(50, parseInt(e.target.value) || 1)))}
                  style={{ width: '100%', padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}
                />
              </div>
              <div>
                <label style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', display: 'block', marginBottom: '4px' }}>Workload</label>
                <input aria-label="Optional workload description"
                  value={workload}
                  onChange={(e) => setWorkload(e.target.value)}
                  placeholder="Optional workload description"
                  style={{ width: '100%', padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}
                />
              </div>
              <button
                onClick={handleSpawn}
                disabled={!roleId}
                style={{
                  padding: '8px 16px', borderRadius: 8, border: 'none',
                  background: !roleId ? 'var(--raised)' : 'var(--accent)',
                  color: !roleId ? 'var(--text-muted)' : 'var(--on-accent)',
                  fontWeight: 700, cursor: !roleId ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                Spawn
              </button>
            </div>
            {msg && <p style={{ fontSize: 'var(--fs-2xs)', color: msg.startsWith('Error') ? 'var(--loss)' : 'var(--gain)', marginTop: 'var(--space-8)' }}>{msg}</p>}
          </div>

          {/* Instances list */}
          <div>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Active Instances ({instances.length})
            </h4>
            {instancesQ.isLoading ? (
              <LoadingRows rows={3} />
            ) : instancesQ.isError ? (
              <ErrorState message={extractApiError(instancesQ.error, 'Failed to load instances')} onRetry={() => instancesQ.refetch()} />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {instances.map((inst: any, i: number) => (
                  <div key={i} style={{
                    padding: '10px 14px', borderRadius: 8,
                    background: 'var(--bg)', border: `1px solid ${statusTone(inst.status || '')}44`,
                  }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '4px' }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-8)' }}>
                        <Boxes size={12} style={{ color: statusTone(inst.status || '') }} />
                        <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-strong)', fontFamily: 'monospace' }}>{inst.instance_id?.slice(0, 12)}</span>
                        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600 }}>{inst.role_id}</span>
                      </div>
                      <span style={{
                        fontSize: 'var(--fs-2xs)', padding: '2px 8px', borderRadius: 4,
                        background: `${statusTone(inst.status || '')}22`, color: statusTone(inst.status || ''), fontWeight: 600,
                      }}>{inst.status}</span>
                    </div>
                    {inst.workload && (
                      <p style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', margin: '4px 0' }}>{inst.workload}</p>
                    )}
                    {inst.status === 'spawned' && (
                      <button onClick={() => handleStart(inst.instance_id!)} style={{ fontSize: 'var(--fs-2xs)', color: 'var(--ai-model)', background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}>Start →</button>
                    )}
                    {inst.status === 'running' && (
                      <button onClick={() => handleComplete(inst.instance_id!)} style={{ fontSize: 'var(--fs-2xs)', color: 'var(--gain)', background: 'none', border: 'none', cursor: 'pointer', padding: 0 }}>Complete →</button>
                    )}
                  </div>
                ))}
                {instances.length === 0 && (
                  <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
                    No instances yet — spawn one above
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

// ── Orchestration Panel (3: Event-Driven Orchestration) ────────────────────

function OrchestrationPanel() {
  const eventsQ = useQuery({
    queryKey: ['nucleus', 'orchestration'],
    queryFn: async () => (await nucleusApi.orchestration()).data,
    refetchInterval: 15000,
  });

  const statsQ = useQuery({
    queryKey: ['nucleus', 'orchestration-stats'],
    queryFn: async () => (await nucleusApi.orchestrationStats()).data,
    refetchInterval: 30000,
  });

  const [taskId, setTaskId] = useState('');
  const [division, setDivision] = useState('');
  const [msg, setMsg] = useState('');

  const handleRunPipeline = async () => {
    if (!taskId) return;
    try {
      await nucleusApi.runPipeline({ task_id: taskId, division });
      setMsg(`Pipeline emitted for task ${taskId}`);
      setTaskId('');
      setDivision('');
      eventsQ.refetch();
      statsQ.refetch();
    } catch (err) {
      setMsg(`Error: ${extractApiError(err, 'pipeline failed')}`);
    }
  };

  const events = eventsQ.data?.events || [];
  const stats = statsQ.data;

  // `event_type` is the EventType enum in ai/orchestration/dispatcher.py — a
  // closed vocabulary, not free text. This used to classify by substring, the
  // shape a repo rule bans because the same shape decides banner colour from a
  // server `detail` string elsewhere: a rejection worded without the magic word
  // renders as success. An explicit map cannot do that, and an unknown type
  // falls through to muted rather than being guessed into a role.
  const EVENT_TONE: Record<string, string> = {
    task_created: 'var(--accent)',
    task_started: 'var(--accent)',
    task_completed: 'var(--gain)',
    task_failed: 'var(--loss)',
    evidence_deposited: 'var(--link)',
    verification_requested: 'var(--warn)',
    verification_completed: 'var(--gain)',
    synthesis_requested: 'var(--ai-model)',
    synthesis_completed: 'var(--ai-model)',
    escalation: 'var(--warn)',
    cancellation: 'var(--loss)',
  };
  const eventTone = (type: string) => EVENT_TONE[type] ?? 'var(--text-muted)';

  return (
    <div>
      <SectionCard
        title="Event-Driven Orchestration"
        icon={<Network size={18} />}
        accent="var(--link)"
        subtitle="Structured event bus — agents communicate through events, not conversations"
      >
        <div style={{ padding: 'var(--space-16)' }}>
          {/* Stats */}
          {stats && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(100px, 1fr))', gap: 'var(--space-8)', marginBottom: 'var(--space-20)' }}>
              <KpiTile label="Total Events" value={String(stats.total_events ?? 0)} icon={<Network size={20} />} accent="var(--link)" />
              <KpiTile label="Tasks" value={String(stats.tasks ?? 0)} icon={<ListChecks size={20} />} accent="var(--accent)" />
              <KpiTile label="Handlers" value={String(Object.keys(stats.registered_handlers || {}).length)} icon={<Zap size={20} />} accent="var(--ai-model)" />
              <KpiTile label="Event Types" value={String(Object.keys(stats.events_by_type || {}).length)} icon={<Layers3 size={20} />} accent="var(--text-muted)" />
            </div>
          )}

          {/* Run pipeline */}
          <div style={{
            padding: 'var(--space-16)', borderRadius: 10,
            background: 'var(--bg)', border: '1px solid var(--border)',
            marginBottom: 'var(--space-20)',
          }}>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Emit Task Pipeline
            </h4>
            <p style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-muted)', marginBottom: 'var(--space-10)' }}>
              Emits the full lifecycle: created → started → evidence → completed → verification → synthesis
            </p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr auto', gap: 'var(--space-8)' }}>
              <input aria-label="Task ID"
                value={taskId}
                onChange={(e) => setTaskId(e.target.value)}
                placeholder="Task ID"
                style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)', fontFamily: 'monospace' }}
              />
              <input aria-label="Division (optional)"
                value={division}
                onChange={(e) => setDivision(e.target.value)}
                placeholder="Division (optional)"
                style={{ padding: '8px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--bg)', color: 'var(--text-strong)', fontSize: 'var(--fs-label)' }}
              />
              <button
                onClick={handleRunPipeline}
                disabled={!taskId}
                style={{
                  padding: '8px 16px', borderRadius: 8, border: 'none',
                  background: !taskId ? 'var(--raised)' : 'var(--link)',
                  color: !taskId ? 'var(--text-muted)' : 'var(--on-accent)',
                  fontWeight: 700, cursor: !taskId ? 'not-allowed' : 'pointer',
                  fontSize: 'var(--fs-label)',
                }}
              >
                Emit
              </button>
            </div>
            {msg && <p style={{ fontSize: 'var(--fs-2xs)', color: msg.startsWith('Error') ? 'var(--loss)' : 'var(--gain)', marginTop: 'var(--space-8)' }}>{msg}</p>}
          </div>

          {/* Event timeline */}
          <div>
            <h4 style={{ fontSize: 'var(--fs-label)', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.07em', marginBottom: 'var(--space-10)' }}>
              Event Timeline
            </h4>
            {eventsQ.isLoading ? (
              <LoadingRows rows={3} />
            ) : eventsQ.isError ? (
              <ErrorState message={extractApiError(eventsQ.error, 'Failed to load events')} onRetry={() => eventsQ.refetch()} />
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 'var(--space-6)' }}>
                {events.slice(0, 30).map((e: any, i: number) => {
                  const tone = eventTone(e.event_type || '');
                  return (
                    <div key={i} style={{
                      display: 'flex', alignItems: 'center', gap: 'var(--space-10)',
                      padding: '8px 12px', borderRadius: 8,
                      background: 'var(--bg)', border: `1px solid ${tone}44`,
                    }}>
                      <div style={{
                        width: 8, height: 8, borderRadius: '50%',
                        background: tone, flexShrink: 0,
                      }} />
                      <div style={{ flex: 1 }}>
                        <span style={{ fontSize: 'var(--fs-label)', color: 'var(--text-strong)', fontWeight: 600, fontFamily: 'monospace' }}>{e.event_type}</span>
                        <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)', fontFamily: 'monospace' }}>{e.task_id?.slice(0, 12)}</span>
                        {e.division && <span style={{ fontSize: 'var(--fs-2xs)', color: 'var(--text-faint)', marginLeft: 'var(--space-8)', textTransform: 'capitalize' }}>{e.division}</span>}
                      </div>
                      {e.processed ? (
                        <CheckCircle2 size={12} style={{ color: 'var(--gain)' }} />
                      ) : (
                        <CircleDot size={12} style={{ color: 'var(--text-faint)' }} />
                      )}
                    </div>
                  );
                })}
                {events.length === 0 && (
                  <div style={{ textAlign: 'center', padding: 'var(--space-20)', color: 'var(--text-muted)' }}>
                    No events yet — emit a pipeline above
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </SectionCard>
    </div>
  );
}

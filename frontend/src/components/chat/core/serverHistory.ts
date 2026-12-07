/**
 * Saved assistant conversations (docs/ai/CHAT_CONTRACT.md): the shapes
 * GET /api/chat/conversations* returns, and how a saved message becomes a
 * turn on screen. Shared by the trader assistant (useChatStream) and the
 * superadmin assistant panel, so both show a saved reply the same way.
 */
import type { ChatToolOutcome, ChatTurn } from './types';

export interface ServerConversation {
  conversation_id: string;
  title: string;
  profile: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface ServerMessage {
  message_id: string;
  role: 'user' | 'assistant';
  content: string;
  /** pending: still being answered; partial: the model stopped early; failed: no answer. */
  status: 'complete' | 'pending' | 'partial' | 'failed' | string;
  mode: 'model' | 'offline' | 'partial' | null | string;
  provider: string | null;
  model: string | null;
  notice: string | null;
  tools: ChatToolOutcome[];
  created_at: string | null;
  completed_at: string | null;
  /** Names the reply in POST /api/chat/feedback; absent on user rows. */
  experience_event_id?: string | null;
}

export interface ServerConversationDetail extends ServerConversation {
  messages: ServerMessage[];
}

/** Who answered: "provider · model", "offline — platform reference", or nothing for a user turn. */
export function servedByOf(mode: string | null | undefined, provider: string | null | undefined, model: string | null | undefined): string | undefined {
  if (mode === 'offline') return 'offline — platform reference';
  return provider ? provider + (model ? ' · ' + model : '') : undefined;
}

const tsOf = (iso: string | null): number => {
  const t = iso ? Date.parse(iso) : NaN;
  return Number.isFinite(t) ? t : 0;
};

/** One saved message as a turn. A pending reply is shown as still being answered. */
export function turnFromServer(m: ServerMessage): ChatTurn {
  const pending = m.status === 'pending';
  const failed = m.status === 'failed' || m.status === 'partial';
  return {
    id: 's-' + m.message_id,
    serverMessageId: m.message_id,
    role: m.role,
    content: m.content || (pending ? '' : failed ? m.notice || 'The turn ended without an answer.' : ''),
    ts: tsOf(m.created_at),
    servedBy: m.role === 'assistant' ? servedByOf(m.mode, m.provider, m.model) : undefined,
    offline: m.mode === 'offline',
    notice: m.notice ?? (pending ? 'Still being answered — this page checks again shortly.' : undefined),
    failed,
    tools: Array.isArray(m.tools) && m.tools.length ? m.tools : undefined,
    experienceEventId: m.role === 'assistant' ? m.experience_event_id ?? undefined : undefined,
    streaming: pending,
  };
}

export const hasPendingReply = (messages: ServerMessage[]): boolean =>
  messages.some((m) => m.role === 'assistant' && m.status === 'pending');

/** HTTP status of a failed request, if it got an answer. */
export const statusOf = (err: unknown): number | undefined =>
  (err as { response?: { status?: number } })?.response?.status;

/**
 * The saved conversation as turns, keeping what only this browser knows about
 * a turn it sent (attached images, the feedback event id, a feedback label)
 * when the server's message is the same one. The server's list is the truth:
 * a local turn the server never saved is not kept.
 */
export function mergeServerTurns(local: ChatTurn[], messages: ServerMessage[]): ChatTurn[] {
  const byServerId = new Map(local.filter((t) => t.serverMessageId).map((t) => [t.serverMessageId as string, t]));
  return messages.map((m) => {
    const saved = turnFromServer(m);
    const mine = byServerId.get(m.message_id);
    if (!mine) return saved;
    return {
      ...saved,
      id: mine.id,
      images: mine.images,
      experienceEventId: mine.experienceEventId ?? saved.experienceEventId,
      feedback: mine.feedback,
      feedbackError: mine.feedbackError,
      // A reply this browser finished keeps its own text if the saved copy is still pending.
      ...(saved.streaming && mine.content && !mine.streaming
        ? { content: mine.content, streaming: false, notice: mine.notice }
        : {}),
    };
  });
}

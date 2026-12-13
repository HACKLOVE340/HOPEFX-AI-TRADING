/**
 * useChatStream — the conversation state every chat surface shares (Admin
 * assistant plan, section B). Moved out of AIChat.tsx with its behaviour
 * unchanged:
 *
 * - The answer streams when `aiAssistantApi.stream` exists and falls back to
 *   `send` (hub context fifth, abort signal sixth) when it does not.
 * - Stop aborts the request and keeps whatever text has arrived, marked
 *   "Generation stopped by you."
 * - A refusal shows the server's reason, not a blanket connection error.
 * - Send and clear share one lock, read through a ref, so a stale dictation
 *   callback cannot overlap them.
 *
 * Only the `user` profile exists. The superadmin profile has its own backend
 * (plan Phase 4) and is refused here until then, rather than quietly talking
 * to the user assistant.
 */
import { useCallback, useEffect, useRef, useState } from 'react';

import type { HubChatContext } from '../../../hub/chatContext';
import { aiAssistantApi } from '../../../hooks/useApi';
import type { ChatAttachment } from '../../../lib/imageAttach';
import type { ProactiveNotice } from '../../ai/proactiveNotices';
import { AI_NOTICE_EVENT } from '../../ai/proactiveNotices';
import type { ChatProfile, ChatReply, ChatToolOutcome, ChatTurn, FeedbackLabel } from './types';

export interface ChatStreamOptions {
  profile: ChatProfile;
  conversationId: string | null;
  generationId?: string;
  /** Display-only Hub state for this turn; never an auth or action channel. */
  hubContext?: HubChatContext;
  /** Called when a send or clear finishes, e.g. to return focus to the input. */
  onSettled?: () => void;
  /** Load the assistant's own notices (default true). The presence speaks
   *  turns and shows no notice list, so it turns this off. */
  withNotices?: boolean;
}

export interface ChatStream {
  turns: ChatTurn[];
  /** Starts a turn. Returns false, and does nothing, when there is nothing to
   *  send or another send or clear is running, so the caller keeps its draft. */
  send: (text: string, images?: ChatAttachment[]) => boolean;
  stop: () => void;
  clear: () => Promise<void>;
  feedback: (turnId: string, eventId: string, label: FeedbackLabel) => Promise<void>;
  sending: boolean;
  canCancel: boolean;
  clearing: boolean;
  clearError: string | null;
  /** Turn whose feedback is being saved, if any. */
  feedbackPending: string | null;
  /** What the assistant raised on its own (risk thresholds). */
  notices: ProactiveNotice[];
  dismissNotice: (id: string) => Promise<void>;
}

/** The server's reason for a refusal, or a sentence that matches what happened. */
export function describeFailure(err: unknown): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response;
  const detail = response?.data?.detail;
  if (typeof detail === 'string' && detail) return detail;
  if (detail && typeof detail === 'object') {
    const msg = (detail as { msg?: string; message?: string }).msg ?? (detail as { message?: string }).message;
    if (msg) return msg;
  }
  if (response?.status === 401) return 'Your session has expired — sign in again to keep chatting.';
  if (response?.status === 429) return 'You have reached the AI usage limit for now. Try again later.';
  if (response && (response.status ?? 0) >= 500) return 'The assistant hit a server error. Try again in a moment.';
  const code = (err as { code?: unknown })?.code;
  if (code === 'ECONNABORTED') return 'The model took too long to answer. A local model can be slow on a first request — try again.';
  return "I couldn't reach the assistant just now. Please check your connection and try again.";
}

export const DEFAULT_IMAGE_QUESTION = 'What does this image show?';

/** One turn as `GET /api/chat/conversation` returns it. */
export interface StoredTurn {
  id: string;
  role: string;
  content: string;
  created_at?: string | null;
  meta?: { mode?: string; provider?: string | null; model?: string | null };
}

/** A stored turn as the view renders it; anything that is not a question or an answer is skipped. */
export function restoreTurn(stored: StoredTurn): ChatTurn | null {
  if (stored.role !== 'user' && stored.role !== 'assistant') return null;
  if (typeof stored.content !== 'string') return null;
  const parsed = stored.created_at ? Date.parse(stored.created_at + (stored.created_at.endsWith('Z') ? '' : 'Z')) : NaN;
  const meta = stored.meta ?? {};
  return {
    id: 'stored-' + stored.id,
    role: stored.role,
    content: stored.content,
    ts: Number.isFinite(parsed) ? parsed : Date.now(),
    servedBy: stored.role === 'assistant' ? servedByOf({ mode: meta.mode, provider: meta.provider, model: meta.model }) : undefined,
    offline: stored.role === 'assistant' && meta.mode === 'offline',
  };
}

function servedByOf(data: ChatReply): string | undefined {
  if (data.mode === 'offline') return 'offline — platform reference';
  return data.provider ? data.provider + (data.model ? ' · ' + data.model : '') : undefined;
}

export function useChatStream(opts: ChatStreamOptions): ChatStream {
  const { profile, conversationId, generationId, hubContext, onSettled, withNotices: wantNotices = true } = opts;
  if (profile !== 'user') {
    throw new Error(`The ${profile} assistant is not available yet.`);
  }
  const sessionId = conversationId ?? undefined;

  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [sending, setSending] = useState(false);
  const [canCancel, setCanCancel] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  const [feedbackPending, setFeedbackPending] = useState<string | null>(null);
  const [notices, setNotices] = useState<ProactiveNotice[]>([]);

  const mountedRef = useRef(true);
  const streamAbortRef = useRef<AbortController | null>(null);
  // Dictation can retain a callback from an older render. This lock is read
  // by every callback, so stale closures cannot overlap send and clear.
  const operationRef = useRef(false);
  const releaseOperation = useCallback(() => { operationRef.current = false; }, []);
  const onSettledRef = useRef(onSettled);
  onSettledRef.current = onSettled;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamAbortRef.current?.abort();
      streamAbortRef.current = null;
    };
  }, []);

  // Resume after a reload: the server keeps the conversation
  // (ai/assistant/transcripts.py), so the stored turns are shown again. Read
  // only, and only into an empty view: a turn the person has already started
  // is never replaced. A failure (or 503, history not durable here) is quiet —
  // the chat works without it, as before.
  useEffect(() => {
    let cancelled = false;
    const load = aiAssistantApi.conversation;
    if (typeof load !== 'function') return undefined;
    (async () => {
      try {
        const res = await load(sessionId);
        const stored = (res?.data as { turns?: StoredTurn[] } | undefined)?.turns;
        if (cancelled || !mountedRef.current || !Array.isArray(stored) || stored.length === 0) return;
        const restored = stored.map(restoreTurn).filter((t): t is ChatTurn => t !== null);
        setTurns(prev => (prev.length === 0 ? restored : prev));
      } catch { /* history is an addition; the chat stands without it */ }
    })();
    return () => { cancelled = true; };
  }, [sessionId]);

  // Fetched on open and again whenever one arrives live; a failed fetch is
  // quiet — the chat must work without it.
  const loadNotices = useCallback(async () => {
    try {
      const res = await aiAssistantApi.notices();
      const list = (res?.data as { notices?: ProactiveNotice[] } | undefined)?.notices;
      if (mountedRef.current && Array.isArray(list)) setNotices(list);
    } catch { /* notices are an addition; the chat stands without them */ }
  }, []);
  useEffect(() => {
    if (!wantNotices) return undefined;
    void loadNotices();
    const onLive = () => { void loadNotices(); };
    window.addEventListener(AI_NOTICE_EVENT, onLive);
    return () => window.removeEventListener(AI_NOTICE_EVENT, onLive);
  }, [loadNotices, wantNotices]);
  const dismissNotice = useCallback(async (id: string) => {
    setNotices(prev => prev.filter(n => n.id !== id));
    try { await aiAssistantApi.noticesSeen([id]); } catch { /* shown again next visit — acceptable */ }
  }, []);

  const feedback = useCallback(async (turnId: string, eventId: string, label: FeedbackLabel) => {
    if (feedbackPending) return;
    setFeedbackPending(turnId);
    try {
      await aiAssistantApi.feedback(eventId, label);
      setTurns(prev => prev.map(turn => turn.id === turnId
        ? { ...turn, feedback: label, feedbackError: undefined }
        : turn));
    } catch {
      setTurns(prev => prev.map(turn => turn.id === turnId
        ? { ...turn, feedbackError: 'Feedback could not be saved. Try again.' }
        : turn));
    } finally {
      setFeedbackPending(null);
    }
  }, [feedbackPending]);

  const run = useCallback(async (content: string, pending: ChatAttachment[]) => {
    const userTurn: ChatTurn = {
      id: 'u-' + Date.now(), role: 'user', content, ts: Date.now(),
      images: pending.map(a => ({ name: a.name, preview: a.preview })),
    };
    setTurns(prev => [...prev, userTurn]);
    setSending(true);

    const images = pending.map(a => ({ media_type: a.media_type, data_b64: a.data_b64 }));
    const imagesPayload = images.length ? images : undefined;
    const assistantId = 'a-' + Date.now();
    let receivedStreamText = false;

    const finishStream = (data: ChatReply, failed = false) => {
      const servedBy = servedByOf(data);
      setTurns(prev => {
        const index = prev.findIndex(t => t.id === assistantId);
        const existing = index >= 0 ? prev[index] : undefined;
        const completed: ChatTurn = {
          id: assistantId,
          role: 'assistant',
          content: existing?.content || data.response || (failed ? data.notice || 'The response ended early.' : 'No response.'),
          ts: existing?.ts ?? Date.now(),
          servedBy,
          offline: data.mode === 'offline',
          notice: data.notice ?? undefined,
          tools: Array.isArray(data.tools) ? data.tools : undefined,
          experienceEventId: data.experience_event_id ?? undefined,
          failed: failed || data.mode === 'partial',
          streaming: false,
        };
        if (index < 0) return [...prev, completed];
        const copy = [...prev];
        copy[index] = { ...existing, ...completed };
        return copy;
      });
    };

    try {
      if (typeof aiAssistantApi.stream === 'function') {
        const controller = new AbortController();
        streamAbortRef.current = controller;
        setCanCancel(true);
        await aiAssistantApi.stream(
          content,
          sessionId,
          imagesPayload,
          generationId,
          (event) => {
            if (!mountedRef.current) return;
            if (event.type === 'delta' && event.text) {
              receivedStreamText = true;
              setTurns(prev => {
                const index = prev.findIndex(t => t.id === assistantId);
                if (index < 0) {
                  return [...prev, {
                    id: assistantId, role: 'assistant', content: event.text || '',
                    ts: Date.now(), streaming: true,
                  }];
                }
                const copy = [...prev];
                const current = copy[index];
                if (current) {
                  copy[index] = { ...current, content: current.content + event.text, streaming: true };
                }
                return copy;
              });
            } else if (event.type === 'done') {
              finishStream({
                response: event.response,
                provider: event.provider,
                model: event.model,
                mode: event.mode,
                notice: event.notice,
                images_seen: event.images_seen,
                tools: event.tools as ChatToolOutcome[] | undefined,
                experience_event_id: event.experience_event_id,
              });
            } else if (event.type === 'error') {
              finishStream({
                response: receivedStreamText ? undefined : event.message,
                mode: 'partial',
                notice: event.message || 'The response stream ended early.',
              }, true);
            }
          },
          controller.signal,
          // Only pass the context when there is one, so a caller without it
          // calls the stream exactly as before (the presence pins that call).
          ...(hubContext === undefined ? [] : [hubContext]),
        );
      } else {
        // The non-streaming path gets its own controller, registered in the same
        // ref Stop reads — the request is a 90 s+ turn on a CPU model, so "no way
        // to stop it" was a real cost. Hub context fifth, signal sixth, matching
        // `aiAssistantApi.send`.
        const controller = new AbortController();
        streamAbortRef.current = controller;
        setCanCancel(true);
        const res = generationId
          ? await aiAssistantApi.send(content, sessionId, imagesPayload, generationId, hubContext, controller.signal)
          : await aiAssistantApi.send(content, sessionId, imagesPayload, undefined, hubContext, controller.signal);
        const data = (res.data ?? {}) as ChatReply;
        if (!mountedRef.current) return;
        setTurns(prev => [...prev, {
          id: assistantId, role: 'assistant', content: data.response ?? 'No response.', ts: Date.now(),
          servedBy: servedByOf(data), offline: data.mode === 'offline', notice: data.notice ?? undefined,
          tools: Array.isArray(data.tools) ? data.tools : undefined,
          experienceEventId: data.experience_event_id ?? undefined,
          streaming: false,
        }]);
      }
    } catch (err) {
      if (!mountedRef.current) return;
      if ((err as { name?: string })?.name === 'AbortError') {
        setTurns(prev => {
          const index = prev.findIndex(t => t.id === assistantId);
          if (index < 0) {
            return [...prev, {
              id: assistantId, role: 'assistant', content: 'Response stopped.', ts: Date.now(),
              notice: 'Generation stopped by you.', streaming: false,
            }];
          }
          const copy = [...prev];
          const stopped = copy[index];
          if (stopped) copy[index] = { ...stopped, streaming: false, notice: 'Generation stopped by you.' };
          return copy;
        });
        return;
      }
      const failure = describeFailure(err);
      const failureStatus = (err as { response?: { status?: number } })?.response?.status;
      setTurns(prev => {
        const index = prev.findIndex(t => t.id === assistantId);
        if (index < 0) {
          return [...prev, {
            id: assistantId, role: 'assistant', content: failure, ts: Date.now(), failed: true, streaming: false, failureStatus,
          }];
        }
        const copy = [...prev];
        const failedTurn = copy[index];
        if (failedTurn) copy[index] = { ...failedTurn, failed: true, streaming: false, notice: failure, failureStatus };
        return copy;
      });
    } finally {
      streamAbortRef.current = null;
      releaseOperation();
      if (mountedRef.current) {
        setCanCancel(false);
        setSending(false);
        onSettledRef.current?.();
      }
    }
  }, [sessionId, generationId, hubContext, releaseOperation]);

  const send = useCallback((text: string, images: ChatAttachment[] = []) => {
    const content = text.trim() || (images.length ? DEFAULT_IMAGE_QUESTION : '');
    if (!content || operationRef.current) return false;
    operationRef.current = true;
    void run(content, images);
    return true;
  }, [run]);

  const clear = useCallback(async () => {
    if (operationRef.current) return;
    operationRef.current = true;
    setClearing(true);
    setClearError(null);
    try {
      await aiAssistantApi.clearHistory(sessionId);
      if (mountedRef.current) setTurns([]);
    } catch (err) {
      if (mountedRef.current) setClearError(`Conversation could not be cleared. ${describeFailure(err)}`);
    } finally {
      releaseOperation();
      if (mountedRef.current) { setClearing(false); onSettledRef.current?.(); }
    }
  }, [sessionId, releaseOperation]);

  const stop = useCallback(() => { streamAbortRef.current?.abort(); }, []);

  return {
    turns, send, stop, clear, feedback, sending, canCancel, clearing, clearError,
    feedbackPending, notices, dismissNotice,
  };
}

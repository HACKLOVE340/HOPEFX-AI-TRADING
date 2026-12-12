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
import { useStore } from '../../../store';
import { chatThreadKey } from '../../../lib/continuity';
import type { ChatAttachment } from '../../../lib/imageAttach';
import type { ProactiveNotice } from '../../ai/proactiveNotices';
import { AI_NOTICE_EVENT } from '../../ai/proactiveNotices';
import type { ChatProfile, ChatReply, ChatToolOutcome, ChatTurn, FeedbackLabel } from './types';
import type { ServerConversationDetail } from './serverHistory';
import { describeTiming, type TurnTiming } from '../../../lib/chatLatency';
import { hasPendingReply, mergeServerTurns, servedByOf as savedServedBy, statusOf } from './serverHistory';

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
  /** Read and continue the conversation saved server-side (GET/POST
   *  /api/chat/conversations*). Off by default: the widget, Ask AI, the
   *  Workbench and the presence keep their browser-only threads. */
  serverHistory?: boolean;
  /** How often a reply still being answered is fetched again (default 3 s). */
  historyPollMs?: number;
}

export interface ChatStream {
  turns: ChatTurn[];
  /** Seconds the model has been silent, from the server's `waiting` frames; undefined once a word arrives. */
  waitingS: number | undefined;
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
  /** The saved conversation on screen (serverHistory only), or null. */
  serverConversationId: string | null;
  /** Show another saved conversation; null shows an empty one. False while a reply is arriving. */
  selectConversation: (id: string | null) => boolean;
  /** Start a new saved conversation. */
  newConversation: () => Promise<void>;
  /** A new saved conversation is being created; sends are refused meanwhile. */
  creating: boolean;
  /** Why saved history could not be read or this turn was not saved, in the server's words. */
  historyError: string | null;
  historyLoading: boolean;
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

function servedByOf(data: ChatReply): string | undefined {
  return savedServedBy(data.mode, data.provider, data.model);
}

/** A reply still pending after this many checks is left as pending (about the turn's 120 s cap at 3 s). */
const MAX_HISTORY_POLLS = 50;

const NO_TURNS: ChatTurn[] = [];

/**
 * The request behind each conversation's reply, keyed like the store thread.
 * Module scope, so it outlives the component that started it: Stop works on
 * a reply that began before the user navigated away and came back.
 */
const IN_FLIGHT = new Map<string, AbortController>();

export function useChatStream(opts: ChatStreamOptions): ChatStream {
  const {
    profile, conversationId, generationId, hubContext, onSettled, withNotices: wantNotices = true,
    serverHistory = false, historyPollMs = 3000,
  } = opts;
  if (profile !== 'user') {
    throw new Error(`The ${profile} assistant is not available yet.`);
  }
  const sessionId = conversationId ?? undefined;

  // The conversation lives in the store, not in this component (standard §S,
  // cause L2): leaving the page used to destroy it, and abort the reply that
  // was still streaming. Now the reply keeps arriving into the store while no
  // page shows it, and the page shows it on return or after a reload.
  const userId = useStore((s) => (s.user as { id?: string | number } | null)?.id);
  const threadKey = chatThreadKey(userId, profile, conversationId);
  const turns = useStore((s) => s.chatThreads[threadKey]?.turns ?? NO_TURNS);
  const sending = useStore((s) => s.chatThreads[threadKey]?.sending ?? false);
  const updateThread = useStore((s) => s.updateChatThread);
  const setTurns = useCallback((next: ChatTurn[] | ((prev: ChatTurn[]) => ChatTurn[])) => {
    updateThread(threadKey, (t) => ({ ...t, turns: typeof next === 'function' ? next(t.turns) : next }));
  }, [threadKey, updateThread]);
  const setSending = useCallback((value: boolean) => {
    updateThread(threadKey, (t) => ({ ...t, sending: value }));
  }, [threadKey, updateThread]);
  // The saved conversation this thread shows. The thread key stays the page's
  // label, so switching conversations replaces the turns rather than moving
  // the reply that is arriving to another key.
  const storedServerId = useStore((s) => s.chatThreads[threadKey]?.serverConversationId ?? null);
  const serverId = serverHistory ? storedServerId : null;
  const serverIdRef = useRef(serverId);
  serverIdRef.current = serverId;
  const setServerId = useCallback((id: string | null) => {
    // Update the synchronous ref and persisted thread together. Callers may
    // resume after awaiting network I/O; keeping ref writes in this small
    // synchronous helper avoids interleaving a stale conversation id.
    serverIdRef.current = id;
    updateThread(threadKey, (t) => ({ ...t, serverConversationId: id }));
  }, [threadKey, updateThread]);
  const [historyError, setHistoryError] = useState<string | null>(null);
  const [historyLoading, setHistoryLoading] = useState(false);
  /** Seconds the model has been silent, from the server's `waiting` frames; cleared at the first word. */
  const [waitingS, setWaitingS] = useState<number | undefined>(undefined);
  // Bumped to read the saved conversation again: a stream that drops after the
  // server accepted its turn leaves the reply to be read back, not re-sent.
  const [historyTick, setHistoryTick] = useState(0);
  const [creating, setCreating] = useState(false);
  const [, forceRender] = useState(0);
  const canCancel = sending && IN_FLIGHT.has(threadKey);
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  const [feedbackPending, setFeedbackPending] = useState<string | null>(null);
  const [notices, setNotices] = useState<ProactiveNotice[]>([]);

  const mountedRef = useRef(true);
  // Dictation can retain a callback from an older render. This lock is read
  // by every callback, so stale closures cannot overlap send and clear.
  const operationRef = useRef(false);
  const releaseOperation = useCallback(() => { operationRef.current = false; }, []);
  const onSettledRef = useRef(onSettled);
  onSettledRef.current = onSettled;

  useEffect(() => {
    mountedRef.current = true;
    // Unmounting does NOT abort an in-flight reply any more: it finishes into
    // the store. Only Stop, or a reload, ends it.
    return () => { mountedRef.current = false; };
  }, []);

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

  // Saved history: fetched when the page opens on a saved conversation or
  // switches to another. A reply still being answered (the user left, or
  // another device asked) is fetched again until it finishes; there is no
  // re-attach to the live stream (CHAT_CONTRACT.md). Not re-fetched after this
  // page's own send — the stream already delivered that reply.
  useEffect(() => {
    if (!serverHistory || !serverId) return undefined;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async (attempt: number) => {
      if (attempt === 0) setHistoryLoading(true);
      try {
        const res = await aiAssistantApi.conversation(serverId);
        if (cancelled) return;
        const detail = res.data as ServerConversationDetail;
        const messages = Array.isArray(detail?.messages) ? detail.messages : [];
        // A send that started meanwhile owns the turns; it will deliver its
        // reply. Look again once it settles, so a reply pending from another
        // device or an earlier visit does not stay "pending" until a reload.
        if (useStore.getState().chatThreads[threadKey]?.sending) {
          if (attempt + 1 < MAX_HISTORY_POLLS) timer = setTimeout(() => { void load(attempt + 1); }, historyPollMs);
          return;
        }
        setTurns((prev) => mergeServerTurns(prev, messages));
        setHistoryError(null);
        if (hasPendingReply(messages) && attempt + 1 < MAX_HISTORY_POLLS) {
          timer = setTimeout(() => { void load(attempt + 1); }, historyPollMs);
        }
      } catch (err) {
        if (cancelled) return;
        if (statusOf(err) === 404) {
          // Deleted, or not this user's: forget it rather than retrying.
          setServerId(null);
          setTurns([]);
          setHistoryError('That saved conversation was not found. It may have been deleted.');
        } else {
          setHistoryError(`Saved conversations could not be read. ${describeFailure(err)}`);
        }
      } finally {
        if (!cancelled && attempt === 0) setHistoryLoading(false);
      }
    };
    void load(0);
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [serverHistory, serverId, threadKey, historyPollMs, setTurns, setServerId, historyTick]);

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
  }, [feedbackPending, setTurns]);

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
    let replyMessageId: string | undefined;
    // The server accepted the turn: it finishes and saves it even if this
    // stream drops, so a drop is answered by reading it back.
    let accepted = false;
    const sendConversationId = serverHistory ? serverIdRef.current ?? undefined : undefined;

    const finishStream = (data: ChatReply, failed = false, timing?: TurnTiming) => {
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
          timingText: describeTiming(timing),
          ...(replyMessageId ? { serverMessageId: replyMessageId } : {}),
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
        IN_FLIGHT.set(threadKey, controller);
        forceRender((n) => n + 1);
        await aiAssistantApi.stream(
          content,
          sessionId,
          imagesPayload,
          generationId,
          (event) => {
            if (event.type === 'status') {
              // The model has not produced a word yet; the server says for how long.
              if (event.state === 'waiting' && typeof event.elapsed_s === 'number') setWaitingS(event.elapsed_s);
              if (serverHistory && event.conversation_id && event.conversation_id !== serverIdRef.current) {
                setServerId(event.conversation_id);
              }
              if (serverHistory) {
                // Tie the two turns to their saved messages, so a later reload
                // merges them instead of showing them twice.
                setTurns(prev => prev.map(t => (
                  t.id === userTurn.id && event.user_message_id ? { ...t, serverMessageId: event.user_message_id }
                    : t.id === assistantId && event.reply_message_id ? { ...t, serverMessageId: event.reply_message_id }
                      : t)));
                replyMessageId = event.reply_message_id ?? undefined;
                if (replyMessageId) accepted = true;
                if (event.persisted === false) {
                  setHistoryError(`This turn is answered but not saved: ${event.unsaved_reason || 'the conversation store could not be reached'}.`);
                }
              }
            } else if (event.type === 'delta' && event.text) {
              receivedStreamText = true;
              setWaitingS(undefined);
              setTurns(prev => {
                const index = prev.findIndex(t => t.id === assistantId);
                if (index < 0) {
                  return [...prev, {
                    id: assistantId, role: 'assistant', content: event.text || '',
                    ts: Date.now(), streaming: true,
                    ...(replyMessageId ? { serverMessageId: replyMessageId } : {}),
                  }];
                }
                const copy = [...prev];
                const current = copy[index];
                if (current) {
                  copy[index] = { ...current, content: current.content + event.text, streaming: true };
                }
                return copy;
              });
            } else if (event.type === 'card' && event.tool && typeof event.tool === 'object') {
              // The selector's card, before the model has answered (ai/generative_ui/chat_cards.py).
              // `done` replaces the list with the merged one.
              const early = event.tool as ChatToolOutcome;
              setTurns(prev => {
                const index = prev.findIndex(t => t.id === assistantId);
                if (index < 0) {
                  return [...prev, {
                    id: assistantId, role: 'assistant', content: '', ts: Date.now(), streaming: true, tools: [early],
                    ...(replyMessageId ? { serverMessageId: replyMessageId } : {}),
                  }];
                }
                const copy = [...prev];
                const current = copy[index];
                if (current) copy[index] = { ...current, tools: [...(current.tools ?? []), early] };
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
              }, false, event.timing);
              setWaitingS(undefined);
            } else if (event.type === 'error') {
              finishStream({
                response: receivedStreamText ? undefined : event.message,
                mode: 'partial',
                notice: event.message || 'The response stream ended early.',
              }, true, event.timing);
              setWaitingS(undefined);
            }
          },
          controller.signal,
          // Only pass the context (and a saved conversation) when there is one,
          // so a caller without them calls the stream exactly as before (the
          // presence pins that call).
          ...(hubContext === undefined && !sendConversationId ? [] : [hubContext]),
          ...(sendConversationId ? [sendConversationId] : []),
        );
      } else {
        // The non-streaming path gets its own controller, registered in the same
        // ref Stop reads — the request is a 90 s+ turn on a CPU model, so "no way
        // to stop it" was a real cost. Hub context fifth, signal sixth, matching
        // `aiAssistantApi.send`.
        const controller = new AbortController();
        IN_FLIGHT.set(threadKey, controller);
        forceRender((n) => n + 1);
        // A saved conversation is appended only when there is one, so other
        // callers send exactly as before.
        const withConversation = sendConversationId ? [sendConversationId] as const : [] as const;
        const res = generationId
          ? await aiAssistantApi.send(content, sessionId, imagesPayload, generationId, hubContext, controller.signal, ...withConversation)
          : await aiAssistantApi.send(content, sessionId, imagesPayload, undefined, hubContext, controller.signal, ...withConversation);
        const data = (res.data ?? {}) as ChatReply & { conversation_id?: string; reply_message_id?: string };
        if (serverHistory && data.conversation_id && data.conversation_id !== serverIdRef.current) {
          setServerId(data.conversation_id);
        }
        setTurns(prev => [...prev, {
          ...(serverHistory && data.reply_message_id ? { serverMessageId: data.reply_message_id } : {}),
          id: assistantId, role: 'assistant', content: data.response ?? 'No response.', ts: Date.now(),
          servedBy: servedByOf(data), offline: data.mode === 'offline', notice: data.notice ?? undefined,
          tools: Array.isArray(data.tools) ? data.tools : undefined,
          experienceEventId: data.experience_event_id ?? undefined,
          streaming: false,
        }]);
      }
    } catch (err) {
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
      if (accepted) {
        setTurns(prev => prev.map(t => (t.id === assistantId
          ? { ...t, streaming: false, notice: 'The connection dropped after the server accepted this turn. Reading the saved reply…' }
          : t)));
        setHistoryTick(n => n + 1);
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
      IN_FLIGHT.delete(threadKey);
      releaseOperation();
      setSending(false);
      if (mountedRef.current) onSettledRef.current?.();
    }
  }, [sessionId, generationId, hubContext, releaseOperation, threadKey, setTurns, setSending, serverHistory, setServerId]);

  const send = useCallback((text: string, images: ChatAttachment[] = []) => {
    const content = text.trim() || (images.length ? DEFAULT_IMAGE_QUESTION : '');
    // A reply still arriving for this conversation — possibly started before
    // the user left and came back — holds the lock too.
    if (!content || operationRef.current || IN_FLIGHT.has(threadKey)) return false;
    operationRef.current = true;
    void run(content, images);
    return true;
  }, [run, threadKey]);

  const clear = useCallback(async () => {
    if (operationRef.current) return;
    operationRef.current = true;
    setClearing(true);
    setClearError(null);
    try {
      if (serverHistory) {
        // DELETE /chat/history clears only an in-memory agent; the saved
        // messages would come back on reload. Delete the saved conversation
        // and continue in a new one.
        const current = serverIdRef.current;
        if (current) {
          try {
            await aiAssistantApi.deleteConversation(current);
          } catch (err) {
            if (statusOf(err) !== 404) throw err;
          }
          // Gone on the server: forget it now, so a failed replacement below
          // cannot leave the next send aimed at a deleted conversation.
          setServerId(null);
          setTurns([]);
        }
        let created;
        try {
          created = await aiAssistantApi.createConversation('');
        } catch (err) {
          // The next send starts a conversation on the server by itself.
          if (mountedRef.current) {
            setClearError(`The conversation was deleted, but a new conversation could not be started. ${describeFailure(err)}`);
          }
          return;
        }
        const nextId = (created?.data as { conversation_id?: string } | undefined)?.conversation_id ?? null;
        setServerId(nextId);
        setHistoryError(null);
      } else {
        await aiAssistantApi.clearHistory(sessionId);
      }
      setTurns([]);
    } catch (err) {
      if (mountedRef.current) setClearError(`Conversation could not be cleared. ${describeFailure(err)}`);
    } finally {
      releaseOperation();
      if (mountedRef.current) { setClearing(false); onSettledRef.current?.(); }
    }
  }, [sessionId, releaseOperation, setTurns, serverHistory, setServerId]);

  const applySelection = useCallback((id: string | null) => {
    if (id === serverIdRef.current) return;
    setServerId(id);
    setTurns([]);
    setHistoryError(null);
  }, [setTurns, setServerId]);

  const selectConversation = useCallback((id: string | null) => {
    if (!serverHistory || operationRef.current || IN_FLIGHT.has(threadKey)) return false;
    applySelection(id);
    return true;
  }, [serverHistory, threadKey, applySelection]);

  // Holds the same lock as send and clear while the conversation is created,
  // so a prompt typed meanwhile is refused (it stays in the composer) instead
  // of going to the old conversation, and the new one is always selected.
  const newConversation = useCallback(async () => {
    if (!serverHistory || operationRef.current || IN_FLIGHT.has(threadKey)) return;
    operationRef.current = true;
    setCreating(true);
    try {
      const created = await aiAssistantApi.createConversation('');
      const id = (created?.data as { conversation_id?: string } | undefined)?.conversation_id ?? null;
      applySelection(id);
    } catch (err) {
      if (mountedRef.current) setHistoryError(`A new conversation could not be started. ${describeFailure(err)}`);
    } finally {
      releaseOperation();
      if (mountedRef.current) setCreating(false);
    }
  }, [serverHistory, threadKey, applySelection, releaseOperation]);

  const stop = useCallback(() => { IN_FLIGHT.get(threadKey)?.abort(); }, [threadKey]);

  return {
    turns, send, stop, clear, feedback, sending, canCancel, clearing, clearError, waitingS,
    feedbackPending, notices, dismissNotice,
    serverConversationId: serverId, selectConversation, newConversation, historyError, historyLoading, creating,
  };
}

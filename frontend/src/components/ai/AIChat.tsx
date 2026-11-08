/**
 * AIChat — reusable conversational UI wired to the HOPEFX AI assistant.
 *
 * Backend: POST /api/chat (api/chat.py). Which model answers is the gateway's
 * chain — the one a superadmin edits on AI Core — so a hosted vendor or a
 * local Ollama model can answer, with fall-through when one fails. When none
 * can, the platform's own reference answers and says so. Every turn carries
 * the platform reference, so the model can answer questions about the app.
 *
 * Images: attach (button), paste or drop up to four. They are validated and
 * downscaled in the browser (lib/imageAttach.ts) and sent with the message to
 * the vision chain. If no model that can see is configured the reply says the
 * image was not read — it is never silently dropped.
 *
 * Every reply names the model that wrote it, and a refusal shows the server's
 * reason (a quota, a role) rather than a blanket "check your connection".
 *
 * Shared by the full-page assistant (pages/AIAssistant.tsx) and the floating
 * support widget (components/ai/AISupportWidget.tsx); `sessionId` keeps their
 * histories isolated.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';

import { summonPresence, dismissPresence } from '../../hub/presenceSummons';
import type { HubChatContext } from '../../hub/chatContext';
import { aiAssistantApi } from '../../hooks/useApi';
import { useVoice } from '../../hooks/useVoice';
import {
  ACCEPTED_IMAGE_TYPES, MAX_ATTACHMENTS, AttachmentError, imageFilesFrom, readImageForUpload,
  type ChatAttachment,
} from '../../lib/imageAttach';
import { Bot, Mic, Paperclip, Square, ThumbsDown, ThumbsUp, User, Volume2, VolumeX, X } from 'lucide-react';
import ChatToolResults, { type ChatToolOutcome } from './ChatToolResults';
import { AI_NOTICE_EVENT, NOTICE_SOURCES, type ProactiveNotice } from './proactiveNotices';

interface ChatTurn {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  ts: number;
  /** Thumbnails of what was attached to this user turn. */
  images?: { name: string; preview: string }[];
  /** Who wrote an assistant turn: "provider · model", or "offline". */
  servedBy?: string;
  /** Something the user should know about this answer. */
  notice?: string;
  /** The turn was answered from the platform reference: its content
   *  already carries the offline caveat, so a separate notice would repeat it. */
  offline?: boolean;
  /** True when this turn reports a failure rather than an answer. */
  failed?: boolean;
  /** Read-only lookups the assistant made for this answer, rendered under it. */
  tools?: ChatToolOutcome[];
  /** True while token chunks are still arriving. */
  streaming?: boolean;
  experienceEventId?: string;
  feedback?: 'helpful' | 'needs_correction';
  feedbackError?: string;
}

interface ChatReply {
  response?: string;
  provider?: string | null;
  model?: string | null;
  mode?: string;
  notice?: string | null;
  images_seen?: boolean | null;
  tools?: ChatToolOutcome[];
  experience_event_id?: string | null;
}

/** The server's reason for a refusal, or a sentence that matches what happened. */
function describeFailure(err: unknown): string {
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

const DEFAULT_IMAGE_QUESTION = 'What does this image show?';

interface AIChatProps {
  sessionId: string;
  /** Display-only Hub state for this turn; never an auth or action channel. */
  hubContext?: HubChatContext;
  /** Server resolves the original answer through the authenticated owner's jobs. */
  generationId?: string;
  /** First assistant message shown before any user input. */
  intro?: string;
  placeholder?: string;
  /** Quick-start prompts shown when the conversation is empty. */
  suggestions?: string[];
  /** Compact mode for the floating widget (smaller fonts/padding). */
  compact?: boolean;
}

/** Render a small subset of markdown (**bold**, `code`, and line breaks)
 *  without pulling in a markdown dependency. */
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
      else parts.push(<code key={`c${i}-${k}`} style={{ background: 'rgba(148,163,184,0.18)', borderRadius: 4, padding: '0 4px', fontSize: '0.92em' }}>{tok.slice(1, -1)}</code>);
      last = m.index + tok.length;
      k++;
    }
    if (last < line.length) parts.push(line.slice(last));
    return (
      <React.Fragment key={i}>
        {parts.length ? parts : line}
        {i < text.split('\n').length - 1 && <br />}
      </React.Fragment>
    );
  });
}

const AIChat: React.FC<AIChatProps> = ({ sessionId, hubContext, generationId, intro, placeholder, suggestions, compact }) => {
  const [turns, setTurns]     = useState<ChatTurn[]>([]);
  const [input, setInput]     = useState('');
  const [sending, setSending] = useState(false);
  const [canCancel, setCanCancel] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [clearError, setClearError] = useState<string | null>(null);
  const [speakReplies, setSpeakReplies] = useState(false);
  const [feedbackPending, setFeedbackPending] = useState<string | null>(null);
  const [attachments, setAttachments] = useState<ChatAttachment[]>([]);
  const [attachError, setAttachError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const inputRef  = useRef<HTMLTextAreaElement | null>(null);
  const fileRef   = useRef<HTMLInputElement | null>(null);
  const mountedRef = useRef(true);
  const streamAbortRef = useRef<AbortController | null>(null);
  // Dictation can retain a callback from an older render. This lock is read
  // by every callback, so stale closures cannot overlap send and clear.
  const operationRef = useRef(false);
  const releaseOperation = useCallback(() => { operationRef.current = false; }, []);
  const spokenRef  = useRef<string | null>(null);

  // Browser-native voice (talk + listen). No key, no money path; safe no-op
  // when the browser lacks the Web Speech API. Available to all users.
  const voice = useVoice();

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      streamAbortRef.current?.abort();
      streamAbortRef.current = null;
    };
  }, []);

  // What the assistant raised on its own since this user last looked (risk
  // thresholds). Fetched on open and again whenever one arrives live; a failed
  // fetch is quiet — the chat must work without it.
  const [notices, setNotices] = useState<ProactiveNotice[]>([]);
  const loadNotices = useCallback(async () => {
    try {
      const res = await aiAssistantApi.notices();
      const list = (res?.data as { notices?: ProactiveNotice[] } | undefined)?.notices;
      if (mountedRef.current && Array.isArray(list)) setNotices(list);
    } catch { /* notices are an addition; the chat stands without them */ }
  }, []);
  useEffect(() => {
    void loadNotices();
    const onLive = () => { void loadNotices(); };
    window.addEventListener(AI_NOTICE_EVENT, onLive);
    return () => window.removeEventListener(AI_NOTICE_EVENT, onLive);
  }, [loadNotices]);
  const dismissNotice = useCallback(async (id: string) => {
    setNotices(prev => prev.filter(n => n.id !== id));
    try { await aiAssistantApi.noticesSeen([id]); } catch { /* shown again next visit — acceptable */ }
  }, []);

  const submitFeedback = useCallback(async (
    turnId: string,
    eventId: string,
    label: 'helpful' | 'needs_correction',
  ) => {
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

  // Call the presence while the assistant is open, and let it go on the way
  // out. Before this, the head was mounted on every page for every signed-in
  // person and nothing could dismiss it; now it is down unless something asks.
  //
  // This is the explicit caller. The other is `useVoice`, which publishes to
  // speechBus and raises the presence whenever the platform actually talks --
  // so opening this panel and being spoken to are both "called", and neither
  // depends on the other being wired.
  useEffect(() => {
    summonPresence('the assistant is open');
    return () => { dismissPresence(); };
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [turns, sending]);

  // Mirror the live dictation transcript into the input box while listening,
  // so the user sees what was heard before it is sent.
  useEffect(() => {
    if (voice.listening && voice.transcript) setInput(voice.transcript);
  }, [voice.listening, voice.transcript]);

  // Read the latest assistant reply aloud when "speak replies" is enabled.
  useEffect(() => {
    if (!speakReplies) return;
    const last = turns[turns.length - 1];
    if (last && last.role === 'assistant' && !last.streaming && last.id !== spokenRef.current) {
      spokenRef.current = last.id;
      voice.speak(last.content);
    }
  }, [turns, speakReplies, voice]);

  // Stop any in-progress read-out the moment the toggle is switched off.
  useEffect(() => {
    if (!speakReplies) voice.cancelSpeak();
  }, [speakReplies, voice]);

  /** Validate and add files, up to MAX_ATTACHMENTS; refuse the rest with a reason. */
  const addFiles = useCallback(async (files: File[]) => {
    if (!files.length) return;
    setAttachError(null);
    const room = MAX_ATTACHMENTS - attachments.length;
    if (room <= 0) { setAttachError(`At most ${MAX_ATTACHMENTS} images per message.`); return; }
    const accepted: ChatAttachment[] = [];
    for (const file of files.slice(0, room)) {
      try {
        accepted.push(await readImageForUpload(file));
      } catch (err) {
        setAttachError(err instanceof AttachmentError ? err.message : 'That image could not be attached.');
      }
    }
    if (files.length > room) setAttachError(`At most ${MAX_ATTACHMENTS} images per message — the rest were not added.`);
    if (accepted.length && mountedRef.current) setAttachments(prev => [...prev, ...accepted].slice(0, MAX_ATTACHMENTS));
  }, [attachments.length]);

  const removeAttachment = useCallback((id: string) => {
    setAttachments(prev => prev.filter(a => a.id !== id));
    setAttachError(null);
  }, []);

  const send = useCallback(async (text: string) => {
    const pending = attachments;
    const content = text.trim() || (pending.length ? DEFAULT_IMAGE_QUESTION : '');
    if (!content || operationRef.current) return;
    operationRef.current = true;
    setInput('');
    setAttachments([]);
    setAttachError(null);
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
      const servedBy = data.mode === 'offline'
        ? 'offline — platform reference'
        : data.provider ? data.provider + (data.model ? ' · ' + data.model : '') : undefined;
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
                  copy[index] = {
                    ...current,
                    content: current.content + event.text,
                    streaming: true,
                  };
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
          hubContext,
        );
      } else {
        // The non-streaming path gets its own controller, registered in the same
        // ref the stop button reads — the request is a 90 s+ turn on a CPU model,
        // so "no way to stop it" was a real cost. Keep the hub context fifth and
        // the signal sixth, matching `aiAssistantApi.send`.
        const controller = new AbortController();
        streamAbortRef.current = controller;
        setCanCancel(true);
        const res = generationId
          ? await aiAssistantApi.send(content, sessionId, imagesPayload, generationId, hubContext, controller.signal)
          : await aiAssistantApi.send(content, sessionId, imagesPayload, undefined, hubContext, controller.signal);
        const data = (res.data ?? {}) as ChatReply;
        const reply = data.response ?? 'No response.';
        const servedBy = data.mode === 'offline'
          ? 'offline — platform reference'
          : data.provider ? data.provider + (data.model ? ' · ' + data.model : '') : undefined;
        if (!mountedRef.current) return;
        setTurns(prev => [...prev, {
          id: assistantId, role: 'assistant', content: reply, ts: Date.now(),
          servedBy, offline: data.mode === 'offline', notice: data.notice ?? undefined,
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
          if (stopped) {
            copy[index] = {
              ...stopped,
              streaming: false,
              notice: 'Generation stopped by you.',
            };
          }
          return copy;
        });
        return;
      }
      const failure = describeFailure(err);
      setTurns(prev => {
        const index = prev.findIndex(t => t.id === assistantId);
        if (index < 0) {
          return [...prev, {
            id: assistantId, role: 'assistant', content: failure, ts: Date.now(), failed: true, streaming: false,
          }];
        }
        const copy = [...prev];
        const failedTurn = copy[index];
        if (failedTurn) {
          copy[index] = {
            ...failedTurn,
            failed: true,
            streaming: false,
            notice: failure,
          };
        }
        return copy;
      });
    } finally {
      streamAbortRef.current = null;
      if (mountedRef.current) setCanCancel(false);
      releaseOperation();
      if (mountedRef.current) { setSending(false); inputRef.current?.focus(); }
    }
  }, [attachments, sessionId, generationId, hubContext, releaseOperation]);

  const onPaste = useCallback((e: React.ClipboardEvent) => {
    const files = imageFilesFrom(e.clipboardData).filter(f => (f.type || '').startsWith('image/'));
    if (files.length) { e.preventDefault(); void addFiles(files); }
  }, [addFiles]);

  const onDrop = useCallback((e: React.DragEvent) => {
    const files = imageFilesFrom(e.dataTransfer);
    if (files.length) { e.preventDefault(); void addFiles(files); }
  }, [addFiles]);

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
      if (mountedRef.current) { setClearing(false); inputRef.current?.focus(); }
    }
  }, [sessionId, releaseOperation]);

  const stopGeneration = useCallback(() => {
    streamAbortRef.current?.abort();
  }, []);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); void send(input); }
  };
  // `Clear conversation` also drops anything attached but not yet sent.

  // Toggle hands-free dictation: start listening, and when the user stops
  // speaking auto-send the final transcript.
  const toggleMic = useCallback(() => {
    if (voice.listening) { voice.stopListening(); return; }
    voice.startListening((finalText) => {
      const t = finalText.trim();
      if (!t) return;
      // Cloud transcripts can be misheard and audio leaves the device, so put
      // the text in the composer for explicit review before submission.
      if (voice.sttMode === 'cloud') {
        setInput((current) => current.trim() ? `${current.trimEnd()}\n${t}` : t);
        return;
      }
      void send(t);
    });
  }, [voice, send]);

  const fs = compact ? 13 : 14;
  const pad = compact ? '8px 12px' : '10px 14px';
  const empty = turns.length === 0;
  const canSend = (input.trim().length > 0 || attachments.length > 0) && !sending && !clearing;

  return (
    <div
      style={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}
      onDragOver={(e) => { if (e.dataTransfer?.types?.includes('Files')) e.preventDefault(); }}
      onDrop={onDrop}
    >
      {/* Messages */}
      <div style={{ flex: 1, overflowY: 'auto', padding: compact ? '12px 14px' : '16px 20px', display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
        {empty && (
          <div style={{ color: 'var(--text-dim)', fontSize: fs, lineHeight: 1.6 }}>
            <div style={{ marginBottom: suggestions?.length ? 14 : 0 }}>{renderText(intro ?? 'Hi — how can I help?')}</div>
            {suggestions?.map(s => (
              <button
                key={s}
                onClick={() => void send(s)}
                style={{
                  display: 'block', width: '100%', textAlign: 'left', marginBottom: 'var(--space-8)',
                  background: 'rgb(var(--info-rgb) / 0.10)', border: '1px solid rgb(var(--info-rgb) / 0.30)',
                  borderRadius: 8, color: 'var(--focus)', fontSize: fs - 1, cursor: 'pointer', padding: '8px 12px',
                }}
              >
                {s}
              </button>
            ))}
          </div>
        )}
        {notices.map(n => (
          <div key={`notice-${n.id}`} style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-end' }}>
            <div style={{ width: 28, height: 28, borderRadius: '50%', flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)', background: 'var(--surface)' }}>
              <Bot size="1em" aria-hidden />
            </div>
            <div
              role="status"
              aria-label={n.title}
              style={{
                maxWidth: '78%', background: 'var(--surface)',
                border: `1px solid ${n.level === 'halt' ? 'var(--loss)' : 'var(--warn)'}`,
                borderRadius: '12px 12px 12px 2px', padding: pad, fontSize: fs, color: 'var(--text)', lineHeight: 1.55,
              }}
            >
              <strong style={{ display: 'block', marginBottom: 'var(--sp-1)' }}>{n.title}</strong>
              {renderText(n.text)}
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 'var(--sp-2)', marginTop: 'var(--sp-2)', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
                <span>The assistant raised this without being asked · {NOTICE_SOURCES[n.source] ?? n.source} · {n.at.slice(0, 16).replace('T', ' ')} UTC</span>
                <button
                  type="button"
                  onClick={() => { void dismissNotice(n.id); }}
                  aria-label={`Dismiss notice: ${n.title}`}
                  style={{ background: 'none', border: 'none', color: 'var(--text-faint)', cursor: 'pointer', fontSize: 'var(--fs-micro)', padding: 0 }}
                >
                  Dismiss
                </button>
              </div>
            </div>
          </div>
        ))}
        {turns.map(t => {
          const own = t.role === 'user';
          return (
            <div key={t.id} style={{ display: 'flex', flexDirection: own ? 'row-reverse' : 'row', gap: 'var(--space-8)', alignItems: 'flex-end' }}>
              <div style={{ width: 28, height: 28, borderRadius: '50%', flexShrink: 0, display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)', background: own ? 'var(--accent-soft)' : '#16233a' }}>
                {own ? <User size="1em" aria-hidden /> : <Bot size="1em" aria-hidden />}
              </div>
              <div style={{
                maxWidth: '78%',
                background: own ? 'var(--accent-soft)' : '#16233a',
                border: `1px solid ${own ? '#1e4a7f' : t.failed ? 'var(--warn)' : '#243b5a'}`,
                borderRadius: own ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
                padding: pad, fontSize: fs, color: 'var(--text)', lineHeight: 1.55, whiteSpace: 'pre-wrap', wordBreak: 'break-word',
              }}>
                {t.images && t.images.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--sp-2)', marginBottom: 'var(--sp-2)' }}>
                    {t.images.map((img, i) => (
                      <img
                        key={`${t.id}-img-${i}`}
                        src={img.preview}
                        alt={`Attached: ${img.name}`}
                        style={{ maxWidth: 160, maxHeight: 120, borderRadius: 'var(--r-sm)', border: '1px solid var(--border)', objectFit: 'cover' }}
                      />
                    ))}
                  </div>
                )}
                {renderText(t.content)}
                {!own && <ChatToolResults tools={t.tools} />}
                {/* An offline turn's content already ends with the offline
                    caveat and its servedBy line names the source; rendering
                    the notice too printed the same guidance twice (the
                    2026-11-06 screenshot's wall of duplicated text). */}
                {t.notice && !t.offline && (
                  <div role="status" style={{ marginTop: 'var(--sp-2)', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
                    {t.notice}
                  </div>
                )}
                {!own && t.servedBy && (
                  <div style={{ marginTop: 'var(--sp-1)', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
                    Answered by {t.servedBy}
                  </div>
                )}
                {!own && t.experienceEventId && !t.failed && (
                  <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', marginTop: 'var(--sp-2)', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
                    {t.feedback ? (
                      <span role="status">Feedback recorded: {t.feedback === 'helpful' ? 'helpful' : 'needs correction'}</span>
                    ) : (
                      <>
                        <span>Was this answer useful?</span>
                        <button
                          type="button"
                          disabled={feedbackPending !== null}
                          onClick={() => void submitFeedback(t.id, t.experienceEventId!, 'helpful')}
                          aria-label="This answer was helpful"
                          title="Helpful"
                          style={{ background: 'none', border: 'none', color: 'var(--text-faint)', cursor: 'pointer', padding: 'var(--space-2)' }}
                        ><ThumbsUp size="1em" aria-hidden /></button>
                        <button
                          type="button"
                          disabled={feedbackPending !== null}
                          onClick={() => void submitFeedback(t.id, t.experienceEventId!, 'needs_correction')}
                          aria-label="This answer needs correction"
                          title="Needs correction"
                          style={{ background: 'none', border: 'none', color: 'var(--text-faint)', cursor: 'pointer', padding: 'var(--space-2)' }}
                        ><ThumbsDown size="1em" aria-hidden /></button>
                      </>
                    )}
                    {t.feedbackError && <span role="alert" style={{ color: 'var(--warn)' }}>{t.feedbackError}</span>}
                  </div>
                )}
              </div>
            </div>
          );
        })}
        {sending && (
          <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'center', color: 'var(--text-muted)', fontSize: fs }}>
            <div style={{ width: 28, height: 28, borderRadius: '50%', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)', background: 'color-mix(in srgb, var(--info) 11%, var(--bg))' }}><Bot size="1em" aria-hidden /></div>
            <span>Thinking…</span>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div style={{ borderTop: '1px solid var(--border)', padding: compact ? '10px 12px' : '12px 20px' }}>
        {attachments.length > 0 && (
          <div aria-label="Attached images" style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--sp-2)', marginBottom: 'var(--sp-2)' }}>
            {attachments.map(a => (
              <div key={a.id} style={{ position: 'relative' }}>
                <img
                  src={a.preview}
                  alt={a.name}
                  style={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 'var(--r-sm)', border: '1px solid var(--border-strong)' }}
                />
                <button
                  type="button"
                  onClick={() => removeAttachment(a.id)}
                  aria-label={`Remove ${a.name}`}
                  title={`Remove ${a.name}`}
                  style={{
                    position: 'absolute', top: -6, right: -6, width: 20, height: 20, borderRadius: 'var(--r-pill)',
                    border: '1px solid var(--border-strong)', background: 'var(--surface)', color: 'var(--text-dim)',
                    display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer', padding: 0,
                    fontSize: 'var(--fs-label)',
                  }}
                >
                  <X size="1em" aria-hidden />
                </button>
              </div>
            ))}
          </div>
        )}
        {attachError && (
          <div role="alert" style={{ marginBottom: 'var(--sp-2)', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
            {attachError}
          </div>
        )}
        {clearError && (
          <div role="alert" style={{ marginBottom: 'var(--sp-2)', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
            {clearError}
          </div>
        )}
        <div style={{ display: 'flex', gap: 'var(--space-8)', alignItems: 'flex-end' }}>
          <input
            ref={fileRef}
            type="file"
            accept={ACCEPTED_IMAGE_TYPES.join(',')}
            multiple
            hidden
            aria-hidden="true"
            tabIndex={-1}
            onChange={(e) => {
              const files = Array.from(e.target.files ?? []);
              e.target.value = '';
              void addFiles(files);
            }}
          />
          <button
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={sending || attachments.length >= MAX_ATTACHMENTS}
            title="Attach image"
            aria-label="Attach image"
            style={{
              background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10,
              color: 'var(--text-dim)', cursor: sending ? 'not-allowed' : 'pointer',
              fontSize: fs + 2, padding: compact ? '8px 11px' : '10px 13px',
            }}
          >
            <Paperclip size="1em" aria-hidden />
          </button>
          <textarea
            ref={inputRef}
            aria-label="Message"
            value={input}
            rows={1}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            onPaste={onPaste}
            placeholder={placeholder ?? 'Ask the AI assistant…'}
            style={{
              flex: 1, resize: 'none', maxHeight: 120, background: 'var(--raised)', border: '1px solid var(--border-strong)',
              borderRadius: 10, color: 'var(--text-strong)', fontSize: fs, outline: 'none', padding: pad, fontFamily: 'inherit',
            }}
          />
          {voice.sttSupported && (
            <button
              type="button"
              onClick={toggleMic}
              disabled={voice.transcribing}
              title={voice.listening
                ? (voice.sttMode === 'cloud' ? 'Stop recording' : 'Stop listening')
                : (voice.sttMode === 'cloud' ? 'Record a message for cloud transcription' : 'Speak your message')}
              aria-label={voice.listening
                ? (voice.sttMode === 'cloud' ? 'Stop recording' : 'Stop listening')
                : (voice.sttMode === 'cloud' ? 'Record a message for cloud transcription' : 'Speak your message')}
              aria-describedby={voice.sttMode === 'cloud' ? 'voice-cloud-disclosure' : undefined}
              aria-pressed={voice.listening}
              style={{
                background: voice.listening ? 'var(--loss)' : 'var(--raised)',
                border: `1px solid ${voice.listening ? 'var(--loss)' : 'var(--border-strong)'}`, borderRadius: 10,
                color: voice.listening ? '#fff' : 'var(--text-dim)', cursor: voice.transcribing ? 'wait' : 'pointer',
                fontSize: fs + 2, padding: compact ? '8px 11px' : '10px 13px',
              }}
            >
              {voice.listening ? <Square size="1em" aria-hidden /> : <Mic size="1em" aria-hidden />}
            </button>
          )}
          {voice.ttsSupported && (
            <button
              type="button"
              onClick={() => setSpeakReplies(v => !v)}
              title={speakReplies ? 'Mute spoken replies' : 'Read replies aloud'}
              aria-label={speakReplies ? 'Mute spoken replies' : 'Read replies aloud'}
              aria-pressed={speakReplies}
              style={{
                background: speakReplies ? 'var(--accent-soft)' : 'var(--raised)',
                border: `1px solid ${speakReplies ? 'var(--accent)' : 'var(--border-strong)'}`, borderRadius: 10,
                color: speakReplies ? 'var(--link)' : 'var(--text-dim)', cursor: 'pointer',
                fontSize: fs + 2, padding: compact ? '8px 11px' : '10px 13px',
              }}
            >
              {speakReplies ? <Volume2 size="1em" aria-hidden /> : <VolumeX size="1em" aria-hidden />}
            </button>
          )}
          {sending ? (
            <button
              type="button"
              onClick={stopGeneration}
              disabled={!canCancel}
              aria-label="Stop generating"
              title="Stop generating"
              style={{
                background: 'var(--raised)', border: '1px solid var(--border-strong)', borderRadius: 10,
                color: 'var(--text-dim)', cursor: canCancel ? 'pointer' : 'not-allowed',
                fontSize: fs, fontWeight: 700, padding: compact ? '8px 14px' : '10px 18px',
              }}
            >
              <Square size="1em" aria-hidden />
            </button>
          ) : (
            <button
              onClick={() => void send(input)}
              disabled={!canSend}
              aria-label="Send"
              style={{
                background: canSend ? 'var(--link)' : 'var(--raised)', border: 'none', borderRadius: 10,
                color: canSend ? '#fff' : 'var(--text-faint)', cursor: canSend ? 'pointer' : 'not-allowed',
                fontSize: fs, fontWeight: 700, padding: compact ? '8px 14px' : '10px 18px',
              }}
            >
              Send
            </button>
          )}
        </div>
        {voice.sttMode === 'cloud' && (
          <div
            id="voice-cloud-disclosure"
            style={{ marginTop: 'var(--space-6)', fontSize: 'var(--fs-label)', color: 'var(--text-faint)' }}
          >
            Audio is sent to the configured speech-to-text provider after recording. Review the transcript before sending.
          </div>
        )}
        {voice.transcribing && (
          <div role="status" aria-live="polite" style={{ marginTop: 'var(--space-6)', fontSize: 'var(--fs-label)', color: 'var(--text-dim)' }}>
            Transcribing voice message…
          </div>
        )}
        {voice.error && (
          <div role="alert" style={{ marginTop: 'var(--space-6)', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
            {voice.error}
          </div>
        )}
        {!empty && (
          <button disabled={sending || clearing} onClick={() => void clear()} style={{ marginTop: 'var(--space-6)', background: 'none', border: 'none', color: 'var(--text-faint)', fontSize: 'var(--fs-label)', cursor: sending || clearing ? 'wait' : 'pointer', padding: 0 }}>
            {clearing ? 'Clearing conversation…' : 'Clear conversation'}
          </button>
        )}
      </div>
    </div>
  );
};

export default AIChat;

/**
 * ChatMessageList — the scrolling conversation: intro and suggestions, the
 * assistant's own notices, every turn with its images, lookups, notice,
 * attribution and feedback, and the "Thinking…" line. Moved from AIChat.tsx;
 * bubble colours are the --chat-* tokens (owner decision 2026-11-23: the
 * user's own bubble is neutral).
 */
import React, { useCallback, useEffect, useRef } from 'react';
import { Bot, ThumbsDown, ThumbsUp, User } from 'lucide-react';

import ChatToolResults from '../../ai/ChatToolResults';
import { NOTICE_SOURCES, type ProactiveNotice } from '../../ai/proactiveNotices';
import { renderText } from './renderText';
import type { ChatCard, ChatTurn, FeedbackLabel } from './types';
import { waitingText } from '../../../lib/chatLatency';

export interface ChatMessageListProps {
  turns: ChatTurn[];
  onFeedback: (turnId: string, eventId: string, label: FeedbackLabel) => void;
  /** Later tasks render lookup, job and control cards through this. */
  renderCard?: (card: ChatCard) => React.ReactNode;
  feedbackPending?: string | null;
  notices?: ProactiveNotice[];
  onDismissNotice?: (id: string) => void;
  sending?: boolean;
  /** Seconds the model has been silent, when the server reports it (`waiting` frames). */
  waitingS?: number;
  intro?: string;
  suggestions?: string[];
  onSuggestion?: (text: string) => void;
  compact?: boolean;
  /** The saved conversation shown; with it, a finished reply's cards can be pinned. */
  pinConversationId?: string | null;
}

const avatar: React.CSSProperties = {
  width: 28, height: 28, borderRadius: '50%', flexShrink: 0, display: 'flex',
  alignItems: 'center', justifyContent: 'center', fontSize: 'var(--fs-body)',
};

const ChatMessageList: React.FC<ChatMessageListProps> = ({
  turns, onFeedback, feedbackPending = null, notices = [], onDismissNotice,
  sending = false, waitingS, intro, suggestions, onSuggestion, compact, pinConversationId,
}) => {
  const bottomRef = useRef<HTMLDivElement | null>(null);
  // The thumbs disappear once feedback is recorded; keyboard focus would fall
  // to the page, so it moves to the line that replaced them (plan 1.3, row 2).
  const focusOnArrival = useCallback((el: HTMLElement | null) => { el?.focus(); }, []);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [turns, sending]);

  const fs = compact ? 13 : 14;
  const pad = compact ? '8px 12px' : '10px 14px';
  const empty = turns.length === 0;

  return (
    <div style={{ flex: 1, overflowY: 'auto', padding: compact ? '12px 14px' : '16px 20px', display: 'flex', flexDirection: 'column', gap: 'var(--space-12)' }}>
      {empty && (
        <div style={{ color: 'var(--text-dim)', fontSize: fs, lineHeight: 1.6 }}>
          <div style={{ marginBottom: suggestions?.length ? 14 : 0 }}>{renderText(intro ?? 'Hi — how can I help?')}</div>
          {suggestions?.map(s => (
            <button
              key={s}
              onClick={() => onSuggestion?.(s)}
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
          <div style={{ ...avatar, background: 'var(--surface)' }}>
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
                onClick={() => onDismissNotice?.(n.id)}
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
            <div style={{ ...avatar, background: own ? 'var(--chat-bubble-user)' : 'var(--chat-bubble-ai)', color: own ? 'var(--chat-bubble-user-ink)' : 'var(--text)' }}>
              {own ? <User size="1em" aria-hidden /> : <Bot size="1em" aria-hidden />}
            </div>
            <div style={{
              maxWidth: '78%',
              background: own ? 'var(--chat-bubble-user)' : 'var(--chat-bubble-ai)',
              border: `1px solid ${t.failed ? 'var(--warn)' : 'var(--chat-bubble-ai-edge)'}`,
              borderRadius: own ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
              padding: pad, fontSize: fs, color: own ? 'var(--chat-bubble-user-ink)' : 'var(--text)', lineHeight: 1.55, whiteSpace: 'pre-wrap', wordBreak: 'break-word',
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
              {!own && (
                <ChatToolResults
                  tools={t.tools}
                  pin={pinConversationId && t.serverMessageId && !t.streaming
                    ? { conversationId: pinConversationId, messageId: t.serverMessageId } : undefined}
                />
              )}
              {/* An offline turn's content already ends with the offline
                  caveat and its servedBy line names the source; rendering
                  the notice too printed the same guidance twice. */}
              {t.notice && !t.offline && (
                <div role="status" style={{ marginTop: 'var(--sp-2)', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
                  {t.notice}
                </div>
              )}
              {!own && t.servedBy && (
                <div style={{ marginTop: 'var(--sp-1)', fontSize: 'var(--fs-micro)', color: 'var(--text-faint)' }}>
                  Answered by {t.servedBy}{t.timingText ? ` · ${t.timingText}` : ''}
                </div>
              )}
              {!own && t.experienceEventId && !t.failed && (
                <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-6)', marginTop: 'var(--sp-2)', color: 'var(--text-faint)', fontSize: 'var(--fs-micro)' }}>
                  {t.feedback ? (
                    <span role="status" tabIndex={-1} ref={focusOnArrival}>Feedback recorded: {t.feedback === 'helpful' ? 'helpful' : 'needs correction'}</span>
                  ) : (
                    <>
                      <span>Was this answer useful?</span>
                      <button
                        type="button"
                        disabled={feedbackPending !== null}
                        onClick={() => onFeedback(t.id, t.experienceEventId!, 'helpful')}
                        aria-label="This answer was helpful"
                        title="Helpful"
                        style={{ background: 'none', border: 'none', color: 'var(--text-faint)', cursor: 'pointer', padding: 'var(--space-2)' }}
                      ><ThumbsUp size="1em" aria-hidden /></button>
                      <button
                        type="button"
                        disabled={feedbackPending !== null}
                        onClick={() => onFeedback(t.id, t.experienceEventId!, 'needs_correction')}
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
          <div style={{ ...avatar, background: 'color-mix(in srgb, var(--info) 11%, var(--bg))' }}><Bot size="1em" aria-hidden /></div>
          <span>{waitingText(waitingS)}</span>
        </div>
      )}
      <div ref={bottomRef} />
    </div>
  );
};

export default ChatMessageList;

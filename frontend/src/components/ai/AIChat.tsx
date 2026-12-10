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
 * Since 2026-11-23 this is a thin wrapper over the shared chat core
 * (components/chat/core/): `useChatStream` holds the conversation,
 * `ChatMessageList` draws it and `ChatComposer` takes input. The props and
 * behaviour are unchanged; the superadmin assistant will reuse the same core.
 *
 * Shared by the full-page assistant (pages/AIAssistant.tsx), the floating
 * support widget, Ask AI and the Workbench; `sessionId` keeps their histories
 * isolated.
 *
 * `serverHistory` (the full-page assistant only): the conversation is read
 * from and continued in the server's saved conversations, with a list to
 * resume, rename or delete them (docs/ai/CHAT_CONTRACT.md).
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';

import { summonPresence, dismissPresence } from '../../hub/presenceSummons';
import type { HubChatContext } from '../../hub/chatContext';
import { useVoice } from '../../hooks/useVoice';
import ChatComposer, { useChatAttachments } from '../chat/core/ChatComposer';
import ChatMessageList from '../chat/core/ChatMessageList';
import ConversationList from '../chat/core/ConversationList';
import PinnedWorkspace from '../chat/core/genui/PinnedWorkspace';
import { useChatStream } from '../chat/core/useChatStream';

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
  /** Read and continue the server's saved conversations, with a list to manage them. */
  serverHistory?: boolean;
}

const AIChat: React.FC<AIChatProps> = ({ sessionId, hubContext, generationId, intro, placeholder, suggestions, compact, serverHistory = false }) => {
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const focusInput = useCallback(() => { inputRef.current?.focus(); }, []);
  const chat = useChatStream({
    profile: 'user', conversationId: sessionId, generationId, hubContext, onSettled: focusInput, serverHistory,
  });
  const attachments = useChatAttachments();
  const [speakReplies, setSpeakReplies] = useState(false);
  const spokenRef = useRef<string | null>(null);

  // Browser-native voice (talk + listen). No key, no money path; safe no-op
  // when the browser lacks the Web Speech API. One instance, shared by the
  // composer's mic and the read-aloud below.
  const voice = useVoice();

  // Call the presence while the assistant is open, and let it go on the way
  // out. The other caller is `useVoice`, which raises the presence whenever
  // the platform actually talks.
  useEffect(() => {
    summonPresence('the assistant is open');
    return () => { dismissPresence(); };
  }, []);

  // Read the latest assistant reply aloud when "speak replies" is enabled.
  useEffect(() => {
    if (!speakReplies) return;
    const last = chat.turns[chat.turns.length - 1];
    if (last && last.role === 'assistant' && !last.streaming && last.id !== spokenRef.current) {
      spokenRef.current = last.id;
      voice.speak(last.content);
    }
  }, [chat.turns, speakReplies, voice]);

  // Stop any in-progress read-out the moment the toggle is switched off.
  useEffect(() => {
    if (!speakReplies) voice.cancelSpeak();
  }, [speakReplies, voice]);

  const empty = chat.turns.length === 0;

  return (
    <div
      style={{ display: 'flex', flexDirection: 'column', height: '100%', minHeight: 0 }}
      onDragOver={attachments.onDragOver}
      onDrop={attachments.onDrop}
    >
      {serverHistory && (
        <div style={{ padding: 'var(--space-8) var(--space-16) 0' }}>
          <details>
            <summary style={{ cursor: 'pointer', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
              Saved conversations
            </summary>
            <div style={{ padding: 'var(--space-8) 0', maxHeight: 260, overflowY: 'auto' }}>
              <ConversationList
                activeId={chat.serverConversationId}
                onSelect={(id) => { chat.selectConversation(id); }}
                onNew={() => { void chat.newConversation(); }}
                refreshKey={`${chat.serverConversationId ?? ''}:${chat.sending ? 1 : 0}`}
                busy={chat.sending || chat.creating}
              />
            </div>
          </details>
          <details>
            <summary style={{ cursor: 'pointer', color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>
              Pinned cards
            </summary>
            <div style={{ padding: 'var(--space-8) 0', maxHeight: 420, overflowY: 'auto' }}>
              <PinnedWorkspace />
            </div>
          </details>
          {chat.historyLoading && <div role="status" style={{ color: 'var(--text-muted)', fontSize: 'var(--fs-label)' }}>Loading the saved conversation…</div>}
          {chat.historyError && <div role="alert" style={{ color: 'var(--warn)', fontSize: 'var(--fs-label)' }}>{chat.historyError}</div>}
        </div>
      )}
      <ChatMessageList
        turns={chat.turns}
        onFeedback={(turnId, eventId, label) => { void chat.feedback(turnId, eventId, label); }}
        feedbackPending={chat.feedbackPending}
        notices={chat.notices}
        onDismissNotice={(id) => { void chat.dismissNotice(id); }}
        sending={chat.sending}
        waitingS={chat.waitingS}
        intro={intro}
        suggestions={suggestions}
        onSuggestion={(s) => { if (chat.send(s, attachments.items)) attachments.reset(); }}
        compact={compact}
        pinConversationId={serverHistory ? chat.serverConversationId : null}
      />
      <ChatComposer
        onSend={chat.send}
        onStop={chat.stop}
        sending={chat.sending}
        canCancel={chat.canCancel}
        compact={compact}
        placeholder={placeholder}
        attachments={attachments}
        voice={voice}
        speakReplies={speakReplies}
        onToggleSpeak={() => setSpeakReplies(v => !v)}
        clearing={chat.clearing}
        clearError={chat.clearError}
        onClear={empty ? undefined : () => { void chat.clear(); }}
        inputRef={inputRef}
      />
    </div>
  );
};

export default AIChat;

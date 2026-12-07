/**
 * ChatComposer — the message input: images (attach, paste; drop is handled by
 * the caller's container through the same attachments), dictation with the
 * cloud speech-to-text disclosure, read-aloud, Stop and Send, and Clear.
 * Moved from AIChat.tsx. The draft is cleared only when the conversation
 * accepted the send, so a refused send keeps what was typed.
 */
import React, { useCallback, useEffect, useState } from 'react';
import { Mic, Paperclip, Square, Volume2, VolumeX, X } from 'lucide-react';

import type { useVoice } from '../../../hooks/useVoice';
import {
  ACCEPTED_IMAGE_TYPES, MAX_ATTACHMENTS, AttachmentError, imageFilesFrom, readImageForUpload,
  type ChatAttachment,
} from '../../../lib/imageAttach';

export interface ChatAttachments {
  items: ChatAttachment[];
  error: string | null;
  add: (files: File[]) => Promise<void>;
  remove: (id: string) => void;
  reset: () => void;
  /** Drop handler for whatever container should accept images. */
  onDrop: (e: React.DragEvent) => void;
  onDragOver: (e: React.DragEvent) => void;
}

/** Up to MAX_ATTACHMENTS validated, downscaled images; the rest refused with a reason. */
export function useChatAttachments(): ChatAttachments {
  const [items, setItems] = useState<ChatAttachment[]>([]);
  const [error, setError] = useState<string | null>(null);

  const add = useCallback(async (files: File[]) => {
    if (!files.length) return;
    setError(null);
    const room = MAX_ATTACHMENTS - items.length;
    if (room <= 0) { setError(`At most ${MAX_ATTACHMENTS} images per message.`); return; }
    const accepted: ChatAttachment[] = [];
    for (const file of files.slice(0, room)) {
      try {
        accepted.push(await readImageForUpload(file));
      } catch (err) {
        setError(err instanceof AttachmentError ? err.message : 'That image could not be attached.');
      }
    }
    if (files.length > room) setError(`At most ${MAX_ATTACHMENTS} images per message — the rest were not added.`);
    if (accepted.length) setItems(prev => [...prev, ...accepted].slice(0, MAX_ATTACHMENTS));
  }, [items.length]);

  const remove = useCallback((id: string) => {
    setItems(prev => prev.filter(a => a.id !== id));
    setError(null);
  }, []);

  const reset = useCallback(() => { setItems([]); setError(null); }, []);

  const onDrop = useCallback((e: React.DragEvent) => {
    const files = imageFilesFrom(e.dataTransfer);
    if (files.length) { e.preventDefault(); void add(files); }
  }, [add]);

  const onDragOver = useCallback((e: React.DragEvent) => {
    if (e.dataTransfer?.types?.includes('Files')) e.preventDefault();
  }, []);

  return { items, error, add, remove, reset, onDrop, onDragOver };
}

type Voice = ReturnType<typeof useVoice>;

export interface ChatComposerProps {
  /** Returns true when the conversation accepted the message. */
  onSend: (text: string, images: ChatAttachment[]) => boolean;
  onStop: () => void;
  sending: boolean;
  canCancel: boolean;
  compact?: boolean;
  placeholder?: string;
  attachments: ChatAttachments;
  voice: Voice;
  speakReplies: boolean;
  onToggleSpeak: () => void;
  /** A clear is running. */
  clearing?: boolean;
  clearError?: string | null;
  /** Shown only when there is a conversation to clear. */
  onClear?: () => void;
  inputRef?: React.RefObject<HTMLTextAreaElement | null>;
}

const ChatComposer: React.FC<ChatComposerProps> = ({
  onSend, onStop, sending, canCancel, compact, placeholder, attachments, voice,
  speakReplies, onToggleSpeak, clearing = false, clearError = null, onClear, inputRef,
}) => {
  const [input, setInput] = useState('');
  const fileRef = React.useRef<HTMLInputElement | null>(null);

  // Mirror the live dictation transcript into the input box while listening,
  // so the user sees what was heard before it is sent.
  useEffect(() => {
    if (voice.listening && voice.transcript) setInput(voice.transcript);
  }, [voice.listening, voice.transcript]);

  const submit = useCallback((text: string) => {
    if (onSend(text, attachments.items)) {
      setInput('');
      attachments.reset();
    }
  }, [onSend, attachments]);

  const onPaste = useCallback((e: React.ClipboardEvent) => {
    const files = imageFilesFrom(e.clipboardData).filter(f => (f.type || '').startsWith('image/'));
    if (files.length) { e.preventDefault(); void attachments.add(files); }
  }, [attachments]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(input); }
  };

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
      submit(t);
    });
  }, [voice, submit]);

  const fs = compact ? 13 : 14;
  const pad = compact ? '8px 12px' : '10px 14px';
  const canSend = (input.trim().length > 0 || attachments.items.length > 0) && !sending && !clearing;
  const iconButton: React.CSSProperties = {
    borderRadius: 10, fontSize: fs + 2, padding: compact ? '8px 11px' : '10px 13px',
  };

  return (
    <div style={{ borderTop: '1px solid var(--border)', padding: compact ? '10px 12px' : '12px 20px' }}>
      {attachments.items.length > 0 && (
        <div aria-label="Attached images" style={{ display: 'flex', flexWrap: 'wrap', gap: 'var(--sp-2)', marginBottom: 'var(--sp-2)' }}>
          {attachments.items.map(a => (
            <div key={a.id} style={{ position: 'relative' }}>
              <img
                src={a.preview}
                alt={a.name}
                style={{ width: 56, height: 56, objectFit: 'cover', borderRadius: 'var(--r-sm)', border: '1px solid var(--border-strong)' }}
              />
              <button
                type="button"
                onClick={() => attachments.remove(a.id)}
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
      {attachments.error && (
        <div role="alert" style={{ marginBottom: 'var(--sp-2)', fontSize: 'var(--fs-label)', color: 'var(--warn)' }}>
          {attachments.error}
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
            void attachments.add(files);
          }}
        />
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          disabled={sending || attachments.items.length >= MAX_ATTACHMENTS}
          title="Attach image"
          aria-label="Attach image"
          style={{
            ...iconButton, background: 'var(--raised)', border: '1px solid var(--border-strong)',
            color: 'var(--text-dim)', cursor: sending ? 'not-allowed' : 'pointer',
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
              ...iconButton,
              background: voice.listening ? 'var(--loss)' : 'var(--raised)',
              border: `1px solid ${voice.listening ? 'var(--loss)' : 'var(--border-strong)'}`,
              color: voice.listening ? 'var(--on-danger)' : 'var(--text-dim)', cursor: voice.transcribing ? 'wait' : 'pointer',
            }}
          >
            {voice.listening ? <Square size="1em" aria-hidden /> : <Mic size="1em" aria-hidden />}
          </button>
        )}
        {voice.ttsSupported && (
          <button
            type="button"
            onClick={onToggleSpeak}
            title={speakReplies ? 'Mute spoken replies' : 'Read replies aloud'}
            aria-label={speakReplies ? 'Mute spoken replies' : 'Read replies aloud'}
            aria-pressed={speakReplies}
            style={{
              ...iconButton,
              background: speakReplies ? 'var(--chat-accent-soft)' : 'var(--raised)',
              border: `1px solid ${speakReplies ? 'var(--chat-accent)' : 'var(--border-strong)'}`,
              color: speakReplies ? 'var(--chat-accent)' : 'var(--text-dim)', cursor: 'pointer',
            }}
          >
            {speakReplies ? <Volume2 size="1em" aria-hidden /> : <VolumeX size="1em" aria-hidden />}
          </button>
        )}
        {sending ? (
          <button
            type="button"
            onClick={onStop}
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
            onClick={() => submit(input)}
            disabled={!canSend}
            aria-label="Send"
            style={{
              background: canSend ? 'var(--chat-accent)' : 'var(--raised)', border: 'none', borderRadius: 10,
              color: canSend ? 'var(--chat-accent-ink)' : 'var(--text-faint)', cursor: canSend ? 'pointer' : 'not-allowed',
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
      {onClear && (
        <button disabled={sending || clearing} onClick={onClear} style={{ marginTop: 'var(--space-6)', background: 'none', border: 'none', color: 'var(--text-faint)', fontSize: 'var(--fs-label)', cursor: sending || clearing ? 'wait' : 'pointer', padding: 0 }}>
          {clearing ? 'Clearing conversation…' : 'Clear conversation'}
        </button>
      )}
    </div>
  );
};

export default ChatComposer;

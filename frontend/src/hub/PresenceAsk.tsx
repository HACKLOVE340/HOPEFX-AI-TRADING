/**
 * hub/PresenceAsk.tsx — the dock asks the assistant, and the answer lands here.
 *
 * The overlay's only conversation control was a button labelled **"Ask about this page"** that
 * opened a list of what the page exposes. It named an action it did not perform: no question was
 * sent, no answer could arrive, and the assistant's own chat machinery was one route away. An
 * inventory of the Hub on 2026-10-17 recorded exactly that (`AI_HUB_CAPABILITY_INVENTORY`), and it
 * is the same dead-control shape as the mouth that was painted shut.
 *
 * This is the real path, and it is deliberately the small one:
 *
 *  · **One message, one turn.** `POST /api/chat` with the page as `hub_context` — the same request
 *    `AIChat` makes, through the same client, so permissions, policy, provider chain and audit are
 *    the platform's rather than a second path invented here.
 *  · **The page, not a transcript of it.** `hubChatContext` sends the page's label, area and
 *    whether it was inspected — never the payload on it. The server sanitises the shape again.
 *  · **Cancel is real.** Unmount and the stop button both abort the request, because a 90-second
 *    CPU turn with no way to stop it is a cost the operator pays.
 *  · **It says who answered.** A reply from the offline reference chain is labelled as such; a
 *    provider reply names the provider. "No response" is shown as a failure, not as an answer.
 *  · **It speaks the answer if it can.** The head's mouth is driven by `speechBus`, which
 *    `useVoice` publishes to; when synthesis is unavailable the text is still here.
 */
import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Mic, Send, Square } from 'lucide-react';
import { aiAssistantApi } from '../hooks/useApi';
import useVoice from '../hooks/useVoice';
import type { PageContext } from './pageContext';
import { hubChatContext } from './chatContext';
import { HIT_AREA, FOCUS_RING } from './a11yFocus';
import { extractApiError } from '../lib/utils';

/** The reply shape `POST /api/chat` returns (see `api/chat.py`). */
interface ChatReply {
  response?: string;
  mode?: string;
  provider?: string;
  model?: string;
  notice?: string;
}

/** What a sent turn looks like, for the screen reader and for the test. */
export type AskState = 'idle' | 'asking' | 'answered' | 'refused';

const MAX_QUESTION = 500;

export const PresenceAsk: React.FC<{
  page: PageContext;
  /** A question to send as soon as the panel opens. */
  seed?: string;
}> = ({ page, seed }) => {
  const voice = useVoice();
  const [question, setQuestion] = useState(seed ?? '');
  const [state, setState] = useState<AskState>('idle');
  const [answer, setAnswer] = useState('');
  const [servedBy, setServedBy] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      abortRef.current?.abort();
    };
  }, []);

  // Listening state is carried on the mic bus by `useVoice` itself; the head reads the same bus.
  const stop = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    if (mounted.current) setState((s) => (s === 'asking' ? 'idle' : s));
  }, []);

  const ask = useCallback(async () => {
    const text = question.trim();
    if (!text || state === 'asking') return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setState('asking');
    setFailure(null);
    setAnswer('');
    setServedBy(null);
    try {
      const res = await aiAssistantApi.send(
        text.slice(0, MAX_QUESTION),
        'presence',
        undefined,
        undefined,
        controller.signal,
        hubChatContext(page),
      );
      if (!mounted.current) return;
      const data = (res.data ?? {}) as ChatReply;
      const reply = (data.response ?? '').trim();
      if (!reply) {
        setFailure('The assistant answered with no text.');
        setState('refused');
        return;
      }
      setAnswer(reply);
      setServedBy(
        data.mode === 'offline'
          ? 'offline — platform reference'
          : data.provider
            ? `${data.provider}${data.model ? ` · ${data.model}` : ''}`
            : null,
      );
      setState('answered');
      voice.speak(reply);
    } catch (err) {
      if (!mounted.current) return;
      if ((err as { name?: string })?.name === 'AbortError') {
        setFailure('Stopped by you. Nothing after this was received.');
      } else {
        setFailure(extractApiError(err) || 'The assistant could not be reached.');
      }
      setState('refused');
    } finally {
      // Cleared only when this turn still owns the ref: a newer turn may already have replaced it,
      // and clearing blindly would drop the newer request's handle (require-atomic-updates).
      if (abortRef.current === controller) abortRef.current = null;
    }
  }, [question, state, page, voice]);

  return (
    <div className="space-y-2" data-testid="presence-ask">
      <form
        className="flex items-center gap-1"
        onSubmit={(e) => { e.preventDefault(); void ask(); }}
      >
        <label htmlFor="presence-question" className="sr-only">Question for the assistant about this page</label>
        <input
          id="presence-question"
          aria-label={`Ask about ${page.label}`}
          data-testid="presence-ask-input"
          value={question}
          maxLength={MAX_QUESTION}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={`Ask about ${page.label}…`}
          className="min-w-0 flex-1 rounded border border-white/10 bg-black/30 px-2 py-1 text-xs text-slate-100 placeholder:text-slate-400"
        />
        {voice.sttSupported && (
          <button
            type="button"
            aria-label={voice.listening ? 'Stop listening' : 'Ask by voice'}
            data-testid="presence-ask-mic"
            onClick={() => {
              if (voice.listening) { voice.stopListening(); return; }
              voice.startListening((final) => setQuestion(final.slice(0, MAX_QUESTION)));
            }}
            className={`rounded border border-white/10 text-slate-300 ${HIT_AREA} ${FOCUS_RING} ${voice.listening ? 'text-rose-300' : ''}`}
          >
            <Mic size={13} aria-hidden="true" />
          </button>
        )}
        <button
          type="submit"
          disabled={!question.trim() || state === 'asking'}
          data-testid="presence-ask-submit"
          className={`rounded border border-white/10 px-2 text-slate-200 disabled:opacity-40 ${HIT_AREA} ${FOCUS_RING}`}
        >
          <Send size={13} aria-hidden="true" />
          <span className="sr-only">Ask</span>
        </button>
        {state === 'asking' && (
          <button
            type="button"
            onClick={stop}
            data-testid="presence-ask-stop"
            className={`rounded border border-white/10 px-2 text-rose-300 ${HIT_AREA} ${FOCUS_RING}`}
          >
            <Square size={12} aria-hidden="true" />
            <span className="ml-1">Stop</span>
          </button>
        )}
      </form>

      {state === 'asking' && (
        <p className="text-slate-400" data-testid="presence-ask-waiting">Waiting for the assistant…</p>
      )}
      {state === 'refused' && failure && (
        <p role="alert" className="text-rose-300" data-testid="presence-ask-status">{failure}</p>
      )}
      {state === 'answered' && (
        <div data-testid="presence-ask-answer" className="max-h-40 overflow-y-auto rounded border border-white/10 bg-black/20 p-2 leading-relaxed text-slate-200">
          {answer}
          {servedBy && <div className="mt-1 text-slate-400">{servedBy}</div>}
        </div>
      )}
    </div>
  );
};

export default PresenceAsk;

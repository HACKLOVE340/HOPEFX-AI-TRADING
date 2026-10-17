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
 *  · **It streams.** The chat route emits newline-delimited deltas; a 90-second CPU turn that
 *    shows nothing until it finishes is indistinguishable from a hung one. The dock appends each
 *    delta as it arrives, keeps a partial answer if the stream breaks, and announces the finished
 *    answer politely once — not every token.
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
  const [notice, setNotice] = useState<string | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const answerRef = useRef<HTMLDivElement>(null);
  const settledRef = useRef(false);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      abortRef.current?.abort();
    };
  }, []);

  // The hub keeps ONE polite live region (PresenceCore's), so this panel must not
  // open a second — two interleave and the operator hears neither sentence whole.
  // The answer is announced by moving focus to it when the turn settles: a focus
  // change is read by assistive tech without a live region, and it puts the
  // reader at the text rather than at the form.
  useEffect(() => {
    if (state === 'asking') {
      settledRef.current = false;
      return;
    }
    if ((state === 'answered' || state === 'refused') && !settledRef.current) {
      settledRef.current = true;
      answerRef.current?.focus();
    }
  }, [state]);

  // Listening state is carried on the mic bus by `useVoice` itself; the head reads the same bus.
  const stop = useCallback(() => {
    // Abort and let the turn's own catch settle the state: it knows whether a partial answer had
    // arrived, so "Stopped by you" can be attached to the text the operator actually saw.
    abortRef.current?.abort();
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
    setNotice(null);
    let received = '';
    let settled = false;
    try {
      // The stream is the same governed request as `send`, with deltas. Fall back to the
      // non-streaming turn where the runtime does not expose it (older builds, test harnesses).
      if (typeof aiAssistantApi.stream === 'function') {
        await aiAssistantApi.stream(
          text.slice(0, MAX_QUESTION),
          'presence',
          undefined,
          undefined,
          (event) => {
            if (!mounted.current || controller.signal.aborted) return;
            if (event.type === 'delta' && event.text) {
              received += event.text;
              setAnswer(received);
              return;
            }
            if (event.type === 'done') {
              settled = true;
              const reply = (event.response ?? received).trim();
              if (!reply) {
                setFailure('The assistant answered with no text.');
                setState('refused');
                return;
              }
              setAnswer(reply);
              setServedBy(
                event.mode === 'offline'
                  ? 'offline — platform reference'
                  : event.provider
                    ? `${event.provider}${event.model ? ` · ${event.model}` : ''}`
                    : null,
              );
              setNotice(event.mode === 'offline' ? (event.notice ?? null) : null);
              setState('answered');
              voice.speak(reply);
              return;
            }
            if (event.type === 'error') {
              settled = true;
              // A partial answer is kept and labelled rather than thrown away: it is what the
              // operator saw, and the notice says the stream ended early.
              setFailure(event.message || 'The response stream ended early.');
              setState(received ? 'answered' : 'refused');
            }
          },
          controller.signal,
          hubChatContext(page),
        );
        if (!settled && !controller.signal.aborted) {
          // The stream closed without a done event. Say that instead of showing a half answer as
          // if it were complete.
          setFailure('The response stream ended without a final answer.');
          setState(received ? 'answered' : 'refused');
        }
      } else {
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
      }
    } catch (err) {
      if (!mounted.current) return;
      if ((err as { name?: string })?.name === 'AbortError') {
        setFailure('Stopped by you. Nothing after this was received.');
      } else {
        setFailure(extractApiError(err) || 'The assistant could not be reached.');
      }
      setState(received ? 'answered' : 'refused');
    } finally {
      // Cleared only when this turn still owns the ref: a newer turn may already have replaced it,
      // and clearing blindly would drop the newer request's handle (require-atomic-updates).
      if (abortRef.current === controller) abortRef.current = null;
    }
  }, [question, state, page, voice]);

  return (
    <div className="space-y-2" data-testid="presence-ask">
      <form
        className="flex items-center gap-s1"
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
          className="min-w-0 flex-1 rounded border border-white/10 bg-black/30 px-chip-x py-chip-y text-xs text-slate-100 placeholder:text-slate-400"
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
          className={`rounded border border-white/10 px-chip-x text-slate-200 disabled:opacity-40 ${HIT_AREA} ${FOCUS_RING}`}
        >
          <Send size={13} aria-hidden="true" />
          <span className="sr-only">Ask</span>
        </button>
        {state === 'asking' && (
          <button
            type="button"
            onClick={stop}
            data-testid="presence-ask-stop"
            className={`rounded border border-white/10 px-chip-x text-rose-300 ${HIT_AREA} ${FOCUS_RING}`}
          >
            <Square size={12} aria-hidden="true" />
            <span className="ml-1">Stop</span>
          </button>
        )}
      </form>

      {state === 'asking' && answer === '' && (
        <p className="text-slate-400" data-testid="presence-ask-waiting">Waiting for the assistant…</p>
      )}
      {/* Shown whenever the turn ended with something to say about HOW it ended — a refusal, a
          stop, or a stream that broke after a partial answer. A partial answer and its notice have
          to appear together; hiding the notice behind the refusal state would present half an
          answer as a whole one. */}
      {failure && (
        <p role="alert" className="text-rose-300" data-testid="presence-ask-status">{failure}</p>
      )}
      {(state === 'answered' || (state === 'asking' && answer !== '')) && (
        <div
          data-testid="presence-ask-answer"
          ref={answerRef}
          tabIndex={-1}
          aria-label="Assistant answer"
          aria-busy={state === 'asking'}
          // Programmatic focus target (tabIndex -1): browsers do not draw the
          // keyboard ring for it, so no `outline-none` is declared and the
          // hub's "never remove the outline without a replacement" guard holds.
          className="max-h-40 overflow-y-auto rounded border border-white/10 bg-black/20 p-s2 leading-relaxed text-slate-200"
        >
          {answer}
          {servedBy && <div className="mt-1 text-slate-400">{servedBy}</div>}
          {/* The server's own sentence for why a reference answer was served — it is the
              difference between "the platform answered" and "the model was unavailable". */}
          {notice && <div className="mt-1 text-slate-400">{notice}</div>}
        </div>
      )}
    </div>
  );
};

export default PresenceAsk;
